"""Add n8n_resume_url column to documents for live Wait-node callback resumption.

Revision ID: 0002_add_n8n_resume_url
Revises: 0001_initial_schema
Create Date: 2026-12-28 12:15:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_add_n8n_resume_url"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("documents")}
    if "n8n_resume_url" not in cols:
        op.add_column(
            "documents",
            sa.Column("n8n_resume_url", sa.String(length=512), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    cols = {c["name"] for c in sa.inspect(bind).get_columns("documents")}
    if "n8n_resume_url" in cols:
        op.drop_column("documents", "n8n_resume_url")
