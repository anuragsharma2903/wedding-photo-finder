"""Run before migrations at container start: wait for Postgres, enable pgvector."""
from __future__ import annotations

import sys
import time

from sqlalchemy.exc import OperationalError

from .database import ensure_pgvector


def main(retries: int = 30, delay: float = 2.0) -> None:
    for attempt in range(1, retries + 1):
        try:
            ensure_pgvector()
            print("[db_init] pgvector extension ready", flush=True)
            return
        except OperationalError as exc:
            print(f"[db_init] database not ready ({attempt}/{retries}): {exc}", flush=True)
            time.sleep(delay)
    sys.exit("[db_init] could not connect to the database")


if __name__ == "__main__":
    main()
