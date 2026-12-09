import io

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image

from app.config import normalize_database_url
from app.imaging import ImageDecodeError, make_derivatives, open_oriented
from app.ratelimit import RateLimiter
from app.routes.common import slugify
from app.security import (
    check_guest_token,
    check_media_token,
    hash_pin,
    load_zip_token,
    make_guest_token,
    make_media_token,
    make_zip_token,
    verify_pin,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ],
)
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_pin_roundtrip():
    h = hash_pin("2468")
    assert verify_pin("2468", h)
    assert not verify_pin("1357", h)
    assert verify_pin("anything", None)


def test_tokens():
    assert check_guest_token(make_guest_token(7), 7)
    assert not check_guest_token(make_guest_token(7), 8)
    assert not check_guest_token("garbage", 7)
    assert check_media_token(make_media_token(42), 42)
    assert not check_media_token(make_media_token(42), 43)
    ids = list(range(1, 400))
    tok = make_zip_token(3, ids)
    assert load_zip_token(tok) == {"e": 3, "p": ids}
    assert len(tok) < 2000  # compressed enough for a URL


def test_slugify():
    assert slugify("Priya & Arjun's Wedding!") == "priya-arjun-s-wedding"
    assert slugify("!!!") == "event"


def _jpeg(w, h):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 150, 120)).save(buf, "JPEG", quality=90)
    return buf.getvalue()


def test_derivatives_sizes():
    d = make_derivatives(_jpeg(4000, 3000), preview_max=1920, working_max=1280, thumb_max=480)
    assert (d.orig_width, d.orig_height) == (4000, 3000)
    assert max(d.working.size) == 1280
    assert max(Image.open(io.BytesIO(d.preview_jpeg)).size) == 1920
    assert max(Image.open(io.BytesIO(d.thumb_jpeg)).size) == 480


def test_open_oriented_rejects_garbage():
    with pytest.raises(ImageDecodeError):
        open_oriented(b"not an image", 1280)


def test_rate_limiter():
    rl = RateLimiter(limit=2, window_seconds=60)
    rl.check("a")
    rl.check("a")
    with pytest.raises(HTTPException):
        rl.check("a")
    rl.check("b")


def test_health_and_admin_auth():
    from app.main import app

    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok"}
    assert client.post("/api/admin/login").status_code == 401
    assert client.post("/api/admin/login", headers={"X-Admin-Key": "test-admin"}).status_code == 200


def test_search_window():
    import datetime as dt

    from app.models import Event
    from app.search_window import is_search_open

    day = dt.date(2026, 12, 20)
    e = Event(name="x", slug="x", search_enabled=True, search_closes_on=None)
    assert is_search_open(e, today=day)
    e.search_enabled = False
    assert not is_search_open(e, today=day)  # switch OFF always wins
    e.search_enabled = True
    e.search_closes_on = day
    assert is_search_open(e, today=day)  # still open on the close day itself
    assert not is_search_open(e, today=day + dt.timedelta(days=1))
