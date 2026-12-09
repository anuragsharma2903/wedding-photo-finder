# syntax=docker/dockerfile:1.7
# Backend image for Render (Docker runtime). Used by the API web service and,
# with a different start command, the optional Celery background worker.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MODEL_DIR=/models \
    MODEL_PACK=buffalo_sc \
    # keep native thread pools small on shared-CPU instances
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    # fewer glibc malloc arenas = noticeably lower RSS for threaded Python
    MALLOC_ARENA_MAX=2

# libgl1 / libglib2.0-0: OpenCV runtime libs; libgomp1: ONNX Runtime.
# Every Python dependency ships a binary wheel, so no compiler is needed.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the InsightFace model weights into the image: cold starts never download.
COPY scripts/download_models.py scripts/download_models.py
RUN python scripts/download_models.py --pack "${MODEL_PACK}" --dir "${MODEL_DIR}"

COPY . .
RUN chmod +x start.sh start-worker.sh \
 && useradd --create-home --uid 10001 appuser \
 && chown -R appuser /app
USER appuser

# Build-time smoke test: the face engine must load from the baked weights.
RUN python -c "from app.face_service import FaceEngine; FaceEngine(); print('face engine OK')"

EXPOSE 8000
CMD ["./start.sh"]
