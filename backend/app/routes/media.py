"""Signed image proxy: Drive files are private; browsers get them through here."""
from __future__ import annotations

import threading
from collections import OrderedDict

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Photo
from ..security import check_media_token
from ..storage import get_storage

router = APIRouter(prefix="/api/media", tags=["media"])


class _LRU:
    """Small byte-bounded cache for thumbnails/previews (keeps Drive calls down)."""

    def __init__(self, max_bytes: int) -> None:
        self.max = max_bytes
        self.size = 0
        self.data: OrderedDict[str, bytes] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, k: str) -> bytes | None:
        with self.lock:
            v = self.data.get(k)
            if v is not None:
                self.data.move_to_end(k)
            return v

    def put(self, k: str, v: bytes) -> None:
        with self.lock:
            if k in self.data or len(v) > self.max // 4:
                return
            self.data[k] = v
            self.size += len(v)
            while self.size > self.max:
                _, old = self.data.popitem(last=False)
                self.size -= len(old)


_cache = _LRU(max_bytes=48 * 1024 * 1024)


@router.get("/{photo_id}/{variant}")
def media(photo_id: int, variant: str, t: str, db: Session = Depends(get_db)):
    if variant not in {"thumb", "preview", "original"}:
        raise HTTPException(404)
    if not check_media_token(t, photo_id):
        raise HTTPException(403, "Link expired")
    p = db.get(Photo, photo_id)
    if not p:
        raise HTTPException(404)
    storage = get_storage()
    cache_headers = {"Cache-Control": "private, max-age=86400, immutable"}

    if variant == "original":
        safe = p.filename.replace('"', "")
        return StreamingResponse(
            storage.iter_file(p.drive_original_id),
            media_type=p.content_type,
            headers={**cache_headers, "Content-Disposition": f'attachment; filename="{safe}"'},
        )

    file_id = p.drive_thumb_id if variant == "thumb" else p.drive_preview_id
    if not file_id:
        raise HTTPException(404, "Not processed yet")
    data = _cache.get(file_id)
    if data is None:
        data = storage.download_bytes(file_id)
        _cache.put(file_id, data)
    return Response(data, media_type="image/jpeg", headers=cache_headers)
