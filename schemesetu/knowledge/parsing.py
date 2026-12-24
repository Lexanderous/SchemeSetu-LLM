"""Turn PDFs, web pages, text and scans into clean, positioned blocks.

Parsers only read: nothing in a document is executed, no external resource it references is fetched, and page
and size limits bound the work a hostile file can cause.
"""

from __future__ import annotations

import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b\u2060\ufeff]")
_SCRIPTS = {
    "hi": ("\u0900", "\u097f"),
    "bn": ("\u0980", "\u09ff"),
    "ta": ("\u0b80", "\u0bff"),
    "te": ("\u0c00", "\u0c7f"),
}
MIN_TEXT_PER_PAGE = 40  # fewer characters than this on a page with images means it is a scan


@dataclass
class Block:
    text: str
    page: int | None = None
    kind: str = "text"  # text | heading | table


@dataclass
class ParsedDocument:
    title: str
    blocks: list[Block]
    pages: int
    parser: str
    language: str = "en"
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)


class ParseError(ValueError):
    pass


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _CONTROL.sub("", text).replace("\u00a0", " ").replace("\u00ad", "")
    return re.sub(r"[ \t]+", " ", text).strip()


def detect_language(text: str) -> str:
    """Dominant script. Latin text is reported as English, the only Latin-script language we serve."""
    counts = Counter()
    for ch in text:
        if ch.isalpha():
            for lang, (lo, hi) in _SCRIPTS.items():
                if lo <= ch <= hi:
                    counts[lang] += 1
                    break
            else:
                counts["en"] += 1
    if not counts:
        return "en"
    lang, n = counts.most_common(1)[0]
    indic = [(c, code) for code, c in counts.items() if code != "en"]
    # a mostly Latin sentence with a scheme name in Bengali is English; the reverse is Bengali
    return max(indic)[1] if lang == "en" and indic and max(indic)[0] > 0.35 * n else lang


def _looks_like_heading(line: str) -> bool:
    words = line.split()
    if not 1 <= len(words) <= 14 or line.endswith((".", ";", ",")):
        return False
    if re.match(r"^(chapter|section|part|annexure|schedule)\b", line, re.I):
        return True
    if re.match(r"^\d+\.?\s+\D", line) and len(words) <= 10:
        return True
    return line.isupper() and len(line) > 4


def _table_text(rows: list[list[str | None]]) -> str:
    """Serialise a table so each row carries its column headers and still makes sense on its own."""
    cells = [[clean((c or "").replace("\n", " ")) for c in row] for row in rows]
    cells = [r for r in cells if any(r)]
    if not cells:
        return ""
    header, body = cells[0], cells[1:]
    if not body:
        return " | ".join(c for c in header if c)
    lines = []
    for row in body:
        pairs = [f"{h}: {c}" if h else c for h, c in zip(header, row, strict=False) if c]
        if pairs:
            lines.append("; ".join(pairs))
    return "\n".join(lines)


def _strip_furniture(pages: list[list[str]]) -> list[list[str]]:
    """Drop running headers, footers and page numbers: short lines repeated on at least half of the pages."""
    if len(pages) < 3:
        return pages
    seen: Counter[str] = Counter()
    for lines in pages:
        for line in {re.sub(r"\d+", "#", ln) for ln in lines[:3] + lines[-3:]}:
            seen[line] += 1
    furniture = {ln for ln, n in seen.items() if n >= max(3, len(pages) / 2) and len(ln) < 120}
    return [[ln for ln in lines if re.sub(r"\d+", "#", ln) not in furniture] for lines in pages]


def _paragraphs(lines: list[str]) -> list[Block]:
    """Re-join wrapped lines; start a new block at headings, numbered clauses and bullets."""
    blocks: list[Block] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            blocks.append(Block(clean(" ".join(current))))
            current.clear()

    for line in lines:
        if not line:
            flush()
        elif _looks_like_heading(line):
            flush()
            blocks.append(Block(line, kind="heading"))
        else:
            if re.match(r"^(\(?[a-z0-9]{1,3}[.)]|\d+(\.\d+)+|[-\u2022*])\s", line, re.I):
                flush()
            if current and current[-1].endswith("-") and line[:1].islower():
                current[-1] = current[-1][:-1] + line
            else:
                current.append(line)
            if line.endswith((".", ":", "\u0964")):
                flush()
    flush()
    return blocks


def parse_pdf(data: bytes, max_pages: int, ocr=None) -> ParsedDocument:
    try:
        import pdfplumber
    except ImportError:  # the browser demo has no pdfium build; plain text extraction still works
        return _parse_pdf_basic(data, max_pages)
    warnings: list[str] = []
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except Exception as exc:
        raise ParseError("this PDF could not be opened; it may be damaged or password-protected") from exc
    page_lines: list[list[str]] = []
    tables: dict[int, list[str]] = {}
    scanned = 0
    with pdf:
        total = len(pdf.pages)
        if total > max_pages:
            raise ParseError(f"the PDF has {total} pages; the limit is {max_pages}")
        title = clean(str((pdf.metadata or {}).get("Title") or ""))
        for number, page in enumerate(pdf.pages, start=1):
            found = page.find_tables()
            body = page
            for table in found:
                rendered = _table_text(table.extract())
                if rendered:
                    tables.setdefault(number, []).append(rendered)
                    x0, top, x1, bottom = table.bbox
                    body = body.filter(
                        lambda o, box=(x0, top, x1, bottom): (
                            not (
                                box[0] <= (o["x0"] + o["x1"]) / 2 <= box[2]
                                and box[1] <= (o["top"] + o["bottom"]) / 2 <= box[3]
                            )
                        )
                    )
            text = body.extract_text() or ""
            if len(text.strip()) < MIN_TEXT_PER_PAGE and page.images and not found:
                if ocr is None:
                    warnings.append(f"page {number} is a scan and no OCR engine is available")
                else:
                    text = ocr.read(page.to_image(resolution=200).original).text
                    scanned += 1
            page_lines.append([clean(ln) for ln in text.splitlines()])
            page.close()
    blocks: list[Block] = []
    for number, lines in enumerate(_strip_furniture(page_lines), start=1):
        for block in _paragraphs(lines):
            block.page = number
            blocks.append(block)
        blocks.extend(Block(t, page=number, kind="table") for t in tables.get(number, []))
    parser = "pdfplumber" + (f"+{ocr.name}" if scanned else "")
    return _finish(title, blocks, total, parser, warnings)


def _parse_pdf_basic(data: bytes, max_pages: int) -> ParsedDocument:
    from pdfminer.high_level import extract_text

    try:
        text = extract_text(io.BytesIO(data), maxpages=max_pages)
    except Exception as exc:
        raise ParseError("this PDF could not be opened; it may be damaged or password-protected") from exc
    pages = [[clean(ln) for ln in p.splitlines()] for p in text.split("\f") if p.strip()]
    blocks = []
    for number, lines in enumerate(_strip_furniture(pages), start=1):
        for block in _paragraphs(lines):
            block.page = number
            blocks.append(block)
    return _finish("", blocks, len(pages), "pdfminer", ["tables are read as plain text in this environment"])


def parse_html(data: bytes) -> ParsedDocument:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(data, "lxml")
    title = clean(soup.title.get_text(" ")) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg"]):
        tag.decompose()
    # text hidden from readers is a common carrier for instructions aimed at language models
    for tag in soup.select('[hidden], [aria-hidden="true"], [style*="display:none"], [style*="display: none"]'):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    blocks: list[Block] = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "table", "dt", "dd"]):
        if el.find_parent("table") or (el.name == "p" and el.find_parent("li")):
            continue
        if el.name == "table":
            rows = [[c.get_text(" ") for c in tr.find_all(["th", "td"])] for tr in el.find_all("tr")]
            text = _table_text(rows)
            kind = "table"
        else:
            text = clean(el.get_text(" "))
            kind = "heading" if el.name.startswith("h") else "text"
        if text:
            blocks.append(Block(text, kind=kind))
    return _finish(title, blocks, 1, "html")


def parse_text(data: bytes) -> ParsedDocument:
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ParseError("text files must be UTF-8") from exc
    title, blocks, pending = "", [], []
    for line in [*raw.splitlines(), ""]:
        if m := re.match(r"^(#{1,6})\s+(.*)$", line):
            blocks.extend(_paragraphs(pending))
            pending = []
            heading = clean(m.group(2))
            if len(m.group(1)) == 1 and not title:
                title = heading
            else:
                blocks.append(Block(heading, kind="heading"))
        else:
            pending.append(clean(line))
    blocks.extend(_paragraphs(pending))
    return _finish(title, blocks, 1, "text")


def _finish(
    title: str, blocks: list[Block], pages: int, parser: str, warnings: list[str] | None = None
) -> ParsedDocument:
    blocks = [b for b in blocks if b.text]
    if not blocks:
        raise ParseError("no readable text was found in this document")
    if not title:
        title = next((b.text for b in blocks if b.kind == "heading"), blocks[0].text)
    doc = ParsedDocument(title[:300], blocks, pages, parser, warnings=warnings or [])
    doc.language = detect_language(doc.text[:20000])
    return doc


def sniff(data: bytes) -> str | None:
    """Content type from the bytes themselves; the file name and declared type are never trusted."""
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    head = data[:2048].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")) or b"<body" in head:
        return "text/html"
    try:
        data[:4096].decode("utf-8", errors="strict" if len(data) <= 4096 else "ignore")
    except UnicodeDecodeError:
        return None
    return None if b"\x00" in data[:4096] else "text/plain"


def parse(data: bytes, max_pages: int = 60, ocr=None) -> ParsedDocument:
    mime = sniff(data)
    if mime == "application/pdf":
        return parse_pdf(data, max_pages, ocr)
    if mime == "text/html":
        return parse_html(data)
    if mime == "text/plain":
        return parse_text(data)
    if mime in ("image/png", "image/jpeg"):
        if ocr is None:
            raise ParseError("this is an image and no OCR engine is available")
        lines = [clean(ln) for ln in ocr.read_bytes(data).text.splitlines()]
        return _finish("", _paragraphs(lines), 1, ocr.name)
    raise ParseError("unsupported file type; use PDF, HTML, text, PNG or JPEG")
