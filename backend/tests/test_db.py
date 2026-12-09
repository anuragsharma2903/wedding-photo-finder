"""Integration test against a real Postgres + pgvector (CI service container).

Set TEST_DATABASE_URL to run locally, e.g. with docker-compose's db service.
"""
import os

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set"
)


@pytest.fixture(scope="module")
def db():
    from alembic.config import Config

    from alembic import command
    from app.database import SessionLocal, ensure_pgvector

    ensure_pgvector()
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(here, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(here, "alembic"))
    command.upgrade(cfg, "head")
    s = SessionLocal()
    yield s
    s.close()


def _unit(v):
    v = np.asarray(v, dtype=np.float32)
    return (v / np.linalg.norm(v)).tolist()


def test_similarity_search_filters_by_event(db):
    from app.models import Event, Face, Photo
    from app.routes.public import find_matches

    rng = np.random.default_rng(0)
    me = rng.normal(size=512)
    other = rng.normal(size=512)

    import uuid

    tag = uuid.uuid4().hex[:6]
    e1 = Event(name="A", slug=f"test-a-{tag}")
    e2 = Event(name="B", slug=f"test-b-{tag}")
    db.add_all([e1, e2])
    db.flush()
    p1 = Photo(event_id=e1.id, filename="1.jpg", drive_original_id="x1", status="done")
    p2 = Photo(event_id=e1.id, filename="2.jpg", drive_original_id="x2", status="done")
    p3 = Photo(event_id=e2.id, filename="3.jpg", drive_original_id="x3", status="done")
    db.add_all([p1, p2, p3])
    db.flush()
    near_me = _unit(me + rng.normal(scale=0.3, size=512))
    db.add_all(
        [
            Face(photo_id=p1.id, event_id=e1.id, bbox=[0, 0, 1, 1], det_score=0.9, embedding=near_me),
            # same photo, second face (other person) -> must not duplicate p1
            Face(photo_id=p1.id, event_id=e1.id, bbox=[0, 0, 1, 1], det_score=0.9, embedding=_unit(other)),
            Face(photo_id=p2.id, event_id=e1.id, bbox=[0, 0, 1, 1], det_score=0.9, embedding=_unit(other)),
            # me, but in a different event -> must not leak
            Face(photo_id=p3.id, event_id=e2.id, bbox=[0, 0, 1, 1], det_score=0.9, embedding=_unit(me)),
        ]
    )
    db.commit()

    hits = find_matches(db, e1.id, _unit(me), threshold=0.42)
    assert [h[0] for h in hits] == [p1.id]
    assert hits[0][1] > 0.8

    db.delete(e1)
    db.delete(e2)
    db.commit()
