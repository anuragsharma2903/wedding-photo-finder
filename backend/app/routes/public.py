"""Guest-facing endpoints: event lookup, PIN unlock, selfie search, zip download."""
from __future__ import annotations

import logging
from zipfile import ZIP_STORED

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..imaging import ImageDecodeError, open_oriented
from ..models import Event, Face, Photo, PhotoStatus
from ..ratelimit import client_ip, pin_limiter, search_limiter
from ..schemas import MatchOut, PublicEvent, SearchOut, UnlockIn, UnlockOut
from ..search_window import CLOSED_MESSAGE, is_search_open, require_search_open
from ..security import (
    check_guest_token,
    load_zip_token,
    make_guest_token,
    make_zip_token,
    verify_pin,
)
from .common import media_urls

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["guest"])


def _event_by_slug(db: Session, slug: str) -> Event:
    e = db.scalar(select(Event).where(Event.slug == slug))
    if not e:
        raise HTTPException(404, "Event not found")
    return e


@router.get("/events/{slug}", response_model=PublicEvent)
def public_event(slug: str, db: Session = Depends(get_db)):
    e = _event_by_slug(db, slug)
    open_ = is_search_open(e)
    return PublicEvent(
        name=e.name,
        event_date=e.event_date,
        slug=e.slug,
        requires_pin=bool(e.pin_hash),
        search_open=open_,
        closed_message=None if open_ else CLOSED_MESSAGE,
    )


@router.post("/events/{slug}/unlock", response_model=UnlockOut)
def unlock(slug: str, body: UnlockIn, request: Request, db: Session = Depends(get_db)):
    pin_limiter.check(f"{client_ip(request)}:{slug}")
    e = _event_by_slug(db, slug)
    require_search_open(e)
    if not verify_pin(body.pin.strip(), e.pin_hash):
        raise HTTPException(403, "Wrong PIN")
    return UnlockOut(guest_token=make_guest_token(e.id))


def find_matches(db: Session, event_id: int, embedding: list[float], threshold: float):
    """Cosine-similarity search restricted to one event.

    ``<=>`` is pgvector's cosine *distance* (1 - cosine similarity). Because the
    filter is per event (typically a few thousand to tens of thousands of
    faces), an exact scan over the event's rows is fast (well under a second)
    and, unlike an ANN index combined with a WHERE filter, never silently drops
    true matches. Several faces in one photo can match (mirror selfies, prints);
    GROUP BY keeps the best score per photo.
    """
    dist = Face.embedding.cosine_distance(embedding)
    sim = func.max(1 - dist).label("sim")
    rows = db.execute(
        select(Face.photo_id, sim)
        .where(Face.event_id == event_id, dist <= 1 - threshold)
        .group_by(Face.photo_id)
        .order_by(desc("sim"))
        .limit(settings.max_results)
    ).all()
    return [(pid, float(s)) for pid, s in rows]


@router.post("/events/{slug}/search", response_model=SearchOut)
def search(
    slug: str,
    request: Request,
    selfie: UploadFile = File(...),
    consent: bool = Form(...),
    x_guest_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    search_limiter.check(client_ip(request))
    e = _event_by_slug(db, slug)
    require_search_open(e)
    if e.pin_hash and not check_guest_token(x_guest_token, e.id):
        raise HTTPException(401, "PIN required")
    if not consent:
        raise HTTPException(400, "Biometric consent is required to search.")

    # The selfie is only ever held in this request's memory: never written to
    # disk, Drive or the database, and the embedding is discarded after the query.
    data = selfie.file.read(settings.max_selfie_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_selfie_mb * 1024 * 1024:
        raise HTTPException(413, f"Selfie must be under {settings.max_selfie_mb} MB")
    try:
        img = open_oriented(data, settings.working_max_side)
    except ImageDecodeError as exc:
        raise HTTPException(400, "Could not read that image. Try a JPEG or PNG.") from exc
    finally:
        del data

    from ..face_service import NoFaceFound, get_engine

    try:
        face = get_engine().embed_selfie(img)
    except NoFaceFound as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        img.close()

    threshold = e.match_threshold or settings.match_threshold
    hits = find_matches(db, e.id, face.embedding.tolist(), threshold)
    del face

    if not hits:
        return SearchOut(count=0, threshold=threshold, matches=[], zip_url=None)

    photos = {
        p.id: p
        for p in db.scalars(
            select(Photo).where(
                Photo.id.in_([h[0] for h in hits]), Photo.status == PhotoStatus.DONE
            )
        )
    }
    matches = []
    for pid, s in hits:
        p = photos.get(pid)
        if p is None:
            continue
        matches.append(
            MatchOut(photo_id=pid, similarity=round(s, 4), filename=p.filename, **media_urls(p))
        )
    zip_url = f"/api/events/{e.slug}/zip?t={make_zip_token(e.id, [m.photo_id for m in matches])}"
    return SearchOut(count=len(matches), threshold=threshold, matches=matches, zip_url=zip_url)


@router.get("/events/{slug}/zip")
def download_zip(slug: str, t: str, db: Session = Depends(get_db)):
    """Stream all matched originals as one ZIP without buffering it in memory."""
    from zipstream import ZipStream

    from ..storage import get_storage

    payload = load_zip_token(t)
    e = _event_by_slug(db, slug)
    require_search_open(e)
    if not payload or payload.get("e") != e.id:
        raise HTTPException(403, "Link expired, search again.")
    photos = db.scalars(
        select(Photo).where(Photo.id.in_(payload["p"]), Photo.event_id == e.id)
    ).all()
    if not photos:
        raise HTTPException(404, "No photos")

    storage = get_storage()
    zs = ZipStream(compress_type=ZIP_STORED)  # JPEGs don't compress; STORED = no CPU cost
    for p in photos:
        zs.add(storage.iter_file(p.drive_original_id), f"{p.id}_{p.filename}")
    return StreamingResponse(
        iter(zs),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{e.slug}-my-photos.zip"'},
    )
