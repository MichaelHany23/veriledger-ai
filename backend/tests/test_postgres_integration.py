"""PostgreSQL 16 integration tests: immutability triggers, Alembic schema, and concurrency races.

Runs automatically in CI (against the postgres:16.6-alpine service container) or locally
whenever TEST_POSTGRES_URL is set.
"""

from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import Actor
from app.db.models import AuditEvent, Document, JournalEntry, POLine, PurchaseOrder
from app.db.seed import seed_database
from app.schemas.invoice import AgreementReport, ExtractedInvoice, ExtractedLine
from app.services.ingest import ingest_pdf_document
from app.services.posting import post_approved_invoice
from app.services.rules_engine import evaluate_invoice, q2

PG_URL = os.environ.get("TEST_POSTGRES_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="Set TEST_POSTGRES_URL to run PostgreSQL trigger & concurrency integration tests.",
)


@pytest.fixture()
def pg_engine():
    assert PG_URL is not None
    engine = create_engine(PG_URL, future=True, pool_size=8)
    with Session(engine) as db:
        seed_database(db)
    yield engine
    engine.dispose()


def test_postgres_append_only_triggers_block_update_and_delete(pg_engine) -> None:
    """Verify PostgreSQL BEFORE UPDATE OR DELETE triggers protect audit_events and ledger."""
    with Session(pg_engine) as db:
        audit = db.scalar(select(AuditEvent).limit(1))
        assert audit is not None
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(
                text("UPDATE audit_events SET action = 'TAMPERED' WHERE id = :id"),
                {"id": audit.id},
            )
        db.rollback()

        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": audit.id})
        db.rollback()

        je = db.scalar(select(JournalEntry).limit(1))
        assert je is not None
        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(
                text("UPDATE journal_entries SET description = 'EDITED' WHERE id = :id"),
                {"id": je.id},
            )
        db.rollback()

        with pytest.raises(DBAPIError, match="append-only"):
            db.execute(
                text("DELETE FROM journal_lines WHERE entry_id = :id"),
                {"id": je.id},
            )
        db.rollback()


def test_postgres_concurrent_duplicate_file_only_one_succeeds(pg_engine, tmp_path: Path) -> None:
    """Two threads uploading the exact same PDF concurrently must not both succeed."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    run_tag = uuid.uuid4().hex[:8]
    pdf_path = tmp_path / "race_invoice.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    c.setFont("Helvetica", 12)
    lines = [
        "TAX INVOICE",
        "Supplier: Nile Industrial Supplies SAE",
        "Tax ID: 310-445-892",
        f"Invoice Number: PG-DUP-{run_tag}",
        "Invoice Date: 2026-12-20",
        "PO Number: PO-EG-2026-0101",
        "Bank IBAN: EG380019000500000000263180002",
        "Currency: EGP",
        "Net Amount: 10000.00",
        "VAT Rate: 14%",
        "VAT Amount: 1400.00",
        "Grand Total: 11400.00",
    ]
    y = 780
    for ln in lines:
        c.drawString(50, y, ln)
        y -= 22
    c.showPage()
    c.save()
    pdf_bytes = pdf_path.read_bytes()

    sf = sessionmaker(bind=pg_engine, autoflush=False, autocommit=False)
    settings = Settings(
        database_url=PG_URL,
        upload_dir=str(tmp_path / "uploads"),
    )
    actor = Actor(user_id=None, email="n8n@service", role="service")

    def _worker(idx: int):
        with sf() as db:
            return ingest_pdf_document(
                db,
                pdf_bytes=pdf_bytes,
                filename=f"race_{idx}.pdf",
                actor=actor,
                settings=settings,
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = list(pool.map(_worker, [1, 2]))

    verdicts = sorted([r1.verdict, r2.verdict])
    # At most one can AUTO_APPROVED; the second MUST be REJECTED_DUPLICATE
    assert "REJECTED_DUPLICATE" in verdicts
    assert verdicts.count("AUTO_APPROVED") <= 1


def test_postgres_concurrent_po_line_lock_prevents_overbilling(pg_engine) -> None:
    """Two concurrent invoices against partial-GRN PO-EG-2026-0105 (5 received) for 4 units each."""
    sf = sessionmaker(bind=pg_engine, autoflush=False, autocommit=False)

    # Reset PO-EG-2026-0105 billed_qty to 0 before test
    with sf() as db:
        po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-EG-2026-0105"))
        assert po is not None
        for pl in po.lines:
            pl.billed_qty = Decimal("0.000")
        db.commit()
        vendor = po.vendor
        pl0 = po.lines[0]
        tax_id = vendor.tax_id
        iban = vendor.iban
        unit_price = pl0.unit_price
        item_code = pl0.item_code

    run_tag = uuid.uuid4().hex[:8]

    def _bill_four_units(idx: int) -> str:
        qty = Decimal("4")
        net = q2(qty * unit_price)
        vat = q2(net * Decimal("0.14"))
        total = q2(net + vat)
        inv = ExtractedInvoice(
            supplier_tax_id=tax_id,
            invoice_number=f"PG-RACE-{run_tag}-{idx}",
            invoice_date="2026-12-20",
            currency="EGP",
            po_number="PO-EG-2026-0105",
            iban=iban,
            net=net,
            vat_rate=Decimal("0.14"),
            vat_amount=vat,
            total=total,
            lines=[
                ExtractedLine(
                    item_code=item_code,
                    quantity=qty,
                    unit_price=unit_price,
                    line_total=net,
                )
            ],
        )
        with sf() as db:
            doc = Document(
                correlation_id=f"pg-race-{run_tag}-{idx}",
                filename=f"split_{run_tag}_{idx}.pdf",
                file_path=f"/tmp/split_{run_tag}_{idx}.pdf",
                sha256=(uuid.uuid4().hex + uuid.uuid4().hex),
                file_size_bytes=1000,
                page_count=1,
                state="EXTRACTED",
                currency="EGP",
                net_amount=net,
                vat_amount=vat,
                total_amount=total,
            )
            db.add(doc)
            db.flush()
            res = evaluate_invoice(
                db,
                sha256=doc.sha256,
                extracted=inv,
                agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
                current_document_id=doc.id,
                today=date(2026, 12, 20),
            )
            doc.state = res.verdict
            if res.verdict == "AUTO_APPROVED":
                post_approved_invoice(
                    db,
                    document=doc,
                    extracted=inv,
                    matched_lines=res.matched_lines,
                    correlation_id=doc.correlation_id,
                )
            db.commit()
            return doc.state

    with ThreadPoolExecutor(max_workers=2) as pool:
        states = list(pool.map(_bill_four_units, [1, 2]))

    # 4 + 4 = 8 > 5 received => row lock MUST guarantee exactly ONE POSTED and ONE EXCEPTION_REVIEW
    assert sorted(states) == ["EXCEPTION_REVIEW", "POSTED"]
    with sf() as db:
        pl_check = db.scalar(select(POLine).where(POLine.item_code == "CMP-500"))
        assert pl_check is not None
        assert pl_check.billed_qty == Decimal("4.000")
