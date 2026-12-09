"""Import photos that were uploaded directly into an event's Google Drive folder.

The photographer can either upload through the website or drop photos into
``Wedding Photo Finder/<event>/originals`` in Google Drive (any sub-folders are
included). A sync compares that folder with the database:

* image files the database doesn't know yet -> new Photo rows, queued for face processing
* photos whose original file was deleted/trashed in Drive -> removed from the app
* other file types (videos, HEIC, PDFs...) -> skipped and reported
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .imaging import ALLOWED_TYPES
from .models import Event, Photo, PhotoStatus

log = logging.getLogger(__name__)


def ensure_event_folders(db: Session, e: Event) -> None:
    if e.drive_originals_id:
        return
    from .storage import get_storage

    ids = get_storage().create_event_folders(e.slug)
    e.drive_folder_id = ids["folder"]
    e.drive_originals_id = ids["originals"]
    e.drive_previews_id = ids["previews"]
    e.drive_thumbs_id = ids["thumbs"]
    db.commit()


def sync_event(db: Session, e: Event) -> dict:
    from .storage import get_storage
    from .worker import enqueue_photo

    ensure_event_folders(db, e)
    storage = get_storage()
    files = storage.list_files(e.drive_originals_id)  # raises on API errors -> nothing removed

    images = {f["id"]: f for f in files if f.get("mimeType", "").lower() in ALLOWED_TYPES}
    skipped = [f["name"] for f in files if f["id"] not in images]
    max_bytes = settings.max_upload_mb * 1024 * 1024
    too_big = [f["name"] for f in images.values() if int(f.get("size") or 0) > max_bytes]
    for f in list(images.values()):
        if f["name"] in too_big:
            images.pop(f["id"])

    rows = db.scalars(select(Photo).where(Photo.event_id == e.id))
    existing = {p.drive_original_id: p for p in rows}
    all_ids = {f["id"] for f in files}

    added: list[int] = []
    for fid, f in images.items():
        if fid in existing:
            continue
        p = Photo(
            event_id=e.id,
            filename=f["name"][:300],
            content_type=f["mimeType"].lower(),
            size_bytes=int(f.get("size") or 0),
            drive_original_id=fid,
            status=PhotoStatus.PENDING,
        )
        db.add(p)
        db.flush()
        added.append(p.id)

    removed = 0
    leftovers: list[str | None] = []
    for fid, p in existing.items():
        if fid not in all_ids:  # original was deleted or trashed in Drive
            leftovers += [p.drive_preview_id, p.drive_thumb_id]
            db.delete(p)
            removed += 1
    db.commit()

    for fid in leftovers:  # previews/thumbnails of photos deleted in Drive
        storage.delete(fid)
    for pid in added:
        enqueue_photo(pid)
    if added or removed:
        log.info("drive sync event %s: +%d -%d", e.id, len(added), removed)
    return {
        "added": len(added),
        "removed": removed,
        "skipped": skipped[:50],
        "skipped_count": len(skipped),
        "too_big": too_big[:50],
    }


def sync_all_events() -> None:
    from .database import SessionLocal

    with SessionLocal() as db:
        for e in db.scalars(select(Event).where(Event.drive_originals_id.is_not(None))):
            try:
                sync_event(db, e)
            except Exception:
                db.rollback()
                log.exception("drive sync failed for event %s", e.id)
