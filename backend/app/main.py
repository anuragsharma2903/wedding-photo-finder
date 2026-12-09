"""FastAPI entrypoint."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text

from .config import settings
from .database import engine
from .routes import admin, media, public

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")


def _warm_model() -> None:
    try:
        from .face_service import get_engine

        get_engine()
    except Exception:
        log.exception("Model warm-up failed (will retry on first search)")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.preload_model:
        # Background thread: /health answers immediately while the model loads.
        threading.Thread(target=_warm_model, daemon=True).start()
    if settings.queue_mode == "inprocess" and settings.run_worker:
        from .worker import start_inprocess_worker

        start_inprocess_worker()
    yield


app = FastAPI(title="Wedding Photo Finder API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)
app.add_middleware(GZipMiddleware, minimum_size=1024)

app.include_router(admin.router)
app.include_router(public.router)
app.include_router(media.router)


@app.get("/health", tags=["ops"])
def health(deep: bool = False) -> dict:
    """Render health check. Use /health?deep=1 to also verify the database."""
    out = {"status": "ok"}
    if deep:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        out["database"] = "ok"
    return out


@app.get("/", include_in_schema=False)
def root() -> dict:
    return {"service": "wedding-photo-finder", "docs": "/docs", "health": "/health"}
