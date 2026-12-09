"""End-to-end: create event -> upload -> worker processes -> selfie search -> media/zip.

Google Drive is replaced by an in-memory fake; Postgres and the real face
models are used. Needs TEST_DATABASE_URL and the downloaded model pack.
"""
import glob
import io
import os
import urllib.request
import uuid
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import settings

SAMPLE = (
    "https://raw.githubusercontent.com/deepinsight/insightface/master/"
    "python-package/insightface/data/images/t1.jpg"
)
pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL")
    or not glob.glob(os.path.join(settings.model_dir, settings.model_pack, "**", "*.onnx"),
                     recursive=True),
    reason="needs TEST_DATABASE_URL and model pack",
)


class FakeDrive:
    def __init__(self):
        self.files = {}
        self.meta = {}  # fid -> (name, mime, parent)

    def create_event_folders(self, slug):
        return {k: f"{slug}-{k}" for k in ("folder", "originals", "previews", "thumbs")}

    def upload_stream(self, fileobj, name, mime, parent):
        fid = uuid.uuid4().hex
        self.files[fid] = fileobj.read()
        self.meta[fid] = (name, mime, parent)
        return fid

    def list_files(self, folder_id):
        return [
            {"id": fid, "name": n, "mimeType": m, "size": str(len(self.files[fid]))}
            for fid, (n, m, parent) in self.meta.items()
            if parent == folder_id and fid in self.files
        ]

    @staticmethod
    def folder_url(folder_id):
        return f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else None

    def upload_bytes(self, data, name, mime, parent):
        return self.upload_stream(io.BytesIO(data), name, mime, parent)

    def download_bytes(self, fid):
        return self.files[fid]

    def iter_file(self, fid, chunk_size=65536):
        data = self.files[fid]
        for i in range(0, len(data), chunk_size):
            yield data[i : i + chunk_size]

    def delete(self, fid):
        self.files.pop(fid, None)
        self.meta.pop(fid, None)


@pytest.fixture()
def env(monkeypatch):
    from alembic.config import Config

    from alembic import command
    from app import storage as storage_mod
    from app.database import ensure_pgvector
    from app.routes import admin as admin_mod

    ensure_pgvector()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "alembic"))
    command.upgrade(cfg, "head")

    fake = FakeDrive()
    monkeypatch.setattr(storage_mod, "_storage", fake)
    queued = []
    monkeypatch.setattr(admin_mod, "enqueue_photo", queued.append)
    from app import worker as worker_mod

    monkeypatch.setattr(worker_mod, "enqueue_photo", queued.append)  # used by drive sync
    try:
        with urllib.request.urlopen(SAMPLE, timeout=30) as r:
            sample = r.read()
    except Exception as exc:
        pytest.skip(f"sample unavailable: {exc}")
    return fake, queued, sample


def test_full_flow(env):
    from app.main import app
    from app.worker import process_one

    fake, queued, sample = env
    c = TestClient(app)
    H = {"X-Admin-Key": "test-admin"}

    ev = c.post("/api/admin/events", json={"name": "E2E Wedding", "access_pin": "1234"}, headers=H)
    assert ev.status_code == 201, ev.text
    ev = ev.json()

    r = c.post(
        f"/api/admin/events/{ev['id']}/photos",
        files=[("files", ("group.jpg", sample, "image/jpeg")),
               ("files", ("notes.txt", b"hello", "text/plain"))],
        headers=H,
    )
    body = r.json()
    assert len(body["accepted"]) == 1 and len(body["rejected"]) == 1
    assert queued == [body["accepted"][0]["id"]]

    assert process_one(queued[0]) is True  # run the worker step inline
    stats = c.get(f"/api/admin/events/{ev['id']}", headers=H).json()["stats"]
    assert stats["done"] == 1 and stats["faces"] >= 4

    assert c.get(f"/api/admin/events/{ev['id']}/qr.png", headers=H).content[:4] == b"\x89PNG"

    # Guest flow
    slug = ev["slug"]
    assert c.get(f"/api/events/{slug}").json()["requires_pin"] is True
    assert c.post(f"/api/events/{slug}/unlock", json={"pin": "0000"}).status_code == 403
    token = c.post(f"/api/events/{slug}/unlock", json={"pin": "1234"}).json()["guest_token"]

    img = Image.open(io.BytesIO(sample)).convert("RGB")
    w, h = img.size
    from app.face_service import get_engine
    from app.imaging import open_oriented

    faces = get_engine().analyze_photo(open_oriented(sample, settings.working_max_side))
    x1, y1, x2, y2 = faces[0].bbox_rel
    crop = img.crop((int(max(0, x1 - .08) * w), int(max(0, y1 - .1) * h),
                     int(min(1, x2 + .08) * w), int(min(1, y2 + .1) * h))).resize((360, 450))
    buf = io.BytesIO()
    crop.save(buf, "JPEG")
    selfie = buf.getvalue()

    no_pin = c.post(f"/api/events/{slug}/search", files={"selfie": ("s.jpg", selfie, "image/jpeg")},
                    data={"consent": "true"})
    assert no_pin.status_code == 401
    no_consent = c.post(f"/api/events/{slug}/search",
                        files={"selfie": ("s.jpg", selfie, "image/jpeg")},
                        data={"consent": "false"}, headers={"X-Guest-Token": token})
    assert no_consent.status_code == 400

    res = c.post(f"/api/events/{slug}/search", files={"selfie": ("s.jpg", selfie, "image/jpeg")},
                 data={"consent": "true"}, headers={"X-Guest-Token": token})
    assert res.status_code == 200, res.text
    res = res.json()
    assert res["count"] == 1
    m = res["matches"][0]
    assert m["similarity"] > 0.6

    thumb = c.get(m["thumb_url"])
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/jpeg"
    assert c.get(m["download_url"]).content == sample
    assert c.get(m["thumb_url"].split("?")[0] + "?t=bad").status_code == 403

    z = c.get(res["zip_url"])
    assert z.status_code == 200
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        assert len(zf.namelist()) == 1
        assert zf.read(zf.namelist()[0]) == sample

    # Nothing about the selfie is persisted.
    assert len(fake.files) == 3  # original + preview + thumb only

    assert c.delete(f"/api/admin/events/{ev['id']}", headers=H).status_code == 204


def test_corrupt_photo_fails_permanently(env):
    from app.main import app
    from app.worker import process_one

    fake, queued, _ = env
    c = TestClient(app)
    H = {"X-Admin-Key": "test-admin"}
    ev = c.post("/api/admin/events", json={"name": "Corrupt"}, headers=H).json()
    r = c.post(f"/api/admin/events/{ev['id']}/photos",
               files=[("files", ("broken.jpg", b"\xff\xd8not really a jpeg", "image/jpeg"))],
               headers=H)
    pid = r.json()["accepted"][0]["id"]
    assert process_one(pid) is True
    photos = c.get(f"/api/admin/events/{ev['id']}/photos", headers=H).json()
    assert photos[0]["status"] == "failed" and "decode" in photos[0]["error"].lower()
    # "Retry failed" puts it back in the queue
    assert c.post(f"/api/admin/events/{ev['id']}/reprocess", headers=H).json()["requeued"] == 1
    c.delete(f"/api/admin/events/{ev['id']}", headers=H)


def test_search_switch_blocks_guests(env):
    import datetime as dt

    from app.main import app

    _, _, sample = env
    c = TestClient(app)
    H = {"X-Admin-Key": "test-admin"}
    ev = c.post("/api/admin/events", json={"name": "Switch", "access_pin": "11"}, headers=H).json()
    slug = ev["slug"]
    assert ev["search_open"] is True
    selfie = {"selfie": ("s.jpg", sample, "image/jpeg")}

    # Turn OFF
    ev = c.patch(f"/api/admin/events/{ev['id']}", json={"search_enabled": False}, headers=H).json()
    assert ev["search_open"] is False
    pub = c.get(f"/api/events/{slug}").json()
    assert pub["search_open"] is False and "closed" in pub["closed_message"]
    assert c.post(f"/api/events/{slug}/unlock", json={"pin": "11"}).status_code == 403
    assert c.post(f"/api/events/{slug}/search", files=selfie, data={"consent": "true"}).status_code == 403

    # Back ON, but with a close date in the past
    yesterday = (dt.date.today() - dt.timedelta(days=2)).isoformat()
    ev = c.patch(f"/api/admin/events/{ev['id']}",
                 json={"search_enabled": True, "search_closes_on": yesterday}, headers=H).json()
    assert ev["search_open"] is False

    # Remove the date: open again
    ev = c.patch(f"/api/admin/events/{ev['id']}", json={"search_closes_on": None}, headers=H).json()
    assert ev["search_open"] is True
    assert c.post(f"/api/events/{slug}/unlock", json={"pin": "11"}).status_code == 200
    c.delete(f"/api/admin/events/{ev['id']}", headers=H)


def test_photos_uploaded_directly_in_drive(env):
    from app.main import app
    from app.worker import process_one

    fake, queued, sample = env
    c = TestClient(app)
    H = {"X-Admin-Key": "test-admin"}
    ev = c.post("/api/admin/events", json={"name": "Drive upload"}, headers=H).json()
    assert ev["drive_folder_url"].endswith(f"{ev['slug']}-originals")  # folders made at creation

    # The photographer drops 2 photos + 1 video straight into the Drive folder.
    folder = f"{ev['slug']}-originals"
    a = fake.upload_bytes(sample, "IMG_001.jpg", "image/jpeg", folder)
    fake.upload_bytes(sample, "IMG_002.jpg", "image/jpeg", folder)
    fake.upload_bytes(b"video", "clip.mp4", "video/mp4", folder)

    r = c.post(f"/api/admin/events/{ev['id']}/sync-drive", headers=H).json()
    assert r["added"] == 2 and r["skipped_count"] == 1 and r["skipped"] == ["clip.mp4"]
    assert len(queued) == 2
    for pid in queued:
        assert process_one(pid)
    stats = c.get(f"/api/admin/events/{ev['id']}", headers=H).json()["stats"]
    assert stats["done"] == 2 and stats["faces"] >= 8

    # Syncing again adds nothing new.
    assert c.post(f"/api/admin/events/{ev['id']}/sync-drive", headers=H).json()["added"] == 0

    # Deleting a photo in Drive removes it from the app (and its preview/thumbnail).
    n_files = len(fake.files)
    fake.delete(a)
    r = c.post(f"/api/admin/events/{ev['id']}/sync-drive", headers=H).json()
    assert r["removed"] == 1
    assert len(fake.files) == n_files - 3  # original + preview + thumb gone
    assert c.get(f"/api/admin/events/{ev['id']}", headers=H).json()["stats"]["total"] == 1
    c.delete(f"/api/admin/events/{ev['id']}", headers=H)
