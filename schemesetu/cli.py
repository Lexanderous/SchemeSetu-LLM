"""Command-line interface: `schemesetu <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

BENCHMARKS = ("eligibility", "retrieval", "assistant", "recommendation", "ocr", "compiler", "core")


def _cmd_check(args: argparse.Namespace) -> None:
    from schemesetu.corpus import load_gold_rules, load_guideline
    from schemesetu.engine import evaluate
    from schemesetu.explain import explain
    from schemesetu.ontology import normalise_profile

    profile = normalise_profile(json.loads(Path(args.profile).read_text() if args.profile != "-" else sys.stdin.read()))
    for sid, rules in sorted(load_gold_rules(args.corpus).items()):
        res = evaluate(rules, profile)
        print(f"{res.verdict.value:16s} {sid:20s} {explain(res, load_guideline(sid, args.corpus).short_name)}")


def _cmd_extract(args: argparse.Namespace) -> None:
    from schemesetu.extraction.llm_extractor import LLMExtractor
    from schemesetu.extraction.pattern import PatternExtractor
    from schemesetu.extraction.pipeline import run_extraction
    from schemesetu.llm import backend_from_env

    if args.extractor == "llm":
        backend = backend_from_env()
        if backend is None:
            sys.exit("set SCHEMESETU_LLM_BACKEND (openai|transformers) to use the LLM compiler")
        extractor = LLMExtractor(backend, n_samples=args.samples)
    else:
        extractor = PatternExtractor()
    results = run_extraction(extractor, args.corpus, out_dir=Path(args.out))
    for sid, r in sorted(results.items()):
        print(f"{r.status:14s} {sid:20s} min_conf={r.min_confidence} uncovered={r.uncovered_clauses}")


def _cmd_evaluate(args: argparse.Namespace) -> None:
    from schemesetu.evaluation.runner import run_evaluation
    from schemesetu.llm import backend_from_env

    backend = backend_from_env() if args.llm else None
    report = run_evaluation(
        Path(args.out),
        n_profiles=args.profiles,
        n_interview_users=args.interview_users,
        seed=args.seed,
        backend=backend,
        n_baseline_profiles=args.baseline_profiles,
    )
    print((Path(args.out) / "EVALUATION.md").read_text())
    print(f"full report: {Path(args.out) / 'evaluation.json'} ({report['runtime_s']} s)")


def _cmd_synth(args: argparse.Namespace) -> None:
    from schemesetu.synth import generate_population, mask_profiles

    profiles = mask_profiles(generate_population(args.n, seed=args.seed), seed=args.seed)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(json.dumps(p, sort_keys=True) for p in profiles) + "\n")
    print(f"wrote {len(profiles)} profiles to {out}")


def _cmd_benchmark(args: argparse.Namespace) -> None:
    import importlib
    import time

    from schemesetu.benchmarks.common import markdown
    from schemesetu.config import Settings

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in args.names or BENCHMARKS:
        started = time.time()
        module = importlib.import_module(f"schemesetu.benchmarks.{name}")
        options = {"model_dir": str(Settings().model_dir)} if name in ("retrieval", "assistant") else {}
        result = module.run(**options)
        (out / f"{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{name}: {time.time() - started:.0f} s")
    done = {n: json.loads(p.read_text(encoding="utf-8")) for n in BENCHMARKS if (p := out / f"{n}.json").exists()}
    (out / "BENCHMARKS.md").write_text(markdown(done), encoding="utf-8")
    print(f"tables: {out / 'BENCHMARKS.md'}")


def _cmd_models(args: argparse.Namespace) -> None:
    from schemesetu.config import Settings
    from schemesetu.knowledge.models import pull

    pull(Settings().model_dir, args.names or None)
    print("set SCHEMESETU_EMBEDDER=bge-m3 and SCHEMESETU_RERANKER=bge-reranker-v2-m3 to use them")


def _cmd_db(args: argparse.Namespace) -> None:
    from schemesetu.config import Settings
    from schemesetu.db import Repository

    Repository(Settings()).init()
    print("database is up to date")


def _cmd_reindex(args: argparse.Namespace) -> None:
    from schemesetu.api.service import SchemeSetuService
    from schemesetu.config import Settings

    settings = Settings()
    settings.jobs = "inline"
    service = SchemeSetuService(settings)
    service.repo.init()
    if service.live:
        service.catalog.seed()
    print(json.dumps(service.kb.reindex(), default=str))


def _cmd_create_admin(args: argparse.Namespace) -> None:
    import getpass

    from schemesetu.accounts import AccountError, Accounts
    from schemesetu.config import Settings
    from schemesetu.db import Repository
    from schemesetu.security import load_keyring

    settings = Settings()
    settings.admin_email = args.email
    # never an argument: those end up in the shell history and the process list
    settings.admin_password = settings.admin_password or getpass.getpass("Password: ")
    load_keyring(settings)
    repo = Repository(settings)
    repo.init()
    try:
        Accounts(repo.Session, settings).ensure_admin()
    except AccountError as exc:
        sys.exit(str(exc))
    print(f"{args.email} is an administrator")


def _cmd_openapi(args: argparse.Namespace) -> None:
    from schemesetu.api.app import create_app

    Path(args.out).write_text(json.dumps(create_app().openapi(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")


def _cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("schemesetu.api.app:app", host=args.host, port=args.port, workers=args.workers, proxy_headers=True)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="schemesetu", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="evaluate a JSON profile against all schemes")
    c.add_argument("profile", help="path to a JSON profile, or - for stdin")
    c.add_argument("--corpus", choices=["catalog", "dev", "heldout"], default="catalog")
    c.set_defaults(func=_cmd_check)

    e = sub.add_parser("extract", help="compile guideline documents into rules")
    e.add_argument("--extractor", choices=["pattern", "llm"], default="pattern")
    e.add_argument("--corpus", choices=["dev", "heldout"], default="dev")
    e.add_argument("--samples", type=int, default=3, help="self-consistency samples for the LLM compiler")
    e.add_argument("--out", default="reports/extracted/cli")
    e.set_defaults(func=_cmd_extract)

    v = sub.add_parser("evaluate", help="run the full evaluation suite")
    v.add_argument("--out", default="reports")
    v.add_argument("--profiles", type=int, default=300)
    v.add_argument("--interview-users", type=int, default=200)
    v.add_argument("--baseline-profiles", type=int, default=40)
    v.add_argument("--seed", type=int, default=2026)
    v.add_argument("--llm", action="store_true", help="also run LLM compiler and baselines (needs a backend)")
    v.set_defaults(func=_cmd_evaluate)

    s = sub.add_parser("synth", help="write synthetic evaluation profiles")
    s.add_argument("--n", type=int, default=300)
    s.add_argument("--seed", type=int, default=2026)
    s.add_argument("--out", default="data/eval/profiles.jsonl")
    s.set_defaults(func=_cmd_synth)

    b = sub.add_parser("benchmark", help="run the benchmarks and write reports/")
    b.add_argument("names", nargs="*", metavar="name", help=f"any of: {', '.join(BENCHMARKS)} (default: all)")
    b.add_argument("--out", default="reports")
    b.set_defaults(func=_cmd_benchmark)

    m = sub.add_parser("models", help="download bge-m3 and the reranker, with checksums (about 1.2 GB)")
    m.add_argument("action", choices=["pull"])
    m.add_argument("names", nargs="*", help="bge-m3, bge-reranker-v2-m3 (default: both)")
    m.set_defaults(func=_cmd_models)

    d = sub.add_parser("db", help="create or migrate the database")
    d.add_argument("action", choices=["upgrade"])
    d.set_defaults(func=_cmd_db)

    x = sub.add_parser("reindex", help="rebuild the search index with the configured embedding model")
    x.set_defaults(func=_cmd_reindex)

    a = sub.add_parser("create-admin", help="create or promote an administrator; asks for the password")
    a.add_argument("email")
    a.set_defaults(func=_cmd_create_admin)

    o = sub.add_parser("openapi", help="write the API description")
    o.add_argument("--out", default="docs/openapi.json")
    o.set_defaults(func=_cmd_openapi)

    r = sub.add_parser("serve", help="run the API server")
    r.add_argument("--host", default="0.0.0.0")
    r.add_argument("--port", type=int, default=8000)
    r.add_argument("--workers", type=int, default=1)
    r.set_defaults(func=_cmd_serve)

    args = p.parse_args(argv)
    if args.cmd == "benchmark" and (unknown := set(args.names) - set(BENCHMARKS)):
        p.error(f"unknown benchmark: {', '.join(sorted(unknown))}")
    args.func(args)


if __name__ == "__main__":
    main()
