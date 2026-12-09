"""The per-photo processing pipeline, shared by both queue backends.

download original from Drive -> decode at reduced scale -> upload preview +
thumbnail -> detect faces on the <=1280px working copy -> store embeddings.
"""
from __future__ import annotations

import logging

from sqlalchemy import delete
from sqlalchemy.orm import Session

from .config import settings
from .models import Event, Face, Photo, PhotoStatus

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 3


class PermanentError(Exception):
    """Retrying will not help (e.g. the file is not a decodable image)."""


def run_pipeline(db: Session, photo: Photo) -> int:
    """Process one photo that is already marked PROCESSING. Returns face count."""
    from .face_service import get_engine
    from .imaging import ImageDecodeError, make_derivatives
    from .storage import get_storage

    event = db.get(Event, photo.event_id)
    storage = get_storage()

    data = storage.download_bytes(photo.drive_original_id)
    try:
        der = make_derivatives(
            data,
            preview_max=settings.preview_max_side,
            working_max=settings.working_max_side,
            thumb_max=settings.thumb_max_side,
        )
    except ImageDecodeError as exc:
        raise PermanentError(str(exc)) from exc
    finally:
        del data  # free the original's bytes before running the models

    stem = photo.filename.rsplit(".", 1)[0][:150]
    if not photo.drive_preview_id:
        photo.drive_preview_id = storage.upload_bytes(
            der.preview_jpeg, f"{photo.id}_{stem}.jpg", "image/jpeg", event.drive_previews_id
        )
    if not photo.drive_thumb_id:
        photo.drive_thumb_id = storage.upload_bytes(
            der.thumb_jpeg, f"{photo.id}_{stem}.jpg", "image/jpeg", event.drive_thumbs_id
        )
    photo.width, photo.height = der.orig_width, der.orig_height
    db.commit()

    faces = get_engine().analyze_photo(der.working)
    der.working.close()

    db.execute(delete(Face).where(Face.photo_id == photo.id))
    for f in faces:
        db.add(
            Face(
                photo_id=photo.id,
                event_id=photo.event_id,
                bbox=f.bbox_rel,
                det_score=f.det_score,
                embedding=f.embedding.tolist(),
            )
        )
    photo.face_count = len(faces)
    photo.status = PhotoStatus.DONE
    photo.error = None
    db.commit()
    log.info("photo %s: %d faces", photo.id, len(faces))
    return len(faces)


def record_failure(db: Session, photo_id: int, exc: Exception) -> bool:
    """Mark a failed attempt. Returns True if the photo should be retried."""
    db.rollback()
    photo = db.get(Photo, photo_id)
    if photo is None:
        return False
    retry = not isinstance(exc, PermanentError) and photo.attempts < MAX_ATTEMPTS
    photo.status = PhotoStatus.PENDING if retry else PhotoStatus.FAILED
    photo.error = f"{type(exc).__name__}: {exc}"[:2000]
    db.commit()
    return retry
