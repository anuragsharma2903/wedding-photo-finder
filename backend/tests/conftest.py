import os
import sys

# Configure before `app` is imported anywhere.
os.environ.setdefault("PRELOAD_MODEL", "false")
os.environ.setdefault("RUN_WORKER", "false")
os.environ.setdefault("ADMIN_SECRET_KEY", "test-admin")
os.environ.setdefault("SIGNING_SECRET", "test-signing")
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
