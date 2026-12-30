"""Add extraction_corrections table for reviewer edits and labelled export.

Revision ID: 0003_add_extraction_corrections
Revises: 0002_add_n8n_resume_url
Create Date: 2026-12-31 01:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_add_extraction_corrections"
down_revision: str | None = "0002_add_n8n_resume_url"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "extraction_corrections" not in tables:
        op.create_table(
            "extraction_corrections",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "document_id",
                sa.Integer(),
                sa.ForeignKey("documents.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column(
                "corrected_by_user_id",
                sa.Integer(),
                sa.ForeignKey("users.id"),
                nullable=False,
            ),
            sa.Column("original_json", sa.JSON(), nullable=True),
            sa.Column("corrected_json", sa.JSON(), nullable=False),
            sa.Column("changes_json", sa.JSON(), nullable=False),
            sa.Column("sensitive_fields_changed", sa.JSON(), nullable=False),
            sa.Column(
                "had_original_bank_mismatch",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.Column("original_bank_mismatch_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index(
            "ix_extraction_corrections_document_id",
            "extraction_corrections",
            ["document_id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "extraction_corrections" in tables:
        op.drop_index(
            "ix_extraction_corrections_document_id",
            table_name="extraction_corrections",
        )
        op.drop_table("extraction_corrections")
