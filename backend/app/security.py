"""Admin auth, event PINs, and signed (expiring) tokens for guests and media links."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import Header, HTTPException, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .config import settings


def _serializer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.signing_secret, salt=salt)


# ------------------------------------------------------------------ admin ----
def require_admin(x_admin_key: str | None = Header(default=None)) -> None:
    if not x_admin_key or not hmac.compare_digest(x_admin_key, settings.admin_secret_key):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid admin key")


# -------------------------------------------------------------------- PINs ---
def hash_pin(pin: str) -> str:
    salt = secrets.token_hex(8)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 120_000).hex()
    return f"pbkdf2${salt}${digest}"


def verify_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return True
    try:
        _, salt, digest = stored.split("$")
    except ValueError:
        return False
    test = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 120_000).hex()
    return hmac.compare_digest(test, digest)


# ---------------------------------------------------------- guest tokens -----
def make_guest_token(event_id: int) -> str:
    return _serializer("guest").dumps({"e": event_id})


def check_guest_token(token: str | None, event_id: int) -> bool:
    if not token:
        return False
    try:
        data = _serializer("guest").loads(token, max_age=settings.guest_token_ttl_seconds)
    except (BadSignature, SignatureExpired):
        return False
    return data.get("e") == event_id


# ---------------------------------------------------------- media tokens -----
def make_media_token(photo_id: int) -> str:
    return _serializer("media").dumps(photo_id)


def check_media_token(token: str, photo_id: int) -> bool:
    try:
        data = _serializer("media").loads(token, max_age=settings.media_token_ttl_seconds)
        return data == photo_id
    except (BadSignature, SignatureExpired):
        return False


def make_zip_token(event_id: int, photo_ids: list[int]) -> str:
    # itsdangerous zlib-compresses payloads when it helps, keeping URLs short.
    return _serializer("zip").dumps({"e": event_id, "p": photo_ids})


def load_zip_token(token: str) -> dict | None:
    try:
        return _serializer("zip").loads(token, max_age=settings.media_token_ttl_seconds)
    except (BadSignature, SignatureExpired):
        return None
