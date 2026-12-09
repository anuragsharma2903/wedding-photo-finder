"""Helpers shared by route modules."""
from __future__ import annotations

import re
import secrets

from ..config import settings
from ..models import Photo
from ..security import make_media_token


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "event"


def random_suffix(n: int = 4) -> str:
    return secrets.token_hex(n)[:n]


def guest_url(slug: str) -> str:
    return f"{settings.public_frontend_url.rstrip('/')}/event/{slug}"


def media_urls(photo: Photo) -> dict[str, str | None]:
    """Relative, signed URLs; the frontend prefixes them with VITE_API_BASE_URL."""
    t = make_media_token(photo.id)
    return {
        "thumb_url": f"/api/media/{photo.id}/thumb?t={t}" if photo.drive_thumb_id else None,
        "preview_url": f"/api/media/{photo.id}/preview?t={t}" if photo.drive_preview_id else None,
        "download_url": f"/api/media/{photo.id}/original?t={t}",
    }
