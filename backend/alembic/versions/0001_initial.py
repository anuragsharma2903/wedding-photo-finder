"""initial schema: events, photos, faces (pgvector)

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-08
"""
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("pin_hash", sa.String(200), nullable=True),
        sa.Column("match_threshold", sa.Float(), nullable=True),
        sa.Column("drive_folder_id", sa.String(128), nullable=True),
        sa.Column("drive_originals_id", sa.String(128), nullable=True),
        sa.Column("drive_previews_id", sa.String(128), nullable=True),
        sa.Column("drive_thumbs_id", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_events_slug", "events", ["slug"], unique=True)

    op.create_table(
        "photos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("filename", sa.String(300), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False, server_default="image/jpeg"),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("drive_original_id", sa.String(128), nullable=False),
        sa.Column("drive_preview_id", sa.String(128), nullable=True),
        sa.Column("drive_thumb_id", sa.String(128), nullable=True),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("face_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_photos_event_id", "photos", ["event_id"])
    op.create_index("ix_photos_status", "photos", ["status"])

    op.create_table(
        "faces",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "photo_id", sa.Integer(), sa.ForeignKey("photos.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "event_id", sa.Integer(), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("bbox", sa.JSON(), nullable=False),
        sa.Column("det_score", sa.Float(), nullable=False),
        sa.Column("embedding", Vector(512), nullable=False),
    )
    op.create_index("ix_faces_event_id", "faces", ["event_id"])
    op.create_index("ix_faces_photo_id", "faces", ["photo_id"])
    # No HNSW/IVFFlat index on purpose: searches are always filtered to one
    # event, where an exact scan is fast and never misses matches. For events
    # beyond ~200k faces, add:
    #   CREATE INDEX ON faces USING hnsw (embedding vector_cosine_ops);
    #   and SET hnsw.iterative_scan = relaxed_order;  (pgvector >= 0.8)


def downgrade() -> None:
    op.drop_table("faces")
    op.drop_table("photos")
    op.drop_table("events")
