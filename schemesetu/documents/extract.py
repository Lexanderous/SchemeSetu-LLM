"""Structured extraction from certificate text.

Labels are matched in English, Hindi and Bengali, values are parsed and validated, and every field keeps the line it
came from and the OCR confidence of that line. The output is a proposal: it reaches the eligibility profile only
after the person has looked at it and confirmed it.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from schemesetu.documents.ocr import OCRResult
from schemesetu.ontology import STATES

_DIGITS = str.maketrans("०१२३४५६७८९০১২৩৪৫৬৭৮৯", "01234567890123456789")
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
_MONTHS |= {
    "जनवरी": 1, "फरवरी": 2, "मार्च": 3, "अप्रैल": 4, "मई": 5, "जून": 6, "जुलाई": 7, "अगस्त": 8, "सितंबर": 9,
    "अक्टूबर": 10, "नवंबर": 11, "दिसंबर": 12, "জানুয়ারি": 1, "ফেব্রুয়ারি": 2, "মার্চ": 3, "এপ্রিল": 4, "মে": 5,
    "জুন": 6, "জুলাই": 7, "আগস্ট": 8, "সেপ্টেম্বর": 9, "অক্টোবর": 10, "নভেম্বর": 11, "ডিসেম্বর": 12,
}  # fmt: skip

DOC_TYPES: dict[str, tuple[str, ...]] = {
    "income_certificate": ("income certificate", "certificate of income", "आय प्रमाण", "আয়ের শংসাপত্র", "আয় শংসাপত্র"),
    "caste_certificate": ("caste certificate", "scheduled caste", "scheduled tribe", "जाति प्रमाण", "জাতিগত শংসাপত্র"),
    "disability_certificate": ("disability certificate", "disability", "दिव्यांग", "विकलांग", "প্রতিবন্ধী"),
    "birth_certificate": ("birth certificate", "certificate of birth", "जन्म प्रमाण", "জন্ম শংসাপত্র"),
    "address_proof": ("residence certificate", "domicile", "residential certificate", "निवास प्रमाण", "বাসস্থানের"),
    "land_record": ("record of rights", "khatian", "land record", "खतौनी", "খতিয়ান"),
    "bank_passbook": ("passbook", "savings account", "ifsc", "पासबुक", "পাসবই"),
    "ration_card": ("ration card", "below poverty line", "राशन कार्ड", "রেশন কার্ড"),
    "enrolment_certificate": ("bonafide", "enrolment certificate", "studying in class", "अध्ययनरत", "পাঠরত"),
    "death_certificate_spouse": ("death certificate", "मृत्यु प्रमाण", "মৃত্যু শংসাপত্র"),
}
AADHAAR_MARKS = ("aadhaar", "unique identification authority", "आधार", "আধার", "uidai")

LABELS: dict[str, tuple[str, ...]] = {
    "name": (
        "name of the applicant", "applicant's name", "applicant name", "name of applicant", "name", "certified that", "certify that",
        "आवेदक का नाम", "नाम", "আবেদনকারীর নাম", "নাম",
    ),
    "date_of_birth": ("date of birth", "d.o.b", "dob", "born on", "जन्म तिथि", "जन्मतिथि", "জন্ম তারিখ"),
    "annual_income": (
        "annual family income", "annual income", "yearly income", "total income", "income from all sources",
        "वार्षिक आय", "বার্ষিক আয়",
    ),
    "address": ("permanent address", "address", "resident of", "residing at", "पता", "ঠিকানা"),
    "district": ("district", "dist", "जिला", "জেলা"),
    "certificate_number": (
        "certificate no", "certificate number", "memo no", "serial no", "प्रमाण पत्र संख्या", "শংসাপত্র নং",
    ),
    "issuing_authority": (
        "issuing authority", "issued by", "office of the", "जारीकर्ता", "कार्यालय", "প্রদানকারী", "কার্যালয়",
    ),
    "issued_on": ("date of issue", "issue date", "issued on", "dated", "जारी करने की तिथि", "প্রদানের তারিখ"),
    "valid_until": ("valid upto", "valid up to", "valid until", "valid till", "validity", "वैध", "বৈধতা"),
    "disability_percent": ("percentage of disability", "disability percentage", "extent of disability", "दिव्यांगता प्रतिशत", "প্রতিবন্ধকতার হার"),
    "category": ("category", "belongs to", "caste", "श्रेणी", "जाति", "শ্রেণি", "জাতি"),
    "land_area": ("total area", "area of land", "land area", "क्षेत्रफल", "জমির পরিমাণ"),
    "gender": ("sex", "gender", "लिंग", "লিঙ্গ"),
    "class": ("studying in class", "class", "कक्षा", "শ্রেণিতে"),
}  # fmt: skip
# fields worth showing per document type; the first list applies to every type
COMMON = ("name", "issuing_authority", "certificate_number", "issued_on", "valid_until", "district", "state")
EXPECTED: dict[str, tuple[str, ...]] = {
    "income_certificate": ("annual_income", "address"),
    "caste_certificate": ("category", "address"),
    "disability_certificate": ("disability_percent", "date_of_birth", "gender"),
    "birth_certificate": ("date_of_birth", "gender"),
    "address_proof": ("address", "date_of_birth"),
    "land_record": ("land_area",),
    "bank_passbook": ("address",),
    "ration_card": ("category", "address"),
    "enrolment_certificate": ("class", "date_of_birth"),
    "death_certificate_spouse": (),
}
REQUIRED = {
    "income_certificate": "annual_income",
    "caste_certificate": "category",
    "disability_certificate": "disability_percent",
    "birth_certificate": "date_of_birth",
    "land_record": "land_area",
}


@dataclass
class ExtractedField:
    field: str
    value: Any
    raw: str
    confidence: float
    warning: str | None = None


@dataclass
class Extraction:
    doc_type: str | None
    fields: list[ExtractedField]
    missing: list[str]
    quality: float
    facts: dict[str, Any] = field(default_factory=dict)  # proposed profile values, still unconfirmed
    contains_aadhaar: bool = False

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


# ---- identifiers we refuse to keep -------------------------------------------------------------------------
_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]  # fmt: skip
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]  # fmt: skip
_TWELVE = re.compile(r"(?<!\d)([2-9]\d{3})[ -]?(\d{4})[ -]?(\d{4})(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def is_aadhaar_number(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return len(digits) == 12 and c == 0


def redact(text: str) -> tuple[str, bool]:
    """Mask Aadhaar and PAN numbers. Returns (text, whether an Aadhaar number was present)."""
    found = False

    def mask(m: re.Match[str]) -> str:
        nonlocal found
        if is_aadhaar_number("".join(m.groups())):
            found = True
            return "XXXX XXXX XXXX"
        return m.group(0)

    return _PAN.sub("XXXXX0000X", _TWELVE.sub(mask, text.translate(_DIGITS))), found


# ---- value parsers -----------------------------------------------------------------------------------------
def parse_date(text: str) -> date | None:
    text = text.translate(_DIGITS)
    if m := re.search(r"(?<!\d)(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{4})(?!\d)", text):
        d, mo, y = map(int, m.groups())
    elif m := re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", text):
        y, mo, d = map(int, m.groups())
    elif m := re.search(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?[\s,\-]+([^\s\d,]{2,20})[\s,\-]+(\d{4})", text, re.I):
        d, y = int(m.group(1)), int(m.group(3))
        word = m.group(2).lower().strip(".,")
        mo = _MONTHS.get(word[:3]) or _MONTHS.get(word) or 0
    else:
        return None
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def parse_rupees(text: str) -> int | None:
    text = text.translate(_DIGITS)
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lac\b|लाख|লক্ষ)", text, re.I):
        return round(float(m.group(1)) * 100_000)
    # OCR often reads the thousands comma as a full stop, so "1.08.000" is accepted too
    m = re.search(r"(\d{1,3}(?:[,.]\d{2,3})*[,.]\d{3}|\d{3,})(?!\d)", text)
    return int(re.sub(r"[,.]", "", m.group(1))) if m else None


def _parse(name: str, raw: str) -> tuple[Any, str | None]:
    low = raw.translate(_DIGITS).lower()
    if name in ("date_of_birth", "issued_on", "valid_until"):
        d = parse_date(raw)
        if d is None:
            return None, None
        warning = None
        if name == "date_of_birth" and not date(1900, 1, 1) < d <= date.today():
            warning = "implausible_date"
        if name == "valid_until" and d < date.today():
            warning = "expired"
        return d.isoformat(), warning
    if name == "annual_income":
        amount = parse_rupees(raw)
        return amount, "check_amount" if amount is not None and not 1000 <= amount <= 50_000_000 else None
    if name == "disability_percent":
        m = re.search(r"(?<!\d)(\d{1,3})\s*(?:%|percent|प्रतिशत|শতাংশ)?", low)
        return (int(m.group(1)), None) if m and 0 < int(m.group(1)) <= 100 else (None, None)
    if name == "category":
        for code, marks in {
            "sc": ("scheduled caste", "अनुसूचित जाति", "তফসিলি জাতি", "(sc)"),
            "st": ("scheduled tribe", "अनुसूचित जनजाति", "তফসিলি উপজাতি", "(st)"),
            "obc": ("other backward", "obc", "अन्य पिछड़ा", "অন্যান্য অনগ্রসর"),
            "bpl": ("below poverty", "bpl", "बीपीएल", "বিপিএল"),
        }.items():
            if any(k in low for k in marks) or low.strip(" .:-") == code:
                return code, None
        return None, None
    if name == "gender":
        for code, marks in {
            "female": ("female", "महिला", "মহিলা", "স্ত্রী"),
            "male": ("male", "पुरुष", "পুরুষ"),
            "transgender": ("transgender",),
        }.items():
            if any(k in low for k in marks):
                return code, None
        return None, None
    if name == "land_area":
        m = re.search(r"(\d+(?:\.\d+)?)\s*(hectares?|ha\b|acres?|decimals?|bigha|हेक्टेयर|एकड़|একর|শতক|হেক্টর)", low)
        if not m:
            return None, None
        unit = m.group(2)
        factor = (
            1.0
            if unit.startswith(("ha", "hec", "हेक्टेयर", "হেক্টর"))
            else 0.4047
            if unit.startswith(("acre", "एकड़", "একর"))
            else 0.004047
            if unit.startswith(("decimal", "শতক"))
            else 0.1338
        )
        return round(float(m.group(1)) * factor, 3), "bigha_varies" if unit == "bigha" else None
    if name == "class":
        m = re.search(r"\b(\d{1,2})\b", low)
        roman = re.search(r"\b(xii|xi|x|ix|viii|vii|vi|v)\b", low)
        values = {"v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10, "xi": 11, "xii": 12}
        n = int(m.group(1)) if m else values[roman.group(1)] if roman else None
        return (n, None) if n is not None and 1 <= n <= 12 else (None, None)
    value = re.sub(r"\s+", " ", raw).strip(" .:-|_,;")
    if name == "name":
        value = re.split(
            r"\b(?:son|daughter|wife|s/o|d/o|w/o|resident|is |of village|aged|age)\b", value, maxsplit=1, flags=re.I
        )[0]
        value = re.sub(r"^(?:shri|smt|sri|mr|mrs|ms|kumari|श्री|श्रीमती|শ্রী|শ্রীমতী)\.?\s+", "", value.strip(), flags=re.I)
        value = value.strip(" .:-|_,;")
        if not 2 <= len(value) <= 60 or any(ch.isdigit() for ch in value):
            return None, None
    return (value[:200], None) if len(value) >= 2 else (None, None)


def _find(name: str, lines: list[str]) -> tuple[int, str] | None:
    """(line index, text after the label). A value may also sit on the line below its label."""
    for label in LABELS[name]:
        pattern = (
            rf"(?<![A-Za-z]){re.escape(label)}(?![A-Za-z])" if label.isascii() else re.escape(label)
        ) + r"\.?\s*(?:\(.*?\))?\s*[:\-=]?\s*"
        for i, line in enumerate(lines):
            m = re.search(pattern, line, re.I)
            if not m:
                continue
            rest = line[m.end() :].strip()
            if len(rest) < 2 and i + 1 < len(lines):
                rest = lines[i + 1].strip()
            if rest and _parse(name, rest)[0] is not None:
                return i, rest
    return None


def classify(text: str) -> str | None:
    low = text.lower()
    scores = {}
    for kind, marks in DOC_TYPES.items():
        # a phrase near the top is the document's title; the same phrase in the body may be a passing mention
        scores[kind] = sum(3 if m in low[:220] else 1 for m in marks if m in low)
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] else None


def is_aadhaar_card(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in AADHAAR_MARKS) and redact(text)[1]


def extract(result: OCRResult, expected_type: str | None = None) -> Extraction:
    text, has_aadhaar = redact(result.text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    line_conf: dict[int, list[float]] = {}
    for w in result.words:
        line_conf.setdefault(w.line, []).append(w.confidence)
    doc_type = classify(text) or expected_type
    wanted = [*EXPECTED.get(doc_type or "", ("date_of_birth", "address")), *COMMON]

    fields: list[ExtractedField] = []
    for name in wanted:
        if name == "state":
            low = text.lower().replace("&", "and")
            hit = next((s for s in STATES if s.replace("_", " ") in low), None)
            if hit is None and ("পশ্চিমবঙ্গ" in text or "पश्चिम बंगाल" in text):
                hit = "west_bengal"
            if hit:
                fields.append(ExtractedField("state", hit, hit.replace("_", " ").title(), 0.9))
            continue
        found = _find(name, lines)
        if found is None:
            continue
        index, raw = found
        value, warning = _parse(name, raw)
        confs = line_conf.get(index)
        confidence = sum(confs) / len(confs) if confs else 0.99  # a PDF text layer has no recognition error
        fields.append(ExtractedField(name, value, raw[:200], round(confidence, 3), warning))
    got = {f.field for f in fields}
    missing = [n for n in wanted if n not in got and n in (REQUIRED.get(doc_type or ""), "name", "date_of_birth")]
    quality = result.confidence if result.words else 0.99
    return Extraction(doc_type, fields, missing, round(quality, 3), facts_from(doc_type, fields), has_aadhaar)


def facts_from(doc_type: str | None, fields: list[ExtractedField] | dict[str, Any]) -> dict[str, Any]:
    """Translate document fields into profile facts. Called again on the values the user confirmed."""
    v = {f.field: f.value for f in fields} if isinstance(fields, list) else dict(fields)
    facts: dict[str, Any] = {}
    if v.get("date_of_birth") and doc_type != "death_certificate_spouse":
        born, today = date.fromisoformat(v["date_of_birth"]), date.today()
        if born <= today:
            facts["age"] = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if v.get("annual_income") is not None:
        facts["annual_income"] = int(v["annual_income"])
    if v.get("state") in STATES:
        facts["state"] = v["state"]
    if v.get("category") in ("sc", "st", "obc"):
        facts["social_category"] = v["category"]
    if v.get("category") == "bpl":
        facts["is_bpl"] = True
    if v.get("disability_percent") is not None:
        facts["disability_percent"] = int(v["disability_percent"])
    if v.get("gender"):
        facts["gender"] = v["gender"]
    if v.get("land_area") is not None:
        facts["land_holding_hectares"] = float(v["land_area"])
    if v.get("class") is not None and doc_type == "enrolment_certificate":
        facts["school_class"] = int(v["class"])
    if doc_type == "bank_passbook":
        facts["has_bank_account"] = True
    return facts
