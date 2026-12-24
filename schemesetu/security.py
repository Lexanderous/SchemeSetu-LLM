"""Key management, field and file encryption, password hashing, tokens and rate limiting.

One master secret (SCHEMESETU_SECRET_KEY, or a generated 0600 key file for local use) is expanded with HKDF
into independent sub-keys, so a certificate signing key never doubles as an encryption key.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from schemesetu.config import Settings

log = logging.getLogger(__name__)


class Keyring:
    def __init__(self, master: bytes) -> None:
        self._master = master
        self.fields = Fernet(base64.urlsafe_b64encode(self._derive("fields")))
        self.files = Fernet(base64.urlsafe_b64encode(self._derive("files")))
        self._signing = self._derive("certificates")
        self._lookup = self._derive("lookup")

    def _derive(self, purpose: str) -> bytes:
        info = f"schemesetu/v2/{purpose}".encode()
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(self._master)

    def sign(self, message: str) -> str:
        return hmac.new(self._signing, message.encode(), hashlib.sha256).hexdigest()

    def verify(self, message: str, signature: str) -> bool:
        return hmac.compare_digest(self.sign(message), signature)

    def pseudonym(self, value: str) -> str:
        """Keyed, non-reversible identifier for audit logs and analytics."""
        return hmac.new(self._lookup, value.encode(), hashlib.sha256).hexdigest()[:16]


_keyring: Keyring | None = None


def load_keyring(settings: Settings) -> Keyring:
    """Install the process-wide keyring used by encrypted columns."""
    global _keyring
    if settings.secret_key:
        if len(settings.secret_key) < 32:
            raise ValueError("SCHEMESETU_SECRET_KEY must be at least 32 characters")
        master = settings.secret_key.encode()
    else:
        path = settings.storage_dir / "secret.key"
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(secrets.token_urlsafe(48))
            log.warning("generated a local secret key at %s; set SCHEMESETU_SECRET_KEY in production", path)
        master = path.read_text().strip().encode()
    _keyring = Keyring(master)
    return _keyring


def keyring() -> Keyring:
    if _keyring is None:
        raise RuntimeError("keyring not loaded; call load_keyring(settings) first")
    return _keyring


class EncryptedJSON(TypeDecorator):
    """JSON value stored as authenticated ciphertext. Used for anything a citizen tells us about themselves."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect: Any) -> str | None:
        if value is None:
            return None
        return keyring().fields.encrypt(json.dumps(value, default=str).encode()).decode()

    def process_result_value(self, value: str | None, dialect: Any) -> Any:
        if value is None:
            return None
        try:
            return json.loads(keyring().fields.decrypt(value.encode()))
        except InvalidToken as exc:
            raise RuntimeError("cannot decrypt a stored value: the secret key has changed") from exc


# ---- passwords and tokens ------------------------------------------------------------------------------
_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(password: str, stored: str | None) -> bool:
    """Constant-shape check: an unknown account costs the same time as a wrong password."""
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except Argon2Error:
        return False


def new_token() -> tuple[str, str]:
    """(token for the client, hash for the database)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ---- rate limiting -------------------------------------------------------------------------------------
class RateLimiter:
    """Sliding-window limiter held in process memory (one instance per worker)."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_s: float) -> float | None:
        """Record a hit. Returns None when allowed, otherwise the number of seconds to wait."""
        if not self.enabled:
            return None
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window_s:
                hits.popleft()
            if len(hits) >= limit:
                return max(1.0, hits[0] + window_s - now)
            hits.append(now)
            if len(self._hits) > 20_000:  # bound memory under address-spraying clients
                for stale in [k for k, v in self._hits.items() if not v or v[-1] <= now - 3600]:
                    del self._hits[stale]
        return None
