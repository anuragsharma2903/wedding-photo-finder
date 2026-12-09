"""Job queue: two interchangeable backends selected by QUEUE_MODE.

* ``inprocess`` (default, Render free plan): a daemon thread inside the API
  process claims pending photos straight from Postgres with
  ``FOR UPDATE SKIP LOCKED``. One process = one copy of the face model, which
  is what lets everything fit in a 512 MB instance. Redis is not needed.

* ``celery`` (paid plans / scale-out): uploads enqueue a Celery task on Redis
  (Render Key Value); a dedicated Background Worker service runs
  ``celery -A app.worker worker``. Add more workers to go faster.

In both modes Postgres is the source of truth (each photo row has a status),
so a lost Redis message or a restart never loses an upload: ``requeue_stuck``
puts unfinished photos back in line.
"""
from __future__ import annotations

import datetime as dt
import logging
import threading

from celery import Celery
from celery.signals import worker_ready
from sqlalchemy import or_, select, text, update

from .config import settings
from .database import SessionLocal
from .models import Photo, PhotoStatus
from .pipeline import record_failure, run_pipeline

log = logging.getLogger(__name__)

# ------------------------------------------------------------------ Celery ---
celery_app = Celery("wedding", broker=settings.redis_url)
celery_app.conf.update(
    task_ignore_result=True,  # no result backend: keeps the 25 MB free Redis nearly empty
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=200,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600},
    task_serializer="json",
    accept_content=["json"],
)
app = celery_app  # lets `celery -A app.worker` find the app

_CLAIM_ANY = text(
    """
    UPDATE photos SET status = 'processing', attempts = attempts + 1, updated_at = now()
    WHERE id = (
        SELECT id FROM photos WHERE status = 'pending'
        ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1
    )
    RETURNING id
    """
)
_CLAIM_ONE = text(
    """
    UPDATE photos SET status = 'processing', attempts = attempts + 1, updated_at = now()
    WHERE id = (
        SELECT id FROM photos WHERE status = 'pending' AND id = :pid
        FOR UPDATE SKIP LOCKED
    )
    RETURNING id
    """
)


def _claim(db, photo_id: int | None = None) -> Photo | None:
    """Atomically move one pending photo to PROCESSING (safe with many workers)."""
    if photo_id is None:
        row = db.execute(_CLAIM_ANY).first()
    else:
        row = db.execute(_CLAIM_ONE, {"pid": photo_id}).first()
    db.commit()
    return db.get(Photo, row[0]) if row else None


def process_one(photo_id: int | None = None) -> bool:
    """Claim and process one photo. Returns False when nothing was claimable."""
    with SessionLocal() as db:
        photo = _claim(db, photo_id)
        if photo is None:
            return False
        pid = photo.id
        try:
            run_pipeline(db, photo)
        except Exception as exc:
            log.exception("processing photo %s failed", pid)
            record_failure(db, pid, exc)
        return True


@celery_app.task(name="process_photo")
def process_photo(photo_id: int) -> None:
    process_one(photo_id)
    # A failed attempt goes back to 'pending'; give it another turn later.
    with SessionLocal() as db:
        if db.scalar(select(Photo.status).where(Photo.id == photo_id)) == PhotoStatus.PENDING:
            process_photo.apply_async(args=[photo_id], countdown=30)


@worker_ready.connect
def _on_celery_worker_ready(**_):
    try:
        n = requeue_stuck()
        if n:
            log.info("re-queued %d unfinished photos at worker start", n)
    except Exception:
        log.exception("requeue at startup failed")


# --------------------------------------------------------------- in-process --
_wake = threading.Event()
_thread: threading.Thread | None = None


def _loop() -> None:
    import time

    from .drive_sync import sync_all_events

    log.info("in-process photo worker started")
    try:
        requeue_stuck()
    except Exception:
        log.exception("startup requeue failed")
    last_sync = 0.0
    while True:
        every = settings.drive_sync_minutes * 60
        if every > 0 and time.monotonic() - last_sync > every:
            last_sync = time.monotonic()
            try:
                sync_all_events()  # pick up photos uploaded directly in Google Drive
            except Exception:
                log.exception("periodic drive sync failed")
        try:
            while process_one():
                pass  # drain the queue
        except Exception:
            log.exception("in-process worker loop error")
        _wake.wait(timeout=10)  # woken instantly by new uploads, else poll
        _wake.clear()


def start_inprocess_worker() -> None:
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, name="photo-worker", daemon=True)
        _thread.start()


# ------------------------------------------------------------- public API ----
def enqueue_photo(photo_id: int) -> None:
    if settings.queue_mode == "celery":
        process_photo.delay(photo_id)
    else:
        _wake.set()


def requeue_stuck(event_id: int | None = None, include_failed: bool = False) -> int:
    """Reset photos whose job may have been lost and put them back in the queue."""
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=settings.stuck_after_minutes)
    conds = [
        Photo.status == PhotoStatus.PENDING,
        (Photo.status == PhotoStatus.PROCESSING) & (Photo.updated_at < cutoff),
    ]
    if include_failed:
        conds.append(Photo.status == PhotoStatus.FAILED)
    with SessionLocal() as db:
        q = select(Photo.id).where(or_(*conds))
        if event_id is not None:
            q = q.where(Photo.event_id == event_id)
        ids = list(db.scalars(q))
        if ids:
            values = {Photo.status: PhotoStatus.PENDING}
            if include_failed:
                values.update({Photo.error: None, Photo.attempts: 0})
            db.execute(update(Photo).where(Photo.id.in_(ids)).values(values))
            db.commit()
    if settings.queue_mode == "celery":
        for pid in ids:
            process_photo.delay(pid)
    elif ids:
        _wake.set()
    return len(ids)
