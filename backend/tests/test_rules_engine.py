"""Comprehensive unit tests covering all 14 deterministic rules and 3-way matching."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.countries import COUNTRY_CONFIGS
from app.db.models import Base, Document, POLine, PurchaseOrder, Vendor
from app.db.seed import seed_database
from app.schemas.invoice import (
    AgreementReport,
    ExtractedInvoice,
    ExtractedLine,
    FieldDisagreement,
)
from app.services.rules_engine import evaluate_invoice, normalize_invoice_number, q2


@pytest.fixture()
def db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    with Session(engine) as session:
        seed_database(session)
        yield session
    engine.dispose()


def _agreed() -> AgreementReport:
    return AgreementReport(agreed=True, checked_fields=9, matched_fields=9)


def _invoice_from_po(
    db: Session,
    po_number: str,
    *,
    invoice_number: str = "INV-TEST-0001",
    invoice_date: str = "2026-12-10",
    override_tax_id: str | None = None,
    override_iban: str | None = None,
    override_currency: str | None = None,
    override_vat_rate: Decimal | None = None,
    price_mult: Decimal = Decimal(1),
    qty_override: Decimal | None = None,
) -> ExtractedInvoice:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == po_number))
    assert po is not None
    vendor = po.vendor
    cfg = COUNTRY_CONFIGS[vendor.country_code]

    lines: list[ExtractedLine] = []
    net = Decimal("0.00")
    vat = Decimal("0.00")
    for pl in sorted(po.lines, key=lambda x: x.line_number):
        qty = qty_override if qty_override is not None else pl.ordered_qty
        price = q2(pl.unit_price * price_mult)
        lt = q2(qty * price)
        rate = cfg.standard_vat_rate if pl.vat_category == "STANDARD" else Decimal(0)
        net += lt
        vat += q2(lt * rate)
        lines.append(
            ExtractedLine(
                item_code=pl.item_code,
                description=pl.description_en,
                quantity=qty,
                unit=pl.unit,
                unit_price=price,
                line_total=lt,
                vat_category=pl.vat_category,
            )
        )

    total = q2(net + vat)
    return ExtractedInvoice(
        supplier_name=vendor.name_en,
        supplier_tax_id=override_tax_id or vendor.tax_id,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date="2027-01-10",
        currency=override_currency or po.currency,
        po_number=po.po_number,
        iban=override_iban or vendor.iban,
        net=net,
        vat_rate=override_vat_rate if override_vat_rate is not None else cfg.standard_vat_rate,
        vat_amount=vat,
        total=total,
        lines=lines,
    )


def _persist_doc(
    db: Session,
    *,
    sha256: str,
    vendor_id: int,
    inv_num: str,
    total: Decimal,
    inv_date: date,
    state: str = "POSTED",
) -> Document:
    doc = Document(
        correlation_id="corr-test",
        filename=f"{inv_num}.pdf",
        file_path=f"/tmp/{inv_num}.pdf",
        sha256=sha256,
        file_size_bytes=1024,
        page_count=1,
        state=state,
        vendor_id=vendor_id,
        normalized_invoice_number=normalize_invoice_number(inv_num),
        invoice_date=inv_date,
        total_amount=total,
    )
    db.add(doc)
    db.commit()
    return doc


@pytest.mark.parametrize(
    "po_number",
    [
        "PO-EG-2026-0101",  # Egypt 14%
        "PO-EG-2026-0103",  # Egypt mixed EXEMPT + STANDARD
        "PO-SA-2026-0201",  # Saudi 15%
        "PO-AE-2026-0301",  # UAE 5%
    ],
)
def test_clean_invoices_auto_approve(db: Session, po_number: str) -> None:
    inv = _invoice_from_po(db, po_number, invoice_number=f"CLN-{po_number}")
    res = evaluate_invoice(
        db,
        sha256=("a" if po_number.endswith("1") else "b") * 64,
        extracted=inv,
        agreement=_agreed(),
        today=date(2026, 12, 15),
    )
    assert res.verdict == "AUTO_APPROVED"
    assert res.discrepancies == []


def test_dup_file_and_dup_number_and_dup_near(db: Session) -> None:
    inv = _invoice_from_po(db, "PO-EG-2026-0101", invoice_number="EG-2026-0001")
    vendor = db.scalar(select(Vendor).where(Vendor.code == "V-EG-001"))
    assert vendor is not None
    _persist_doc(
        db,
        sha256="1" * 64,
        vendor_id=vendor.id,
        inv_num="EG-2026-0001",
        total=inv.total or Decimal(0),
        inv_date=date(2026, 12, 10),
    )

    # Exact SHA-256 duplicate
    res_file = evaluate_invoice(db, sha256="1" * 64, extracted=inv, agreement=_agreed())
    assert res_file.verdict == "REJECTED_DUPLICATE"
    assert any(d.code == "DUP_FILE" for d in res_file.discrepancies)

    # Reformatted invoice number duplicate (spaces/slashes)
    inv_reformatted = inv.model_copy(update={"invoice_number": "EG / 2026 / 0001"})
    res_num = evaluate_invoice(db, sha256="2" * 64, extracted=inv_reformatted, agreement=_agreed())
    assert res_num.verdict == "REJECTED_DUPLICATE"
    assert any(d.code == "DUP_NUMBER" for d in res_num.discrepancies)

    # Different invoice number, same vendor + total + date => DUP_NEAR (REVIEW)
    inv_near = inv.model_copy(update={"invoice_number": "EG-2026-9999"})
    res_near = evaluate_invoice(db, sha256="3" * 64, extracted=inv_near, agreement=_agreed())
    assert res_near.verdict == "EXCEPTION_REVIEW"
    assert any(d.code == "DUP_NEAR" for d in res_near.discrepancies)


def test_field_missing_and_reader_disagree(db: Session) -> None:
    inv = _invoice_from_po(db, "PO-EG-2026-0101")
    agreement = AgreementReport(
        agreed=False,
        missing_fields=["iban"],
        disagreed_fields=[
            FieldDisagreement(
                field_name="hidden_text",
                reader_a_value="TOTAL: 100.00",
                reader_b_excerpt="Not visible on rendered page",
            )
        ],
        checked_fields=9,
        matched_fields=7,
    )
    res = evaluate_invoice(db, sha256="4" * 64, extracted=inv, agreement=agreement)
    codes = {d.code for d in res.discrepancies}
    assert res.verdict == "EXCEPTION_REVIEW"
    assert "FIELD_MISSING" in codes
    assert "READER_DISAGREE" in codes


def test_math_errors_line_and_header(db: Session) -> None:
    inv = _invoice_from_po(db, "PO-EG-2026-0101")
    inv.lines[0].line_total = (inv.lines[0].line_total or Decimal(0)) + Decimal("10.00")
    inv.total = (inv.total or Decimal(0)) + Decimal("25.00")
    res = evaluate_invoice(db, sha256="5" * 64, extracted=inv, agreement=_agreed())
    math_fields = {d.field_name for d in res.discrepancies if d.code == "MATH"}
    assert res.verdict == "EXCEPTION_REVIEW"
    assert "line[1].line_total" in math_fields
    assert "net" in math_fields
    assert "total" in math_fields


def test_vat_rate_wrong_country_and_exempt_line_taxed(db: Session) -> None:
    # Wrong country VAT rate (20% in Egypt)
    inv_bad = _invoice_from_po(db, "PO-EG-2026-0101", override_vat_rate=Decimal("0.20"))
    inv_bad.vat_amount = q2((inv_bad.net or Decimal(0)) * Decimal("0.20"))
    inv_bad.total = q2((inv_bad.net or Decimal(0)) + inv_bad.vat_amount)
    res_bad = evaluate_invoice(db, sha256="6" * 64, extracted=inv_bad, agreement=_agreed())
    assert any(d.code == "VAT_RATE" for d in res_bad.discrepancies)

    # Charging 14% VAT on an EXEMPT medical line (PO-EG-2026-0103)
    inv_exempt = _invoice_from_po(db, "PO-EG-2026-0103", invoice_number="EX-001")
    inv_exempt.vat_amount = q2((inv_exempt.net or Decimal(0)) * Decimal("0.14"))
    inv_exempt.total = q2((inv_exempt.net or Decimal(0)) + inv_exempt.vat_amount)
    res_exempt = evaluate_invoice(db, sha256="7" * 64, extracted=inv_exempt, agreement=_agreed())
    assert any(
        d.code == "VAT_RATE" and d.field_name == "vat_amount" for d in res_exempt.discrepancies
    )


def test_vendor_unknown_pending_blocked_and_bank_changed(db: Session) -> None:
    # Unknown tax ID
    inv_unk = _invoice_from_po(db, "PO-EG-2026-0101", override_tax_id="999-888-777")
    res_unk = evaluate_invoice(db, sha256="8" * 64, extracted=inv_unk, agreement=_agreed())
    assert any(d.code == "VENDOR" for d in res_unk.discrepancies)

    # Pending vendor V-EG-004
    inv_pend = _invoice_from_po(db, "PO-EG-2026-0101", override_tax_id="622-901-334")
    res_pend = evaluate_invoice(db, sha256="9" * 64, extracted=inv_pend, agreement=_agreed())
    assert any(d.code == "VENDOR" and d.actual_value == "PENDING" for d in res_pend.discrepancies)

    # Blocked vendor V-EG-005
    inv_blk = _invoice_from_po(db, "PO-EG-2026-0101", override_tax_id="777-000-999")
    res_blk = evaluate_invoice(db, sha256="c" * 64, extracted=inv_blk, agreement=_agreed())
    assert any(d.code == "VENDOR" and d.actual_value == "BLOCKED" for d in res_blk.discrepancies)

    # Bank IBAN changed
    inv_bank = _invoice_from_po(
        db, "PO-EG-2026-0101", override_iban="EG380019000500000000263189999"
    )
    res_bank = evaluate_invoice(db, sha256="d" * 64, extracted=inv_bank, agreement=_agreed())
    assert res_bank.verdict == "EXCEPTION_REVIEW"
    assert any(d.code == "BANK_CHANGED" for d in res_bank.discrepancies)


def test_po_missing_expired_closed_wrong_vendor_and_grn_missing(db: Session) -> None:
    inv_missing = _invoice_from_po(db, "PO-EG-2026-0101")
    inv_missing.po_number = "PO-DOES-NOT-EXIST"
    res_missing = evaluate_invoice(db, sha256="e" * 64, extracted=inv_missing, agreement=_agreed())
    assert any(d.code == "PO" for d in res_missing.discrepancies)

    inv_exp = _invoice_from_po(db, "PO-EG-2026-0107", invoice_date="2026-12-10")
    res_exp = evaluate_invoice(db, sha256="f" * 64, extracted=inv_exp, agreement=_agreed())
    assert any(d.code == "PO" and d.actual_value == "EXPIRED" for d in res_exp.discrepancies)

    inv_closed = _invoice_from_po(db, "PO-EG-2026-0108")
    res_closed = evaluate_invoice(db, sha256="0" * 64, extracted=inv_closed, agreement=_agreed())
    assert any(d.code == "PO" and d.actual_value == "CLOSED" for d in res_closed.discrepancies)

    # Wrong vendor's PO (V-EG-002 tax ID against V-EG-001's PO)
    inv_wrong_v = _invoice_from_po(db, "PO-EG-2026-0101", override_tax_id="412-889-104")
    res_wrong_v = evaluate_invoice(db, sha256="a1" * 32, extracted=inv_wrong_v, agreement=_agreed())
    assert any(d.code == "PO" and d.field_name == "po.vendor_id" for d in res_wrong_v.discrepancies)

    # GRN missing (PO-EG-2026-0106)
    inv_nogrn = _invoice_from_po(db, "PO-EG-2026-0106")
    res_nogrn = evaluate_invoice(db, sha256="a2" * 32, extracted=inv_nogrn, agreement=_agreed())
    assert any(d.code == "GRN_MISSING" for d in res_nogrn.discrepancies)


def test_qty_over_and_split_invoice_exhaustion(db: Session) -> None:
    # PO-EG-2026-0105: ordered 10, received 5 (50% GRN)
    inv_over = _invoice_from_po(db, "PO-EG-2026-0105", qty_override=Decimal("6"))
    res_over = evaluate_invoice(db, sha256="b1" * 32, extracted=inv_over, agreement=_agreed())
    assert any(d.code == "QTY_OVER" for d in res_over.discrepancies)

    # Simulate first split invoice already billed 3 units -> remaining billable = 2
    po_line = db.scalar(select(POLine).where(POLine.item_code == "CMP-500"))
    assert po_line is not None
    po_line.billed_qty = Decimal("3.000")
    db.commit()

    # Second split invoice for 3 units exceeds remaining 2 -> QTY_OVER
    inv_split2 = _invoice_from_po(
        db, "PO-EG-2026-0105", invoice_number="SPLIT-2", qty_override=Decimal("3")
    )
    res_split2 = evaluate_invoice(db, sha256="b2" * 32, extracted=inv_split2, agreement=_agreed())
    assert any(d.code == "QTY_OVER" for d in res_split2.discrepancies)


def test_price_over_respects_2_pct_tolerance(db: Session) -> None:
    # +1.5% is within 2% tolerance -> AUTO_APPROVED
    inv_ok = _invoice_from_po(
        db, "PO-EG-2026-0101", invoice_number="TOL-OK", price_mult=Decimal("1.015")
    )
    res_ok = evaluate_invoice(db, sha256="c1" * 32, extracted=inv_ok, agreement=_agreed())
    assert res_ok.verdict == "AUTO_APPROVED"

    # +3.0% exceeds 2% tolerance -> PRICE_OVER
    inv_bad = _invoice_from_po(
        db, "PO-EG-2026-0101", invoice_number="TOL-BAD", price_mult=Decimal("1.03")
    )
    res_bad = evaluate_invoice(db, sha256="c2" * 32, extracted=inv_bad, agreement=_agreed())
    assert res_bad.verdict == "EXCEPTION_REVIEW"
    assert any(d.code == "PRICE_OVER" for d in res_bad.discrepancies)


@pytest.mark.parametrize(
    "po_number",
    ["PO-EG-2026-0104", "PO-SA-2026-0203", "PO-AE-2026-0303"],
)
def test_cap_exceeded_across_countries(db: Session, po_number: str) -> None:
    inv = _invoice_from_po(db, po_number, invoice_number=f"CAP-{po_number}")
    res = evaluate_invoice(
        db,
        sha256=("d1" if "EG" in po_number else "d2" if "SA" in po_number else "d3") * 32,
        extracted=inv,
        agreement=_agreed(),
    )
    assert res.verdict == "EXCEPTION_REVIEW"
    assert any(d.code == "CAP" for d in res.discrepancies)


def test_all_discrepancies_collected_and_duplicate_outranks_review(db: Session) -> None:
    vendor = db.scalar(select(Vendor).where(Vendor.code == "V-EG-001"))
    assert vendor is not None
    _persist_doc(
        db,
        sha256="e1" * 32,
        vendor_id=vendor.id,
        inv_num="DUP-MULTI-01",
        total=Decimal("100.00"),
        inv_date=date(2026, 12, 10),
    )

    # Triggers DUP_NUMBER + BANK_CHANGED + PRICE_OVER all at once
    inv = _invoice_from_po(
        db,
        "PO-EG-2026-0101",
        invoice_number="DUP / MULTI / 01",
        override_iban="EG000000000000000000000009999",
        price_mult=Decimal("1.10"),
    )
    res = evaluate_invoice(db, sha256="e2" * 32, extracted=inv, agreement=_agreed())
    codes = {d.code for d in res.discrepancies}
    assert res.verdict == "REJECTED_DUPLICATE"
    assert {"DUP_NUMBER", "BANK_CHANGED", "PRICE_OVER"}.issubset(codes)
