"""Encrypted document storage and the upload -> read -> confirm workflow."""

from __future__ import annotations

import hashlib
import io
import logging
import re
import secrets
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.fernet import InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from schemesetu.catalog import DOCUMENT_KINDS
from schemesetu.config import Settings
from schemesetu.db.models import StoredBlob, UserDocument
from schemesetu.documents.extract import Extraction, extract, facts_from, is_aadhaar_card, parse_date
from schemesetu.documents.ocr import OCRError, OCRResult, get_ocr, open_image
from schemesetu.jobs import JobQueue
from schemesetu.knowledge.parsing import ParseError, sniff
from schemesetu.security import keyring

log = logging.getLogger(__name__)
ACCEPTED = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}
MAX_DOCUMENTS = 40
MAX_DOC_PAGES = 8
EDITABLE = {
    "name", "date_of_birth", "annual_income", "address", "district", "state", "certificate_number",
    "issuing_authority", "issued_on", "valid_until", "disability_percent", "category", "land_area", "gender", "class",
}  # fmt: skip


class DocumentError(ValueError):
    pass


class FileStore:
    """Files are encrypted before they touch the disk and are named with random keys."""

    def __init__(self, root: Path | None, session: sessionmaker) -> None:
        self.root = root
        self.Session = session
        if root is not None:
            root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def put(self, data: bytes) -> str:
        key = secrets.token_hex(24)
        sealed = keyring().files.encrypt(data)
        if self.root is None:
            with self.Session.begin() as s:
                s.add(StoredBlob(key=key, data=sealed))
        else:
            path = self.root / key
            path.write_bytes(sealed)
            path.chmod(0o600)
        return key

    def get(self, key: str) -> bytes:
        if self.root is None:
            with self.Session() as s:
                blob = s.get(StoredBlob, key)
                sealed = blob.data if blob else None
        else:
            path = self.root / key
            sealed = path.read_bytes() if path.exists() else None
        if sealed is None:
            raise KeyError(key)
        try:
            return keyring().files.decrypt(sealed)
        except InvalidToken as exc:
            raise DocumentError("the stored file cannot be decrypted") from exc

    def delete(self, key: str) -> None:
        if self.root is None:
            with self.Session.begin() as s:
                if blob := s.get(StoredBlob, key):
                    s.delete(blob)
        else:
            (self.root / key).unlink(missing_ok=True)


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w .()\-]", "_", name.replace("\\", "/").rsplit("/", 1)[-1], flags=re.UNICODE).strip(" .")
    return name[-120:] or "document"


class DocumentService:
    def __init__(self, session: sessionmaker, settings: Settings, jobs: JobQueue) -> None:
        self.Session = session
        self.settings = settings
        self.jobs = jobs
        self.ocr = get_ocr(settings.ocr_languages)
        self.store = FileStore(None if settings.demo else settings.storage_dir / "documents", session)
        jobs.register("read_document", self._read_job)

    # ---- upload --------------------------------------------------------------------------------------
    def upload(self, user_id: str, file_name: str, data: bytes, expected: str | None = None) -> str:
        limit = self.settings.max_upload_mb * 1024 * 1024
        if not data:
            raise DocumentError("the file is empty")
        if len(data) > limit:
            raise DocumentError(f"the file is larger than {self.settings.max_upload_mb} MB")
        mime = sniff(data)
        if mime not in ACCEPTED:
            raise DocumentError("only PDF, JPG and PNG files are accepted")
        if expected is not None and expected not in DOCUMENT_KINDS:
            raise DocumentError("unknown document type")
        if mime != "application/pdf":
            data = self._reencode(data)
            mime = "image/jpeg"
        digest = hashlib.sha256(data).hexdigest()
        with self.Session() as s:
            mine = s.execute(select(UserDocument.id, UserDocument.sha256).where(UserDocument.user_id == user_id)).all()
        if len(mine) >= MAX_DOCUMENTS:
            raise DocumentError(f"you can keep up to {MAX_DOCUMENTS} documents; delete one first")
        if any(row.sha256 == digest for row in mine):
            raise DocumentError("you have already uploaded this file")
        key = self.store.put(data)
        with self.Session.begin() as s:
            doc = UserDocument(
                user_id=user_id,
                file_name=_safe_name(file_name),
                mime=mime,
                size=len(data),
                sha256=digest,
                storage_key=key,
                doc_type=expected,
                delete_after=date.today() + timedelta(days=self.settings.document_retention_days),
            )
            s.add(doc)
            s.flush()
            doc_id = doc.id
        self.jobs.submit("read_document", {"document_id": doc_id})
        return doc_id

    @staticmethod
    def _reencode(data: bytes) -> bytes:
        """Decode and re-encode images: drops EXIF location data and anything hidden after the pixels."""
        try:
            image = open_image(data)
        except OCRError as exc:
            raise DocumentError(str(exc)) from exc
        image.thumbnail((3000, 3000))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=88)
        return buffer.getvalue()

    # ---- reading -------------------------------------------------------------------------------------
    def _read_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        doc_id = payload["document_id"]
        with self.Session.begin() as s:
            doc = s.get(UserDocument, doc_id)
            if doc is None:
                return {"skipped": "deleted"}
            doc.status = "processing"
            key, mime, expected = doc.storage_key, doc.mime, doc.doc_type
        try:
            text, engine, pages = self.read(self.store.get(key), mime)
            if is_aadhaar_card(text.text):
                self.store.delete(key)
                raise DocumentError(
                    "This looks like an Aadhaar card. SchemeSetu does not need or keep Aadhaar numbers, "
                    "so the file has been deleted."
                )
            result: Extraction = extract(text, expected)
            values = {"status": "needs_review", "extraction": result.to_json(), "error": None}
            values |= {"doc_type": result.doc_type, "engine": engine, "pages": pages}
        except (DocumentError, OCRError, ParseError) as exc:
            values = {"status": "failed", "error": str(exc)[:300]}
        except Exception:
            log.exception("reading document %s failed", doc_id)
            values = {"status": "failed", "error": "This document could not be read. Try a clearer photo or a PDF."}
        with self.Session.begin() as s:
            doc = s.get(UserDocument, doc_id)
            if doc is not None:
                for k, v in values.items():
                    setattr(doc, k, v)
        return {"status": values["status"]}

    def read(self, data: bytes, mime: str) -> tuple[OCRResult, str, int]:
        """Text of a document, from its text layer when it has one and from OCR otherwise."""
        if mime != "application/pdf":
            return self._require_ocr().read(open_image(data)), self._require_ocr().name, 1
        try:
            import pdfplumber
        except ImportError:
            from pdfminer.high_level import extract_text

            text = extract_text(io.BytesIO(data), maxpages=MAX_DOC_PAGES)
            if len(text.strip()) < 40:
                raise DocumentError("this PDF is a scan and text recognition is not available here") from None
            return OCRResult(text), "pdf-text", text.count("\f") or 1
        try:
            pdf = pdfplumber.open(io.BytesIO(data))
        except Exception as exc:
            raise DocumentError("this PDF could not be opened; it may be damaged or password-protected") from exc
        with pdf:
            if len(pdf.pages) > MAX_DOC_PAGES:
                raise DocumentError(f"supporting documents can have up to {MAX_DOC_PAGES} pages")
            text = "\n".join(p.extract_text() or "" for p in pdf.pages)
            if len(text.strip()) >= 40:
                return OCRResult(text), "pdf-text", len(pdf.pages)
            ocr, merged = self._require_ocr(), OCRResult("")
            for page in pdf.pages:
                part = ocr.read(page.to_image(resolution=200).original)
                offset = merged.text.count("\n") + 1 if merged.text else 0
                for w in part.words:
                    w.line += offset
                merged.words.extend(part.words)
                merged.text = f"{merged.text}\n{part.text}" if merged.text else part.text
            return merged, ocr.name, len(pdf.pages)

    def _require_ocr(self):
        if self.ocr is None:
            raise DocumentError(
                "Text recognition is not available here, so photos and scans cannot be read. "
                "Upload a PDF with a text layer, or enter the details yourself."
            )
        return self.ocr

    # ---- access --------------------------------------------------------------------------------------
    def _own(self, s: Any, user_id: str, doc_id: str) -> UserDocument:
        doc = s.get(UserDocument, doc_id)
        if doc is None or doc.user_id != user_id:
            raise KeyError(doc_id)
        return doc

    def list(self, user_id: str) -> list[dict[str, Any]]:
        with self.Session() as s:
            q = select(UserDocument).where(UserDocument.user_id == user_id).order_by(UserDocument.created_at.desc())
            return [document_dict(d) for d in s.scalars(q)]

    def get(self, user_id: str, doc_id: str) -> dict[str, Any]:
        with self.Session() as s:
            return document_dict(self._own(s, user_id, doc_id))

    def confirmed_kinds(self, user_id: str) -> set[str]:
        with self.Session() as s:
            rows = s.execute(
                select(UserDocument.doc_type, UserDocument.expires_on).where(
                    UserDocument.user_id == user_id, UserDocument.status == "confirmed"
                )
            )
            return {kind for kind, expires in rows if kind and (expires is None or expires >= date.today())}

    def preview(self, user_id: str, doc_id: str) -> bytes:
        """First page as a PNG. Rendering to pixels means no active PDF content ever reaches the browser."""
        with self.Session() as s:
            doc = self._own(s, user_id, doc_id)
            key, mime = doc.storage_key, doc.mime
        data = self.store.get(key)
        if mime == "application/pdf":
            try:
                import pdfplumber
            except ImportError as exc:
                raise DocumentError("PDF preview is not available here") from exc
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                image = pdf.pages[0].to_image(resolution=110).original
        else:
            image = open_image(data)
        image.thumbnail((1400, 1800))
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, "PNG")
        return buffer.getvalue()

    # ---- confirmation --------------------------------------------------------------------------------
    def confirm(self, user_id: str, doc_id: str, doc_type: str, values: dict[str, Any]) -> dict[str, Any]:
        """Record what the person confirmed. Returns the profile facts that follow from it."""
        if doc_type not in DOCUMENT_KINDS:
            raise DocumentError("choose what kind of document this is")
        clean: dict[str, Any] = {}
        for name, value in values.items():
            if name not in EDITABLE:
                raise DocumentError(f"unknown field: {name}")
            if value in (None, ""):
                continue
            if name in ("date_of_birth", "issued_on", "valid_until"):
                parsed = parse_date(str(value))
                if parsed is None:
                    raise DocumentError(f"{name.replace('_', ' ')} is not a valid date")
                value = parsed.isoformat()
            elif name in ("annual_income", "disability_percent", "class"):
                value = int(str(value).replace(",", ""))
            elif name == "land_area":
                value = float(value)
            else:
                value = str(value).strip()[:300]
            clean[name] = value
        with self.Session.begin() as s:
            doc = self._own(s, user_id, doc_id)
            if doc.status not in ("needs_review", "confirmed"):
                raise DocumentError("this document has not been read yet")
            before = {f["field"]: f["value"] for f in (doc.extraction or {}).get("fields", [])}
            corrected = sorted(k for k in clean if k in before and str(before[k]) != str(clean[k]))
            doc.status, doc.doc_type = "confirmed", doc_type
            doc.confirmed_at = datetime.now(UTC)
            doc.expires_on = date.fromisoformat(clean["valid_until"]) if clean.get("valid_until") else None
            doc.extraction = {**(doc.extraction or {}), "confirmed": clean, "corrected": corrected}
            total = len(before)
        return {
            "facts": facts_from(doc_type, clean),
            "corrected": corrected,
            "extracted": total,
            "expires_on": clean.get("valid_until"),
        }

    def delete(self, user_id: str, doc_id: str) -> None:
        with self.Session.begin() as s:
            doc = self._own(s, user_id, doc_id)
            key = doc.storage_key
            s.delete(doc)
        self.store.delete(key)

    def delete_all(self, user_id: str) -> None:
        for doc in self.list(user_id):
            self.delete(user_id, doc["id"])

    def purge_expired(self) -> int:
        with self.Session() as s:
            q = select(UserDocument.user_id, UserDocument.id).where(UserDocument.delete_after < date.today())
            rows = s.execute(q).all()
        for user_id, doc_id in rows:
            self.delete(user_id, doc_id)
        return len(rows)


def document_dict(d: UserDocument) -> dict[str, Any]:
    expiry = None
    if d.expires_on:
        days = (d.expires_on - date.today()).days
        expiry = {"on": d.expires_on, "days": days, "state": "expired" if days < 0 else "soon" if days <= 60 else "ok"}
    return {
        "id": d.id,
        "file_name": d.file_name,
        "mime": d.mime,
        "size": d.size,
        "status": d.status,
        "doc_type": d.doc_type,
        "engine": d.engine,
        "pages": d.pages,
        "extraction": d.extraction,
        "error": d.error,
        "expiry": expiry,
        "delete_after": d.delete_after,
        "created_at": d.created_at,
        "confirmed_at": d.confirmed_at,
    }
