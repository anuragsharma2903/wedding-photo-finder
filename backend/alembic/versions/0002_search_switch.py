"""guest search on/off switch + automatic close date

Revision ID: 0002_search_switch
Revises: 0001_initial
Create Date: 2026-12-08
"""
import sqlalchemy as sa

from alembic import op

revision = "0002_search_switch"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column("search_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("events", sa.Column("search_closes_on", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("events", "search_closes_on")
    op.drop_column("events", "search_enabled")
