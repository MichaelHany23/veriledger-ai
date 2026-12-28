"""Unit tests for double-entry AP journal posting, PPV, reversals, and audit logging."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.countries import COUNTRY_CONFIGS
from app.db.models import AuditEvent, Base, Document, POLine, PurchaseOrder
from app.db.seed import seed_database
from app.schemas.invoice import AgreementReport, ExtractedInvoice, ExtractedLine
from app.services.posting import PostingError, post_approved_invoice, reverse_journal_entry
from app.services.rules_engine import evaluate_invoice, q2


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        seed_database(session)
        yield session
    engine.dispose()


def _make_doc_and_invoice(
    db: Session,
    po_number: str,
    *,
    sha_char: str,
    inv_num: str,
    price_mult: Decimal = Decimal(1),
) -> tuple[Document, ExtractedInvoice]:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == po_number))
    assert po is not None
    vendor = po.vendor
    cfg = COUNTRY_CONFIGS[vendor.country_code]

    lines: list[ExtractedLine] = []
    net = Decimal("0.00")
    vat = Decimal("0.00")
    for pl in sorted(po.lines, key=lambda x: x.line_number):
        price = q2(pl.unit_price * price_mult)
        lt = q2(pl.ordered_qty * price)
        rate = cfg.standard_vat_rate if pl.vat_category == "STANDARD" else Decimal(0)
        net += lt
        vat += q2(lt * rate)
        lines.append(
            ExtractedLine(
                item_code=pl.item_code,
                description=pl.description_en,
                quantity=pl.ordered_qty,
                unit=pl.unit,
                unit_price=price,
                line_total=lt,
                vat_category=pl.vat_category,
            )
        )

    total = q2(net + vat)
    extracted = ExtractedInvoice(
        supplier_name=vendor.name_en,
        supplier_tax_id=vendor.tax_id,
        invoice_number=inv_num,
        invoice_date="2026-12-10",
        currency=po.currency,
        po_number=po.po_number,
        iban=vendor.iban,
        net=net,
        vat_rate=cfg.standard_vat_rate,
        vat_amount=vat,
        total=total,
        lines=lines,
    )
    doc = Document(
        correlation_id=f"corr-{inv_num}",
        filename=f"{inv_num}.pdf",
        file_path=f"/tmp/{inv_num}.pdf",
        sha256=sha_char * 64,
        file_size_bytes=2048,
        page_count=1,
        state="AUTO_APPROVED",
        vendor_id=vendor.id,
        po_id=po.id,
        currency=po.currency,
        net_amount=net,
        vat_amount=vat,
        total_amount=total,
    )
    db.add(doc)
    db.commit()
    return doc, extracted


def _assert_balanced(entry) -> tuple[Decimal, Decimal]:
    dr = sum((ln.debit for ln in entry.lines), Decimal("0.00"))
    cr = sum((ln.credit for ln in entry.lines), Decimal("0.00"))
    assert dr > 0
    assert dr == cr
    return dr, cr


def test_clean_exact_price_posting_and_billed_qty_update(db: Session) -> None:
    doc, inv = _make_doc_and_invoice(db, "PO-EG-2026-0101", sha_char="1", inv_num="POST-001")
    eval_res = evaluate_invoice(
        db,
        sha256=doc.sha256,
        extracted=inv,
        agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
        current_document_id=doc.id,
    )
    assert eval_res.verdict == "AUTO_APPROVED"

    je = post_approved_invoice(
        db,
        document=doc,
        extracted=inv,
        matched_lines=eval_res.matched_lines,
        correlation_id=doc.correlation_id,
        posting_date=date(2026, 12, 28),
    )
    db.commit()

    dr, _ = _assert_balanced(je)
    assert dr == inv.total
    by_acct = {ln.account_code: (ln.debit, ln.credit) for ln in je.lines}
    assert by_acct["2150"] == (Decimal("20000.00"), Decimal("0.00"))  # GR/IR clearing
    assert by_acct["1300"] == (Decimal("2800.00"), Decimal("0.00"))  # Input VAT 14%
    assert by_acct["2000"] == (Decimal("0.00"), Decimal("22800.00"))  # AP
    assert "5100" not in by_acct  # No PPV on exact match
    assert doc.state == "POSTED"

    pump = db.scalar(select(POLine).where(POLine.item_code == "PUMP-100"))
    assert pump is not None and pump.billed_qty == Decimal("4.000")

    audit = db.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(je.id), AuditEvent.action == "INVOICE_POSTED"
        )
    )
    assert audit is not None


def test_unfavorable_and_favorable_ppv_entries(db: Session) -> None:
    # Unfavorable PPV: +1.5% (within 2% tolerance)
    doc_u, inv_u = _make_doc_and_invoice(
        db, "PO-EG-2026-0101", sha_char="2", inv_num="PPV-U", price_mult=Decimal("1.015")
    )
    res_u = evaluate_invoice(
        db,
        sha256=doc_u.sha256,
        extracted=inv_u,
        agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
        current_document_id=doc_u.id,
    )
    je_u = post_approved_invoice(
        db,
        document=doc_u,
        extracted=inv_u,
        matched_lines=res_u.matched_lines,
        correlation_id=doc_u.correlation_id,
    )
    db.commit()
    _assert_balanced(je_u)
    ppv_line_u = next(ln for ln in je_u.lines if ln.account_code == "5100")
    assert ppv_line_u.debit == Decimal("300.00")
    assert ppv_line_u.credit == Decimal("0.00")

    # Favorable PPV: -2.0% on Saudi PO-SA-2026-0201
    doc_f, inv_f = _make_doc_and_invoice(
        db, "PO-SA-2026-0201", sha_char="3", inv_num="PPV-F", price_mult=Decimal("0.98")
    )
    res_f = evaluate_invoice(
        db,
        sha256=doc_f.sha256,
        extracted=inv_f,
        agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
        current_document_id=doc_f.id,
    )
    je_f = post_approved_invoice(
        db,
        document=doc_f,
        extracted=inv_f,
        matched_lines=res_f.matched_lines,
        correlation_id=doc_f.correlation_id,
    )
    db.commit()
    _assert_balanced(je_f)
    ppv_line_f = next(ln for ln in je_f.lines if ln.account_code == "5100")
    assert ppv_line_f.debit == Decimal("0.00")
    assert ppv_line_f.credit == Decimal("50.00")


def test_mixed_exempt_and_standard_vat_posting(db: Session) -> None:
    doc, inv = _make_doc_and_invoice(db, "PO-EG-2026-0103", sha_char="4", inv_num="MIX-VAT")
    res = evaluate_invoice(
        db,
        sha256=doc.sha256,
        extracted=inv,
        agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
        current_document_id=doc.id,
    )
    je = post_approved_invoice(
        db,
        document=doc,
        extracted=inv,
        matched_lines=res.matched_lines,
        correlation_id=doc.correlation_id,
    )
    db.commit()
    _assert_balanced(je)
    by_acct = {ln.account_code: (ln.debit, ln.credit) for ln in je.lines}
    assert by_acct["2150"] == (Decimal("15000.00"), Decimal("0.00"))
    assert by_acct["1300"] == (Decimal("420.00"), Decimal("0.00"))  # Only LAB-402 taxed at 14%
    assert by_acct["2000"] == (Decimal("0.00"), Decimal("15420.00"))


def test_blocks_unapproved_and_double_posting(db: Session) -> None:
    doc, inv = _make_doc_and_invoice(db, "PO-EG-2026-0101", sha_char="5", inv_num="GUARD-01")
    doc.state = "EXCEPTION_REVIEW"
    db.commit()

    with pytest.raises(PostingError, match="EXCEPTION_REVIEW"):
        post_approved_invoice(
            db, document=doc, extracted=inv, matched_lines=[], correlation_id=doc.correlation_id
        )

    doc.state = "APPROVED"
    db.commit()
    post_approved_invoice(
        db, document=doc, extracted=inv, matched_lines=[], correlation_id=doc.correlation_id
    )
    db.commit()

    # Resetting state back to APPROVED still cannot bypass duplicate posting check
    doc.state = "APPROVED"
    db.commit()
    with pytest.raises(PostingError, match="already has posting"):
        post_approved_invoice(
            db, document=doc, extracted=inv, matched_lines=[], correlation_id=doc.correlation_id
        )


def test_reversal_swaps_debits_credits_and_blocks_double_reversal(db: Session) -> None:
    doc, inv = _make_doc_and_invoice(db, "PO-AE-2026-0301", sha_char="6", inv_num="REV-TEST")
    res = evaluate_invoice(
        db,
        sha256=doc.sha256,
        extracted=inv,
        agreement=AgreementReport(agreed=True, checked_fields=9, matched_fields=9),
        current_document_id=doc.id,
    )
    orig = post_approved_invoice(
        db,
        document=doc,
        extracted=inv,
        matched_lines=res.matched_lines,
        correlation_id=doc.correlation_id,
    )
    db.commit()

    with pytest.raises(PostingError, match="written reason"):
        reverse_journal_entry(db, entry_id=orig.id, reason="   ", correlation_id="rev-corr")

    rev = reverse_journal_entry(
        db,
        entry_id=orig.id,
        reason="Duplicate vendor submission discovered post-close",
        correlation_id="rev-corr",
        actor_role="admin",
    )
    db.commit()

    _assert_balanced(rev)
    assert rev.entry_type == "REVERSAL"
    assert rev.reverses_entry_id == orig.id
    for orig_ln, rev_ln in zip(orig.lines, rev.lines, strict=True):
        assert rev_ln.debit == orig_ln.credit
        assert rev_ln.credit == orig_ln.debit

    audit = db.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(rev.id), AuditEvent.action == "JOURNAL_REVERSED"
        )
    )
    assert audit is not None

    with pytest.raises(PostingError, match="already reversed"):
        reverse_journal_entry(
            db, entry_id=orig.id, reason="Second reversal attempt", correlation_id="rev-corr-2"
        )
