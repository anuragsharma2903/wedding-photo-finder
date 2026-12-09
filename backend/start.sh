#!/usr/bin/env bash
# Container entrypoint for the API web service.
set -euo pipefail

echo "[start] enabling pgvector + running migrations"
python -m app.db_init
alembic upgrade head

# QUEUE_MODE=inprocess (default): photo processing runs on a background thread
# inside this API process, so the whole app fits one free 512 MB instance.
# QUEUE_MODE=celery: this process only enqueues; run start-worker.sh elsewhere.
echo "[start] queue mode: ${QUEUE_MODE:-inprocess}"

# One uvicorn worker: each worker would load its own copy of the face model.
echo "[start] starting API on 0.0.0.0:${PORT:-8000}"
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-1}" \
  --proxy-headers \
  --forwarded-allow-ips='*' \
  --timeout-keep-alive 75
