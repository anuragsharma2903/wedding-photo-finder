"""Photographer / admin endpoints. All require the X-Admin-Key header."""
from __future__ import annotations

import io
import logging
import os
import tempfile

import qrcode
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..drive_sync import ensure_event_folders, sync_event
from ..imaging import ALLOWED_TYPES
from ..models import Event, Face, Photo, PhotoStatus
from ..schemas import EventCreate, EventOut, EventStats, EventUpdate, PhotoOut
from ..search_window import is_search_open
from ..security import hash_pin, require_admin
from ..storage import DriveStorage, StorageError, get_storage
from ..worker import enqueue_photo, requeue_stuck
from .common import guest_url, media_urls, random_suffix, slugify

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _stats(db: Session, event_id: int) -> EventStats:
    rows = db.execute(
        select(Photo.status, func.count()).where(Photo.event_id == event_id).group_by(Photo.status)
    ).all()
    counts = {s: c for s, c in rows}
    faces = db.scalar(select(func.count()).select_from(Face).where(Face.event_id == event_id)) or 0
    return EventStats(
        total=sum(counts.values()),
        pending=counts.get(PhotoStatus.PENDING, 0),
        processing=counts.get(PhotoStatus.PROCESSING, 0),
        done=counts.get(PhotoStatus.DONE, 0),
        failed=counts.get(PhotoStatus.FAILED, 0),
        faces=faces,
    )


def _event_out(db: Session, e: Event, with_stats: bool = False) -> EventOut:
    return EventOut(
        id=e.id,
        name=e.name,
        event_date=e.event_date,
        slug=e.slug,
        has_pin=bool(e.pin_hash),
        match_threshold=e.match_threshold,
        search_enabled=e.search_enabled,
        search_closes_on=e.search_closes_on,
        search_open=is_search_open(e),
        drive_folder_url=DriveStorage.folder_url(e.drive_originals_id),
        guest_url=guest_url(e.slug),
        created_at=e.created_at,
        stats=_stats(db, e.id) if with_stats else None,
    )


def _get_event(db: Session, event_id: int) -> Event:
    e = db.get(Event, event_id)
    if not e:
        raise HTTPException(404, "Event not found")
    return e


@router.post("/login")
def login() -> dict:
    return {"ok": True}


@router.get("/storage-check")
def storage_check() -> dict:
    try:
        return get_storage().ping()
    except StorageError as exc:
        raise HTTPException(500, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"Google Drive error: {exc}") from exc


# ----------------------------------------------------------------- events ---
@router.get("/events", response_model=list[EventOut])
def list_events(db: Session = Depends(get_db)):
    events = db.scalars(select(Event).order_by(Event.created_at.desc())).all()
    return [_event_out(db, e, with_stats=True) for e in events]


@router.post("/events", response_model=EventOut, status_code=201)
def create_event(body: EventCreate, db: Session = Depends(get_db)):
    base = slugify(body.slug or body.name)
    slug = base if body.slug else f"{base}-{random_suffix()}"
    if db.scalar(select(Event.id).where(Event.slug == slug)):
        raise HTTPException(409, "That slug is already taken")
    e = Event(
        name=body.name.strip(),
        event_date=body.event_date,
        slug=slug,
        pin_hash=hash_pin(body.access_pin) if body.access_pin else None,
        match_threshold=body.match_threshold,
        search_enabled=body.search_enabled,
        search_closes_on=body.search_closes_on,
    )
    db.add(e)
    db.commit()
    db.refresh(e)
    try:
        # Create the Drive folders now so photos can be uploaded in Drive right away.
        ensure_event_folders(db, e)
    except Exception:
        db.rollback()
        log.exception("could not create Drive folders for event %s yet", e.id)
    return _event_out(db, e, with_stats=True)


@router.get("/events/{event_id}", response_model=EventOut)
def get_event(event_id: int, db: Session = Depends(get_db)):
    return _event_out(db, _get_event(db, event_id), with_stats=True)


@router.patch("/events/{event_id}", response_model=EventOut)
def update_event(event_id: int, body: EventUpdate, db: Session = Depends(get_db)):
    e = _get_event(db, event_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        e.name = data["name"].strip()
    if "event_date" in data:
        e.event_date = data["event_date"]
    if "access_pin" in data:
        e.pin_hash = hash_pin(data["access_pin"]) if data["access_pin"] else None
    if "match_threshold" in data:
        e.match_threshold = data["match_threshold"]
    if "search_enabled" in data and data["search_enabled"] is not None:
        e.search_enabled = data["search_enabled"]
    if "search_closes_on" in data:
        e.search_closes_on = data["search_closes_on"]
    db.commit()
    return _event_out(db, e, with_stats=True)


@router.delete("/events/{event_id}", status_code=204)
def delete_event(event_id: int, db: Session = Depends(get_db)):
    e = _get_event(db, event_id)
    folder = e.drive_folder_id
    db.delete(e)
    db.commit()
    if folder:
        get_storage().delete(folder)  # deleting the folder removes everything inside
    return Response(status_code=204)


@router.get("/events/{event_id}/qr.png")
def event_qr(event_id: int, db: Session = Depends(get_db)):
    e = _get_event(db, event_id)
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=3)
    qr.add_data(guest_url(e.slug))
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
    return Response(
        buf.getvalue(),
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{e.slug}-qr.png"'},
    )


# ----------------------------------------------------------------- photos ---
@router.post("/events/{event_id}/photos")
def upload_photos(
    event_id: int,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    """Receive one or more photos, store originals in Drive, queue face processing.

    The frontend sends a few files per request in parallel, so each request
    stays far below Render's request timeout.
    """
    e = _get_event(db, event_id)
    try:
        ensure_event_folders(db, e)
    except StorageError as exc:
        raise HTTPException(500, str(exc)) from exc

    storage = get_storage()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    accepted, rejected = [], []
    for f in files:
        ctype = (f.content_type or "").lower()
        name = os.path.basename(f.filename or "photo.jpg")[:300]
        if ctype not in ALLOWED_TYPES:
            rejected.append({"filename": name, "reason": f"unsupported type {ctype or '?'}"})
            continue
        # Spool to a temp file so big uploads never sit fully in RAM.
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as tmp:
            size = 0
            while chunk := f.file.read(1024 * 1024):
                size += len(chunk)
                if size > max_bytes:
                    break
                tmp.write(chunk)
            if size > max_bytes:
                reason = f"larger than {settings.max_upload_mb} MB"
                rejected.append({"filename": name, "reason": reason})
                continue
            tmp.seek(0)
            try:
                drive_id = storage.upload_stream(tmp, name, ctype, e.drive_originals_id)
            except Exception as exc:
                log.exception("Drive upload failed for %s", name)
                rejected.append({"filename": name, "reason": f"storage error: {exc}"})
                continue
        photo = Photo(
            event_id=e.id,
            filename=name,
            content_type=ctype,
            size_bytes=size,
            drive_original_id=drive_id,
            status=PhotoStatus.PENDING,
        )
        db.add(photo)
        db.commit()
        try:
            enqueue_photo(photo.id)
        except Exception:
            # Redis briefly unavailable: the row stays 'pending' and gets
            # picked up by requeue_stuck later. Never lose the upload.
            log.exception("enqueue failed for photo %s", photo.id)
        accepted.append({"id": photo.id, "filename": name})
    return {"accepted": accepted, "rejected": rejected}


@router.get("/events/{event_id}/photos", response_model=list[PhotoOut])
def list_photos(
    event_id: int,
    status: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(60, ge=1, le=200),
    db: Session = Depends(get_db),
):
    _get_event(db, event_id)
    q = select(Photo).where(Photo.event_id == event_id)
    if status:
        q = q.where(Photo.status == status)
    photos = db.scalars(q.order_by(Photo.id.desc()).offset(offset).limit(limit)).all()
    return [
        PhotoOut(
            id=p.id,
            filename=p.filename,
            status=p.status,
            error=p.error,
            face_count=p.face_count,
            **media_urls(p),
        )
        for p in photos
    ]


@router.post("/events/{event_id}/sync-drive")
def sync_drive(event_id: int, db: Session = Depends(get_db)):
    """Import photos that were uploaded directly into the event's Drive folder."""
    e = _get_event(db, event_id)
    try:
        return sync_event(db, e)
    except StorageError as exc:
        raise HTTPException(500, str(exc)) from exc
    except Exception as exc:
        log.exception("drive sync failed")
        raise HTTPException(502, f"Google Drive error: {exc}") from exc


@router.post("/events/{event_id}/reprocess")
def reprocess(event_id: int, include_failed: bool = True, db: Session = Depends(get_db)):
    _get_event(db, event_id)
    n = requeue_stuck(event_id=event_id, include_failed=include_failed)
    return {"requeued": n}


@router.delete("/photos/{photo_id}", status_code=204)
def delete_photo(photo_id: int, db: Session = Depends(get_db)):
    p = db.get(Photo, photo_id)
    if not p:
        raise HTTPException(404, "Photo not found")
    ids = [p.drive_original_id, p.drive_preview_id, p.drive_thumb_id]
    db.delete(p)
    db.commit()
    storage = get_storage()
    for fid in ids:
        storage.delete(fid)
    return Response(status_code=204)
