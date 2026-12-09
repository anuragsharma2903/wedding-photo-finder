"""Face detection + 512-D embeddings with InsightFace models on ONNX Runtime (CPU).

Models: InsightFace's ``buffalo_sc`` pack
  * ``det_500m.onnx``  - SCRFD-500MF face detector with 5 facial landmarks (~2.5 MB)
  * ``w600k_mbf.onnx`` - ArcFace MobileFaceNet trained on WebFace600K, 512-D output (~13 MB)
(``buffalo_l`` also works: SCRFD-10G + ResNet-50 ArcFace, more accurate, needs ~2 GB RAM.)

Why not ``import insightface``?  The package's import chain pulls in matplotlib,
scipy, scikit-image and albumentations: about 110 MB of RSS *per process*
before any model loads. On a 512 MB Render instance running the API and an
embedded Celery worker, that is the difference between fitting and OOM-killing.
The pre/post-processing below is a direct numpy port of insightface 0.7.3
(``model_zoo/scrfd.py``, ``utils/face_align.py``, ``model_zoo/arcface_onnx.py``),
and ``tests/test_face_engine.py::test_parity_with_insightface`` checks the
outputs match the reference package to float precision.

InsightFace pretrained models are released for non-commercial research use.
"""
from __future__ import annotations

import glob
import logging
import os
import threading
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .config import settings
from .imaging import to_bgr_array

log = logging.getLogger(__name__)

# Canonical 5-point landmark template for 112x112 ArcFace crops.
ARCFACE_DST = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


class NoFaceFound(Exception):
    pass


@dataclass
class DetectedFace:
    bbox_rel: list[float]  # [x1, y1, x2, y2] as fractions of image width/height
    det_score: float
    embedding: np.ndarray  # (512,) float32, L2-normalised


# ----------------------------------------------------------------- geometry --
def _distance2bbox(points: np.ndarray, d: np.ndarray) -> np.ndarray:
    return np.stack(
        [
            points[:, 0] - d[:, 0],
            points[:, 1] - d[:, 1],
            points[:, 0] + d[:, 2],
            points[:, 1] + d[:, 3],
        ],
        axis=-1,
    )


def _distance2kps(points: np.ndarray, d: np.ndarray) -> np.ndarray:
    out = []
    for i in range(0, d.shape[1], 2):
        out.append(points[:, i % 2] + d[:, i])
        out.append(points[:, i % 2 + 1] + d[:, i + 1])
    return np.stack(out, axis=-1)


def _nms(dets: np.ndarray, thresh: float) -> list[int]:
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = order[0]
        keep.append(int(i))
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0.0, xx2 - xx1 + 1) * np.maximum(0.0, yy2 - yy1 + 1)
        ovr = inter / (areas[i] + areas[order[1:]] - inter)
        order = order[np.where(ovr <= thresh)[0] + 1]
    return keep


def _umeyama_similarity(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    """Least-squares similarity transform (rotation+uniform scale+translation).

    Same algorithm as skimage.transform.SimilarityTransform.estimate (Umeyama 1991).
    Returns the 2x3 matrix for cv2.warpAffine.
    """
    src = src.astype(np.float64)
    dst = dst.astype(np.float64)
    n, dim = src.shape
    src_mean, dst_mean = src.mean(0), dst.mean(0)
    src_c, dst_c = src - src_mean, dst - dst_mean
    a = dst_c.T @ src_c / n
    d = np.ones(dim)
    if np.linalg.det(a) < 0:
        d[dim - 1] = -1
    u, s, vt = np.linalg.svd(a)
    t = np.eye(dim + 1)
    rank = np.linalg.matrix_rank(a)
    if rank == dim - 1:
        if np.linalg.det(u) * np.linalg.det(vt) > 0:
            t[:dim, :dim] = u @ vt
        else:
            s_ = d[dim - 1]
            d[dim - 1] = -1
            t[:dim, :dim] = u @ np.diag(d) @ vt
            d[dim - 1] = s_
    else:
        t[:dim, :dim] = u @ np.diag(d) @ vt
    scale = 1.0 / src_c.var(0).sum() * (s @ d)
    t[:dim, dim] = dst_mean - scale * (t[:dim, :dim] @ src_mean)
    t[:dim, :dim] *= scale
    return t[:2]


def norm_crop(bgr: np.ndarray, kps: np.ndarray, size: int = 112) -> np.ndarray:
    m = _umeyama_similarity(kps, ARCFACE_DST * (size / 112.0))
    return cv2.warpAffine(bgr, m, (size, size), borderValue=0.0)


def _find_model(pattern: str) -> str:
    root = os.path.join(settings.model_dir, settings.model_pack)
    hits = sorted(glob.glob(os.path.join(root, "**", pattern), recursive=True))
    if not hits:
        raise FileNotFoundError(
            f"No model matching {pattern!r} under {root}. "
            "Run `python scripts/download_models.py` (done automatically in the Docker build)."
        )
    return hits[0]


# ------------------------------------------------------------------- engine --
class FaceEngine:
    def __init__(self) -> None:
        import onnxruntime as ort

        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, settings.ort_threads)
        so.inter_op_num_threads = 1
        so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        # The arena allocator keeps peak buffers forever; disabling it trades a
        # little speed for a much lower steady-state RSS.
        so.enable_cpu_mem_arena = False
        providers = ["CPUExecutionProvider"]

        det_path = _find_model("det_*.onnx")
        rec_path = _find_model("w600k_*.onnx")
        self.det = ort.InferenceSession(det_path, so, providers=providers)
        self.rec = ort.InferenceSession(rec_path, so, providers=providers)

        self.det_input = self.det.get_inputs()[0].name
        self.det_outputs = [o.name for o in self.det.get_outputs()]
        n_out = len(self.det_outputs)
        if n_out not in (9, 15):
            raise RuntimeError(f"Detector must output landmarks; got {n_out} outputs")
        self.fmc = 3 if n_out == 9 else 5
        self.strides = [8, 16, 32] if self.fmc == 3 else [8, 16, 32, 64, 128]
        self.num_anchors = 2 if self.fmc == 3 else 1
        self.batched = len(self.det.get_outputs()[0].shape) == 3
        self.det_size = (settings.det_size, settings.det_size)
        self.nms_thresh = 0.4
        self._centers: dict[tuple[int, int, int], np.ndarray] = {}

        self.rec_input = self.rec.get_inputs()[0].name
        self.rec_output = self.rec.get_outputs()[0].name

        # One inference at a time per process: bounds peak memory on tiny instances.
        self._lock = threading.Lock()
        log.info("FaceEngine ready (det=%s, rec=%s)", det_path, rec_path)

    # ------------------------------------------------------------- detection
    def _anchor_centers(self, h: int, w: int, stride: int) -> np.ndarray:
        key = (h, w, stride)
        if key not in self._centers:
            c = np.stack(np.mgrid[:h, :w][::-1], axis=-1).astype(np.float32)
            c = (c * stride).reshape((-1, 2))
            if self.num_anchors > 1:
                c = np.stack([c] * self.num_anchors, axis=1).reshape((-1, 2))
            self._centers[key] = c
        return self._centers[key]

    def detect(self, bgr: np.ndarray, thresh: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
        """Returns (N,5) [x1,y1,x2,y2,score] and (N,5,2) landmarks in image pixels."""
        in_w, in_h = self.det_size
        im_ratio = bgr.shape[0] / bgr.shape[1]
        if im_ratio > in_h / in_w:
            new_h, new_w = in_h, int(in_h / im_ratio)
        else:
            new_w, new_h = in_w, int(in_w * im_ratio)
        scale = new_h / bgr.shape[0]
        canvas = np.zeros((in_h, in_w, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = cv2.resize(bgr, (new_w, new_h))

        blob = cv2.dnn.blobFromImage(
            canvas, 1.0 / 128.0, (in_w, in_h), (127.5, 127.5, 127.5), swapRB=True
        )
        outs = self.det.run(self.det_outputs, {self.det_input: blob})

        scores_l, boxes_l, kps_l = [], [], []
        for i, stride in enumerate(self.strides):
            pick = (lambda a: a[0]) if self.batched else (lambda a: a)
            scores = pick(outs[i])
            box_pred = pick(outs[i + self.fmc]) * stride
            kps_pred = pick(outs[i + self.fmc * 2]) * stride
            centers = self._anchor_centers(in_h // stride, in_w // stride, stride)
            pos = np.where(scores >= thresh)[0]
            if pos.size == 0:
                continue
            scores_l.append(scores[pos])
            boxes_l.append(_distance2bbox(centers, box_pred)[pos])
            kps_l.append(_distance2kps(centers, kps_pred).reshape((-1, 5, 2))[pos])

        if not scores_l:
            return np.zeros((0, 5), np.float32), np.zeros((0, 5, 2), np.float32)
        scores = np.vstack(scores_l)
        order = scores.ravel().argsort()[::-1]
        boxes = np.vstack(boxes_l) / scale
        kpss = np.vstack(kps_l) / scale
        pre = np.hstack((boxes, scores)).astype(np.float32, copy=False)[order]
        keep = _nms(pre, self.nms_thresh)
        return pre[keep], kpss[order][keep]

    # ------------------------------------------------------------- embedding
    def _embed(self, bgr: np.ndarray, kps: np.ndarray) -> np.ndarray:
        crop = norm_crop(bgr, kps)
        blob = cv2.dnn.blobFromImages(
            [crop], 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True
        )
        feat = self.rec.run([self.rec_output], {self.rec_input: blob})[0][0].astype(np.float32)
        norm = float(np.linalg.norm(feat))
        return feat / norm if norm > 0 else feat

    # ------------------------------------------------------------ public API
    def analyze_photo(
        self,
        image: Image.Image,
        min_face_px: int | None = None,
        min_score: float | None = None,
    ) -> list[DetectedFace]:
        """All usable faces in a wedding photo (tiny / low-confidence ones dropped)."""
        min_face_px = settings.min_face_px if min_face_px is None else min_face_px
        min_score = settings.min_det_score if min_score is None else min_score
        bgr = to_bgr_array(image)
        h, w = bgr.shape[:2]
        out: list[DetectedFace] = []
        with self._lock:
            boxes, kpss = self.detect(bgr)
            for box, kps in zip(boxes, kpss, strict=True):
                x1, y1, x2, y2, score = (float(v) for v in box[:5])
                if score < min_score:
                    continue
                if (x2 - x1) < min_face_px or (y2 - y1) < min_face_px:
                    continue
                out.append(
                    DetectedFace(
                        bbox_rel=[
                            round(max(0.0, x1 / w), 5),
                            round(max(0.0, y1 / h), 5),
                            round(min(1.0, x2 / w), 5),
                            round(min(1.0, y2 / h), 5),
                        ],
                        det_score=round(score, 4),
                        embedding=self._embed(bgr, kps),
                    )
                )
        return out

    def embed_selfie(self, image: Image.Image) -> DetectedFace:
        """Embedding of the single most prominent face (largest area x confidence)."""
        bgr = to_bgr_array(image)
        h, w = bgr.shape[:2]
        with self._lock:
            boxes, kpss = self.detect(bgr)
            best_i, best_val = -1, 0.0
            for i, box in enumerate(boxes):
                x1, y1, x2, y2, score = (float(v) for v in box[:5])
                if score < 0.5 or min(x2 - x1, y2 - y1) < 48:
                    continue
                val = (x2 - x1) * (y2 - y1) * score
                if val > best_val:
                    best_i, best_val = i, val
            if best_i < 0:
                raise NoFaceFound(
                    "No clear face found. Use a well-lit, front-facing photo with only you in it."
                )
            x1, y1, x2, y2, score = (float(v) for v in boxes[best_i][:5])
            emb = self._embed(bgr, kpss[best_i])
        return DetectedFace(
            bbox_rel=[x1 / w, y1 / h, x2 / w, y2 / h], det_score=score, embedding=emb
        )


_engine: FaceEngine | None = None
_engine_lock = threading.Lock()


def get_engine() -> FaceEngine:
    """Lazy process-wide singleton (each Celery/uvicorn process loads it once)."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = FaceEngine()
    return _engine
