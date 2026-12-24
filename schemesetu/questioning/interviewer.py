"""Adaptive intake: choose the next question by expected information gain.

Belief state
    A weighted particle set drawn from a synthetic population. Each particle is a full
    profile; its weight is exp(-lambda * number of known answers it contradicts), so the
    posterior degrades gracefully instead of collapsing when no particle matches exactly.

Answer abstraction
    Each askable field is mapped to a *signature*: the tuple of truth values of every
    rule condition that mentions it (including derived fields such as monthly income).
    Two answers with the same signature are indistinguishable to the rule base, so
    the question value is computed over signatures, not raw values.

Objective ("info_gain", default)
    The uncertainty that matters is the engine's: a scheme is only settled when the
    three-valued engine can decide it from real answers. For every candidate field the
    interviewer enumerates its answer signatures, weights them by the particle
    posterior, runs the engine one step ahead and scores the expected number of schemes
    that become decided (expected resolution gain). Ties are broken by the expected
    reduction in the summed binary entropy of P(eligible) over undecided schemes.
    The "entropy" strategy uses only the entropy term. The interview stops as soon as
    the engine has decided every scheme, so final verdicts never depend on the
    population model.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import numpy as np

from schemesetu.dsl import SchemeRules
from schemesetu.engine import Verdict, evaluate
from schemesetu.engine.core import _compare
from schemesetu.ontology import ASKABLE_FIELDS, FIELD_MAP, normalise_profile

STRATEGIES = ("info_gain", "entropy", "fixed", "random")


def _derived(field: str) -> list[str]:
    return [f.name for f in FIELD_MAP.values() if f.derived_from == field]


def _source(field: str) -> str:
    return FIELD_MAP[field].derived_from or field


def _hb(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return -(p * np.log2(p) + (1 - p) * np.log2(1 - p))


@dataclass
class Step:
    field: str
    gain: float
    undecided: int


class Interviewer:
    def __init__(
        self,
        rules: dict[str, SchemeRules],
        population: list[dict[str, Any]],
        *,
        strategy: str = "info_gain",
        mismatch_penalty: float = 3.0,
        alpha: float = 0.5,
        seed: int = 0,
    ) -> None:
        if strategy not in STRATEGIES:
            raise ValueError(f"strategy must be one of {STRATEGIES}")
        self.rules = rules
        self.scheme_ids = sorted(rules)
        self.strategy = strategy
        self.penalty = mismatch_penalty
        self.alpha = alpha
        self.rng = random.Random(seed)
        self.population = population

        conds_by_field: dict[str, list] = defaultdict(list)
        for r in rules.values():
            for c in r.conditions():
                conds_by_field[_source(c.field)].append(c)
        self.conds_by_field = dict(conds_by_field)

        self.V = np.array(
            [[evaluate(rules[s], p).verdict is Verdict.ELIGIBLE for s in self.scheme_ids] for p in population],
            dtype=float,
        )
        self.S: dict[str, np.ndarray] = {}
        self._sig_index: dict[str, dict[tuple, int]] = {}
        for f in ASKABLE_FIELDS:
            index: dict[tuple, int] = {}
            col = [index.setdefault(self.signature(f, p), len(index)) for p in population]
            self.S[f] = np.array(col)
            self._sig_index[f] = index

    def signature(self, field: str, profile: dict[str, Any]) -> tuple:
        sig = []
        for c in self.conds_by_field.get(field, []):
            v = profile.get(c.field)
            sig.append(None if v is None else _compare(c.op, v, c.value))
        return tuple(sig)

    def _weights(self, known: dict[str, Any]) -> np.ndarray:
        mismatches = np.zeros(len(self.population))
        for f in known:
            if f not in self.S:
                continue
            sig = self.signature(f, known)
            sid = self._sig_index[f].get(sig, -1)
            mismatches += self.S[f] != sid
        return np.exp(-self.penalty * mismatches)

    def status(self, known: dict[str, Any]) -> tuple[list[str], set[str]]:
        """Undecided schemes and the askable fields that could still decide them."""
        undecided: list[str] = []
        candidates: set[str] = set()
        for sid in self.scheme_ids:
            res = evaluate(self.rules[sid], known)
            if res.verdict is Verdict.NEEDS_MORE_INFO:
                undecided.append(sid)
                candidates.update(_source(f) for f in res.missing_fields)
        return undecided, {f for f in candidates if f not in known}

    def _entropy(self, w: np.ndarray, cols: list[int]) -> float:
        W = w.sum()
        p = (w @ self.V[:, cols] + self.alpha) / (W + 2 * self.alpha)
        return float(_hb(p).sum())

    def next_question(self, known: dict[str, Any], exclude: frozenset[str] = frozenset()) -> Step | None:
        """The most useful question given the answers so far. `exclude` lists fields the person chose to skip."""
        known = normalise_profile(known)
        undecided, candidates = self.status(known)
        candidates -= exclude
        if not undecided or not candidates:
            return None
        order = [f for f in ASKABLE_FIELDS if f in candidates]
        if self.strategy == "fixed":
            return Step(order[0], 0.0, len(undecided))
        if self.strategy == "random":
            return Step(self.rng.choice(order), 0.0, len(undecided))

        cols = [self.scheme_ids.index(s) for s in undecided]
        w = self._weights(known)
        W = w.sum()
        h0 = self._entropy(w, cols)
        mentions = {f: sum(f in {_source(x) for x in self.rules[s].fields()} for s in undecided) for f in order}
        best: tuple[float, float, int, int, str] | None = None
        for rank, f in enumerate(order):
            expected_h = 0.0
            expected_resolved = 0.0
            col = self.S[f]
            for g in np.unique(col):
                wg = w * (col == g)
                mass = wg.sum()
                if mass <= 0:
                    continue
                prob = mass / W
                expected_h += prob * self._entropy(wg, cols)
                if self.strategy == "info_gain":
                    rep = self.population[int(np.argmax(wg))]
                    trial = normalise_profile({**known, f: rep.get(f)})
                    resolved = sum(
                        evaluate(self.rules[s], trial).verdict is not Verdict.NEEDS_MORE_INFO for s in undecided
                    )
                    expected_resolved += prob * resolved
            gain = h0 - expected_h
            key = (round(expected_resolved, 6), round(gain, 9), mentions[f], -rank, f)
            if best is None or key > best:
                best = key
        assert best is not None
        score = best[0] if self.strategy == "info_gain" else best[1]
        return Step(best[4], float(score), len(undecided))


def simulate_interview(
    interviewer: Interviewer, true_profile: dict[str, Any], max_questions: int = 40
) -> dict[str, Any]:
    """Run an interview against a simulated applicant who answers truthfully."""
    known: dict[str, Any] = {}
    asked: list[str] = []
    while len(asked) < max_questions:
        step = interviewer.next_question(known)
        if step is None:
            break
        asked.append(step.field)
        known[step.field] = true_profile.get(step.field)
    final = normalise_profile(known)
    full = normalise_profile(true_profile)
    consistent = all(evaluate(r, final).verdict == evaluate(r, full).verdict for r in interviewer.rules.values())
    return {"questions": len(asked), "asked": asked, "consistent_with_full_profile": consistent}


def summarise(counts: list[int]) -> dict[str, float]:
    arr = np.array(counts, dtype=float)
    return {
        "mean": round(float(arr.mean()), 3),
        "median": float(np.median(arr)),
        "p90": float(np.percentile(arr, 90)),
        "max": int(arr.max()),
    }


def entropy_bits(p: float) -> float:
    if p <= 0 or p >= 1:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))
