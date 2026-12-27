"""Initial VeriLedger schema (13 tables + append-only triggers).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-27 15:20:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from app.db.models import Base

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)

    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION veriledger_forbid_mutation()
            RETURNS trigger AS $$
            BEGIN
                RAISE EXCEPTION 'Table % is append-only; % is not permitted',
                    TG_TABLE_NAME, TG_OP;
            END;
            $$ LANGUAGE plpgsql;
            """
        )
        for tbl in ("audit_events", "journal_entries", "journal_lines"):
            op.execute(
                f"""
                CREATE TRIGGER trg_{tbl}_immutable
                BEFORE UPDATE OR DELETE ON {tbl}
                FOR EACH ROW EXECUTE FUNCTION veriledger_forbid_mutation();
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for tbl in ("audit_events", "journal_entries", "journal_lines"):
            op.execute(f"DROP TRIGGER IF EXISTS trg_{tbl}_immutable ON {tbl};")
        op.execute("DROP FUNCTION IF EXISTS veriledger_forbid_mutation();")

    Base.metadata.drop_all(bind=bind)
