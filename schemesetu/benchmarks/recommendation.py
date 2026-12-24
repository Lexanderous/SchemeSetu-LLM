"""Do the most useful schemes come first?"""

from __future__ import annotations

import math
import random
from typing import Any

from schemesetu.benchmarks.common import load, mean, report, service, table

SHUFFLES = 300


def rank_scores(ranked: list[str], relevant: set[str]) -> dict[str, float]:
    gains = [s in relevant for s in ranked[:5]]
    ideal = sum(1 / math.log2(i + 2) for i in range(min(5, len(relevant))))
    return {
        "p1": float(gains[0]) if gains else 0.0,
        "p3": sum(gains[:3]) / min(3, len(relevant)),
        "recall": sum(gains) / len(relevant),
        "ndcg": sum(1 / math.log2(i + 2) for i, g in enumerate(gains) if g) / ideal,
    }


def run() -> dict[str, Any]:
    personas = load("personas.json")
    rng = random.Random(0)
    names = [
        "Recommendation engine",
        "Alphabetical, same candidates",
        "Random order, same candidates",
        "Text search on the description",
    ]
    results: dict[str, list[dict[str, float]]] = {n: [] for n in names}
    top: dict[str, list[list[str]]] = {n: [] for n in names if not n.startswith("Random")}
    purposes: dict[str, set[str]] = {}
    ineligible_shown = {n: 0 for n in top}
    with service() as svc:
        open_schemes = [s for s, e in svc.entries.items() if e["status"] == "active"]
        for sid, e in svc.entries.items():
            purposes[sid] = set(e["categories"]) - {"financial"} or set(e["categories"])
        for p in personas:
            out = svc.recommend(p["facts"])["results"]
            groups = {r["scheme_id"]: r["group"] for r in out}
            ours = [r["scheme_id"] for r in out if r["group"] != "not_eligible"]
            found = svc.retriever.search(p["text"]).hits
            rankings = {
                names[0]: ours,
                names[1]: sorted(ours),
                names[3]: [s for s in dict.fromkeys(h.scheme_id for h in found) if s in open_schemes],
            }
            relevant = set(p["relevant"])
            for name, ranking in rankings.items():
                results[name].append(rank_scores(ranking, relevant))
                top[name].append(ranking[:5])
                ineligible_shown[name] += sum(groups.get(s) == "not_eligible" for s in ranking[:5])
            shuffled = []
            for _ in range(SHUFFLES):
                order = list(ours)
                rng.shuffle(order)
                shuffled.append(rank_scores(order, relevant))
            results[names[2]].append({k: sum(s[k] for s in shuffled) / SHUFFLES for k in shuffled[0]})

    def variety(lists: list[list[str]]) -> float | None:
        """Average share of pairs in a top five that serve different purposes."""
        values = []
        for ranking in lists:
            pairs = [(a, b) for i, a in enumerate(ranking) for b in ranking[i + 1 :]]
            if pairs:
                values.append(sum(not purposes[a] & purposes[b] for a, b in pairs) / len(pairs))
        return mean(values)

    rows = [[n, *[mean([r[k] for r in results[n]]) for k in ("p1", "p3", "recall", "ndcg")]] for n in names]
    spread = [
        [n, len({s for r in lists for s in r}) / len(open_schemes), variety(lists), ineligible_shown[n]]
        for n, lists in top.items()
    ]
    return report(
        "Recommendation",
        f"{len(personas)} described people, each with their answers and the schemes an adviser should mention first "
        "(benchmarks/personas.json).",
        [
            table(
                "Ranking",
                ["Order", "P@1", "P@3", "Recall@5", "NDCG@5"],
                rows,
                "P@3 is measured against the number of relevant schemes when there are fewer than three.",
                {"label": 0, "value": 4, "max": 1},
            ),
            table(
                "Coverage and variety of the first five",
                [
                    "Order",
                    "Share of open schemes ever shown",
                    "Pairs with a different purpose",
                    "Schemes shown that rule the person out",
                ],
                spread,
            ),
        ],
        [
            "The author of the ranking also chose the relevant schemes for each person, which flatters the result. Another adviser "
            "could reasonably choose differently.",
            "Sixteen people is a small sample: one different first result moves P@1 by 0.06.",
        ],
    )
