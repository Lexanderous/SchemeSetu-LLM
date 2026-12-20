"""Command-line interface: `schemesetu <command>`."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path


def _cmd_check(args: argparse.Namespace) -> None:
    from schemesetu.corpus import load_gold_rules, load_guideline
    from schemesetu.engine import evaluate
    from schemesetu.explain import explain
    from schemesetu.ontology import normalise_profile

    profile = normalise_profile(json.loads(Path(args.profile).read_text() if args.profile != "-" else sys.stdin.read()))
    for sid, rules in sorted(load_gold_rules().items()):
        res = evaluate(rules, profile)
        print(f"{res.verdict.value:16s} {sid:20s} {explain(res, load_guideline(sid).short_name)}")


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


def _cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("schemesetu.api.app:app", host=args.host, port=args.port, workers=args.workers, proxy_headers=True)


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="schemesetu", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="evaluate a JSON profile against all schemes")
    c.add_argument("profile", help="path to a JSON profile, or - for stdin")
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

    r = sub.add_parser("serve", help="run the API server")
    r.add_argument("--host", default="0.0.0.0")
    r.add_argument("--port", type=int, default=8000)
    r.add_argument("--workers", type=int, default=1)
    r.set_defaults(func=_cmd_serve)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
