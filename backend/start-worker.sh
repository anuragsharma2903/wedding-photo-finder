#!/usr/bin/env bash
# Entrypoint for the optional (paid) Render Background Worker. Requires QUEUE_MODE=celery
# on BOTH the API and the worker, plus REDIS_URL.
set -euo pipefail
python -m app.db_init
exec celery -A app.worker worker --pool=solo --concurrency=1 --loglevel=INFO \
  --without-gossip --without-mingle --without-heartbeat
