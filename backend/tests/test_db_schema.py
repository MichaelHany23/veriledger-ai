"""Tests for the 13-table database schema, idempotent seeding, and uniqueness constraints."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (
    Base,
    Document,
    JournalEntry,
    JournalLine,
    Vendor,
)
from app.db.seed import seed_database


@pytest.fixture()
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_all_13_tables_created(db_session: Session) -> None:
    inspector = inspect(db_session.bind)
    tables = set(inspector.get_table_names())
    expected = {
        "users",
        "vendors",
        "purchase_orders",
        "po_lines",
        "goods_receipts",
        "grn_lines",
        "documents",
        "extractions",
        "discrepancies",
        "decisions",
        "journal_entries",
        "journal_lines",
        "audit_events",
    }
    assert expected.issubset(tables)


def test_seed_is_idempotent_and_grn_journals_balance(db_session: Session) -> None:
    first = seed_database(db_session)
    assert first["users"] == 2
    assert first["vendors"] == 9
    assert first["pos"] == 16
    assert first["grns"] == 14
    assert first["journal_entries"] == 14

    second = seed_database(db_session)
    assert all(v == 0 for v in second.values())

    entries = db_session.scalars(select(JournalEntry)).all()
    assert len(entries) == 14
    for entry in entries:
        total_debit = sum((line.debit for line in entry.lines), Decimal("0.00"))
        total_credit = sum((line.credit for line in entry.lines), Decimal("0.00"))
        assert total_debit > 0
        assert total_debit == total_credit


def test_duplicate_sha256_rejected_by_db(db_session: Session) -> None:
    doc1 = Document(
        correlation_id="c1",
        filename="inv1.pdf",
        file_path="/tmp/inv1.pdf",
        sha256="a" * 64,
        file_size_bytes=1024,
        page_count=1,
    )
    doc2 = Document(
        correlation_id="c2",
        filename="inv2.pdf",
        file_path="/tmp/inv2.pdf",
        sha256="a" * 64,
        file_size_bytes=1024,
        page_count=1,
    )
    db_session.add(doc1)
    db_session.commit()

    db_session.add(doc2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_active_vendor_invoice_number_uniqueness_and_release(db_session: Session) -> None:
    seed_database(db_session)
    vendor = db_session.scalar(select(Vendor).where(Vendor.code == "V-EG-001"))
    assert vendor is not None

    doc1 = Document(
        correlation_id="c1",
        filename="inv1.pdf",
        file_path="/tmp/inv1.pdf",
        sha256="1" * 64,
        file_size_bytes=1000,
        page_count=1,
        state="POSTED",
        vendor_id=vendor.id,
        normalized_invoice_number="INV20260001",
    )
    db_session.add(doc1)
    db_session.commit()

    # Second active invoice with same vendor + normalized number must fail
    doc2 = Document(
        correlation_id="c2",
        filename="inv2.pdf",
        file_path="/tmp/inv2.pdf",
        sha256="2" * 64,
        file_size_bytes=1000,
        page_count=1,
        state="EXTRACTED",
        vendor_id=vendor.id,
        normalized_invoice_number="INV20260001",
    )
    db_session.add(doc2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Once admin releases the rejected invoice's number, resubmission succeeds
    doc1.state = "REJECTED"
    doc1.number_released = True
    db_session.commit()

    doc3 = Document(
        correlation_id="c3",
        filename="inv3.pdf",
        file_path="/tmp/inv3.pdf",
        sha256="3" * 64,
        file_size_bytes=1000,
        page_count=1,
        state="EXTRACTED",
        vendor_id=vendor.id,
        normalized_invoice_number="INV20260001",
    )
    db_session.add(doc3)
    db_session.commit()
    assert doc3.id is not None


def test_one_invoice_creates_only_one_posting(db_session: Session) -> None:
    doc = Document(
        correlation_id="c1",
        filename="inv.pdf",
        file_path="/tmp/inv.pdf",
        sha256="9" * 64,
        file_size_bytes=1000,
        page_count=1,
        state="APPROVED",
    )
    db_session.add(doc)
    db_session.commit()

    je1 = JournalEntry(
        entry_number="JE-INV-1",
        entry_type="INVOICE_POSTING",
        document_id=doc.id,
        currency="EGP",
        posting_date=date(2026, 12, 27),
        description="First posting",
        lines=[
            JournalLine(account_code="2150", account_name="GR/IR", debit=Decimal("100.00")),
            JournalLine(account_code="2000", account_name="AP", credit=Decimal("100.00")),
        ],
    )
    db_session.add(je1)
    db_session.commit()

    je2 = JournalEntry(
        entry_number="JE-INV-2",
        entry_type="INVOICE_POSTING",
        document_id=doc.id,
        currency="EGP",
        posting_date=date(2026, 12, 27),
        description="Duplicate posting attempt",
        lines=[
            JournalLine(account_code="2150", account_name="GR/IR", debit=Decimal("100.00")),
            JournalLine(account_code="2000", account_name="AP", credit=Decimal("100.00")),
        ],
    )
    db_session.add(je2)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
