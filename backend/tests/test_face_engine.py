"""Runs the real models when they are available (CI downloads them first)."""
import glob
import os
import urllib.request

import numpy as np
import pytest

from app.config import settings

SAMPLE = (
    "https://raw.githubusercontent.com/deepinsight/insightface/master/"
    "python-package/insightface/data/images/t1.jpg"
)

models_present = bool(
    glob.glob(os.path.join(settings.model_dir, settings.model_pack, "**", "*.onnx"), recursive=True)
)
pytestmark = pytest.mark.skipif(not models_present, reason="model pack not downloaded")


@pytest.fixture(scope="module")
def sample_bytes():
    try:
        with urllib.request.urlopen(SAMPLE, timeout=30) as r:
            return r.read()
    except Exception as exc:  # offline
        pytest.skip(f"sample image unavailable: {exc}")


def test_detect_and_self_match(sample_bytes):
    from app.face_service import get_engine
    from app.imaging import open_oriented

    img = open_oriented(sample_bytes, settings.working_max_side)
    engine = get_engine()
    faces = engine.analyze_photo(img)
    assert len(faces) >= 4
    for f in faces:
        assert f.embedding.shape == (512,)
        assert abs(float(np.linalg.norm(f.embedding)) - 1.0) < 1e-3

    # Crop the first face as a pseudo-selfie: it must match itself above the
    # threshold and every other person below it.
    w, h = img.size
    x1, y1, x2, y2 = faces[0].bbox_rel
    pad_x, pad_y = (x2 - x1) * 0.4, (y2 - y1) * 0.5
    crop = img.crop(
        (
            int(max(0, x1 - pad_x) * w),
            int(max(0, y1 - pad_y) * h),
            int(min(1, x2 + pad_x) * w),
            int(min(1, y2 + pad_y) * h),
        )
    ).resize((360, 450))
    selfie = engine.embed_selfie(crop)
    sims = [float(selfie.embedding @ f.embedding) for f in faces]
    assert sims[0] >= settings.match_threshold
    assert all(s < settings.match_threshold for s in sims[1:])


def test_parity_with_insightface(sample_bytes):
    """Our numpy port must reproduce the reference insightface package exactly.

    Only runs where `insightface` is installed (dev machines / CI), it is not a
    runtime dependency.
    """
    insightface = pytest.importorskip("insightface")  # noqa: F841
    from insightface.model_zoo.arcface_onnx import ArcFaceONNX
    from insightface.model_zoo.scrfd import SCRFD
    from insightface.utils import face_align

    from app.face_service import _find_model, get_engine
    from app.imaging import open_oriented, to_bgr_array

    bgr = to_bgr_array(open_oriented(sample_bytes, settings.working_max_side))
    ref_det = SCRFD(_find_model("det_*.onnx"))
    ref_det.prepare(-1, input_size=(settings.det_size, settings.det_size), det_thresh=0.5)
    ref_boxes, ref_kps = ref_det.detect(bgr)
    ref_rec = ArcFaceONNX(_find_model("w600k_*.onnx"))

    engine = get_engine()
    boxes, kps = engine.detect(bgr)
    assert boxes.shape == ref_boxes.shape
    np.testing.assert_allclose(boxes, ref_boxes, atol=1e-3)
    np.testing.assert_allclose(kps, ref_kps, atol=1e-3)
    for k in kps:
        ref = ref_rec.get_feat(face_align.norm_crop(bgr, landmark=k))[0]
        ref = ref / np.linalg.norm(ref)
        assert float(ref @ engine._embed(bgr, k)) > 0.9999
