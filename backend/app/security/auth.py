"""Password hashing and opaque, revocable browser sessions."""
from __future__ import annotations

import hashlib
import hmac
import base64
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


PASSWORD_HASHER = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
SESSION_LIFETIME = timedelta(minutes=30)


def hash_password(password: str) -> str:
    return PASSWORD_HASHER.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    if encoded.startswith("scrypt$"):
        try:
            _, salt, expected = encoded.split("$")
            actual = hashlib.scrypt(password.encode(), salt=base64.urlsafe_b64decode(salt + "=="), n=2**14, r=8, p=1)
            return hmac.compare_digest(base64.urlsafe_b64encode(actual).rstrip(b"=").decode("ascii"), expected)
        except (ValueError, TypeError):
            return False
    try:
        return PASSWORD_HASHER.verify(encoded, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_session() -> tuple[str, str, str, str, datetime]:
    """Return raw session/CSRF values, stored hashes, and expiry."""
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    csrf_hash = hashlib.sha256(csrf.encode()).hexdigest()
    expires = datetime.now(timezone.utc) + SESSION_LIFETIME
    return token, csrf, token_hash, csrf_hash, expires


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_matches(cookie_value: str | None, header_value: str | None) -> bool:
    return bool(cookie_value and header_value and hmac.compare_digest(cookie_value, header_value))


def verify_csrf_session(cookie_value: str | None, header_value: str | None, stored_hash: str) -> bool:
    if not csrf_matches(cookie_value, header_value):
        return False
    actual_hash = hashlib.sha256(cookie_value.encode()).hexdigest()
    return hmac.compare_digest(actual_hash, stored_hash)
