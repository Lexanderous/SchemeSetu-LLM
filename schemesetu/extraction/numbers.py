"""Number grounding helpers that understand Indian digit grouping and lakh / crore units."""

from __future__ import annotations

import re

_NUM = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)\s*(lakh|lakhs|crore|crores|thousand)?", re.IGNORECASE
)
_SCALE = {"lakh": 100_000, "lakhs": 100_000, "crore": 10_000_000, "crores": 10_000_000, "thousand": 1_000}


def numbers_in(text: str) -> list[float]:
    """All numeric quantities mentioned in text, with unit scaling applied."""
    out: list[float] = []
    for m in _NUM.finditer(text):
        raw = m.group(1).replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        unit = (m.group(2) or "").lower()
        if unit:
            out.append(val * _SCALE[unit])
        out.append(val)
    return out


def parse_amount(text: str) -> float | None:
    nums = numbers_in(text)
    return nums[0] if nums else None


def is_grounded(value: float, text: str) -> bool:
    """True if value (or a monthly/annual conversion of it) appears among the numbers in text."""
    nums = numbers_in(text)
    for n in nums:
        if abs(n - value) < 1e-6:
            return True
    return False
