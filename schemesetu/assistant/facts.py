"""Notice facts a person mentions in conversation. They are offered for confirmation and never saved silently."""

from __future__ import annotations

import re
from typing import Any

from schemesetu.documents.extract import parse_rupees
from schemesetu.ontology import STATES

_I = r"(?:i am|i'm|im|i m)"
_FLAGS: list[tuple[str, str, Any]] = [
    (rf"\b{_I}\b[^.,]{{0,25}}\bwidow\b|मैं विधवा|আমি বিধবা|আমি একজন বিধবা", "marital_status", "widowed"),
    (rf"\b{_I} married\b", "marital_status", "married"),
    (rf"\b{_I}\b[^.,]{{0,25}}\bfarmer\b|\bi farm\b|मैं किसान|आमি কৃষক|আমি একজন কৃষক", "occupation", "farmer"),
    (rf"\b{_I} (?:a )?(?:street vendor|hawker)\b", "occupation", "street_vendor"),
    (rf"\b{_I} (?:a )?(?:college |school )?student\b|मैं छात्र|আমি ছাত্র", "occupation", "student"),
    (rf"\b{_I}\b[^.,]{{0,25}}\bpregnant\b|मैं गर्भवती|আমি গর্ভবতী", "is_pregnant", True),
    (rf"\b{_I} (?:a )?(?:woman|female)\b|मैं महिला", "gender", "female"),
    (rf"\b{_I} (?:a )?(?:man|male)\b", "gender", "male"),
    (
        r"\b(?:have|hold|with) (?:a )?bpl card\b|\bbelow (?:the )?poverty line\b|\bbpl (?:family|household)\b",
        "is_bpl",
        True,
    ),
    (r"\b(?:live|stay|living) in (?:a |the )?village\b", "residence", "rural"),
    (r"\b(?:live|stay|living) in (?:a |the )?(?:city|town)\b", "residence", "urban"),
]


def mentioned_facts(text: str) -> dict[str, Any]:
    low = text.lower().replace("\u2019", "'")
    if re.search(r"\b(if|suppose|what if|imagine|someone|my (?:friend|neighbour|mother|father|sister|brother))\b", low):
        return {}  # hypothetical, or about another person
    facts: dict[str, Any] = {}
    for pattern, name, value in _FLAGS:
        if re.search(pattern, low):
            facts[name] = value
    if facts.get("marital_status") == "widowed" and re.search(r"\bwidow\b|विधवा|বিধবা", low):
        facts["gender"] = "female"  # a widow is a woman; a man would be a widower
    if re.search(rf"\b{_I} unmarried\b|\b{_I} (?:a )?single\b", low):
        facts["marital_status"] = "single"
    m = re.search(
        rf"\b{_I} (?:a )?(\d{{1,3}})(?:[ -]?(?:years?|yrs?)(?:[ -]old)?)?\b(?!\s*(?:%|percent|acre|lakh|km))", low
    )
    m = m or re.search(r"\bmy age is (\d{1,3})\b|मेरी उम्र (\d{1,3})|আমার বয়স (\d{1,3})", low)
    if m and 0 < int(next(g for g in m.groups() if g)) <= 110:
        facts["age"] = int(next(g for g in m.groups() if g))
    if m := re.search(
        r"(?:income|earn|earning|आय|আয়)[^.\d]{0,30}((?:rs\.?\s*)?[\d,.]+\s*(?:lakh|lac|thousand)?)([^.]{0,20})", low
    ):
        amount = parse_rupees(m.group(1))
        if "thousand" in m.group(1):
            amount = round(float(re.sub(r"[^\d.]", "", m.group(1)) or 0) * 1000)
        if amount:
            facts["annual_income"] = amount * 12 if "month" in m.group(2) else amount
    for state in STATES:
        if re.search(rf"\b(?:in|from) {state.replace('_', ' ')}\b", low):
            facts["state"] = state
    if m := re.search(r"(\d{1,3})\s*(?:%|percent) disab", low):
        facts["disability_percent"] = int(m.group(1))
    return facts
