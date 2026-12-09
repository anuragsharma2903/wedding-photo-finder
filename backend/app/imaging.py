"""Memory-conscious image decoding and derivative generation.

A 24 MP wedding JPEG decoded naively is ~70 MB of RGB. On a 512 MB Render
instance that matters, so we use Pillow's JPEG ``draft`` mode, which decodes
directly at 1/2, 1/4 or 1/8 scale (DCT scaling) before any resampling.
"""
from __future__ import annotations

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 120_000_000  # allow big camera files, still block decompression bombs

ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp"}


class ImageDecodeError(ValueError):
    pass


def open_oriented(data: bytes, max_side: int) -> Image.Image:
    """Decode bytes -> EXIF-oriented RGB image whose long edge is <= max_side."""
    try:
        im = Image.open(io.BytesIO(data))
        if im.format == "JPEG":
            # Ask the decoder for the smallest DCT scale that is still >= max_side.
            im.draft("RGB", (max_side, max_side))
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        if max(im.size) > max_side:
            im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        return im
    except Exception as exc:  # Pillow raises many exception types
        raise ImageDecodeError(f"Could not decode image: {exc}") from exc


def to_jpeg(im: Image.Image, quality: int) -> bytes:
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buf.getvalue()


def to_bgr_array(im: Image.Image) -> np.ndarray:
    """InsightFace / OpenCV models expect BGR uint8 arrays."""
    return np.ascontiguousarray(np.asarray(im, dtype=np.uint8)[:, :, ::-1])


@dataclass
class Derivatives:
    preview_jpeg: bytes  # ~1080p-class copy for the gallery lightbox
    thumb_jpeg: bytes  # small grid thumbnail
    working: Image.Image  # <= working_max_side, fed to the face detector
    orig_width: int
    orig_height: int


def original_size(data: bytes) -> tuple[int, int]:
    """Width/height after EXIF orientation, read from the header only."""
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        try:
            orientation = im.getexif().get(0x0112, 1)
        except Exception:
            orientation = 1
    return (h, w) if orientation in (5, 6, 7, 8) else (w, h)


def make_derivatives(
    data: bytes, preview_max: int, working_max: int, thumb_max: int
) -> Derivatives:
    try:
        ow, oh = original_size(data)
    except Exception as exc:
        raise ImageDecodeError(f"Could not decode image: {exc}") from exc
    preview = open_oriented(data, preview_max)
    working = preview.copy()
    if max(working.size) > working_max:
        working.thumbnail((working_max, working_max), Image.Resampling.LANCZOS)
    thumb = working.copy()
    thumb.thumbnail((thumb_max, thumb_max), Image.Resampling.LANCZOS)
    result = Derivatives(
        preview_jpeg=to_jpeg(preview, 82),
        thumb_jpeg=to_jpeg(thumb, 75),
        working=working,
        orig_width=ow,
        orig_height=oh,
    )
    preview.close()
    thumb.close()
    return result
