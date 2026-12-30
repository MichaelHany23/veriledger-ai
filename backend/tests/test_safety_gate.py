"""Fail-closed safety gate regression tests (Bugs 1-4 and Related Gaps 5-6)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.countries import COUNTRY_CONFIGS
from app.db.models import Base, Document, PurchaseOrder
from app.db.seed import seed_database
from app.schemas.invoice import (
    AgreementReport,
    ExtractedInvoice,
    ExtractedLine,
    ReaderOutput,
)
from app.services.posting import PostingError, post_approved_invoice
from app.services.readers import verify_reader_agreement
from app.services.rules_engine import _match_invoice_lines_to_po, evaluate_invoice, q2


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


def _clean_invoice_for_po(
    db: Session, po_number: str = "PO-EG-2026-0101", inv_num: str = "SG-TEST-001"
) -> ExtractedInvoice:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == po_number))
    assert po is not None
    vendor = po.vendor
    cfg = COUNTRY_CONFIGS[vendor.country_code]
    lines: list[ExtractedLine] = []
    net = Decimal("0.00")
    vat = Decimal("0.00")
    for pl in sorted(po.lines, key=lambda x: x.line_number):
        lt = q2(pl.ordered_qty * pl.unit_price)
        rate = cfg.standard_vat_rate if pl.vat_category == "STANDARD" else Decimal(0)
        net += lt
        vat += q2(lt * rate)
        lines.append(
            ExtractedLine(
                item_code=pl.item_code,
                description=pl.description_en,
                quantity=pl.ordered_qty,
                unit=pl.unit,
                unit_price=pl.unit_price,
                line_total=lt,
                vat_category=pl.vat_category,
            )
        )
    return ExtractedInvoice(
        supplier_name=vendor.name_en,
        supplier_tax_id=vendor.tax_id,
        invoice_number=inv_num,
        invoice_date="2026-12-10",
        due_date="2027-01-10",
        currency=po.currency,
        po_number=po.po_number,
        iban=vendor.iban,
        net=net,
        vat_rate=cfg.standard_vat_rate,
        vat_amount=vat,
        total=q2(net + vat),
        lines=lines,
    )


# ---------------------------------------------------------------------------
# Bug 1: Incomplete or non-positive invoice lines must NEVER auto-approve
# ---------------------------------------------------------------------------


def test_bug1_incomplete_line_with_inflated_header_goes_to_review(db: Session) -> None:
    inv = _clean_invoice_for_po(db, "PO-EG-2026-0101", inv_num="BUG1-NULL-001")
    # Blank out qty, unit_price, line_total and double header net/vat/total
    inv.lines = [
        ExtractedLine(
            item_code="PUMP-100",
            description="Industrial Water Pump",
            quantity=None,
            unit_price=None,
            line_total=None,
        )
    ]
    inv.net = Decimal("40000.00")
    inv.vat_amount = Decimal("5600.00")
    inv.total = Decimal("45600.00")

    res = evaluate_invoice(
        db,
        sha256="1" * 64,
        extracted=inv,
        agreement=_agreed(),
        today=date(2026, 12, 15),
    )
    codes = {d.code for d in res.discrepancies}
    assert res.verdict == "EXCEPTION_REVIEW"
    assert "FIELD_MISSING" in codes
    assert "MATH" in codes


@pytest.mark.parametrize(
    ("qty", "price"),
    [
        (Decimal(0), Decimal("3500.00")),
        (Decimal(-2), Decimal("3500.00")),
        (Decimal(4), Decimal("0.00")),
        (Decimal(4), Decimal("-100.00")),
    ],
)
def test_bug1_zero_or_negative_qty_and_price_rejected_from_auto_approval(
    db: Session, qty: Decimal, price: Decimal
) -> None:
    inv = _clean_invoice_for_po(db, "PO-EG-2026-0101", inv_num="BUG1-NONPOS")
    inv.lines[0].quantity = qty
    inv.lines[0].unit_price = price
    inv.lines[0].line_total = q2(qty * price)
    inv.net = sum((ln.line_total or Decimal(0) for ln in inv.lines), Decimal("0.00"))
    inv.vat_amount = q2(inv.net * Decimal("0.14"))
    inv.total = q2(inv.net + inv.vat_amount)

    res = evaluate_invoice(
        db,
        sha256="2" * 64,
        extracted=inv,
        agreement=_agreed(),
        today=date(2026, 12, 15),
    )
    assert res.verdict == "EXCEPTION_REVIEW"
    assert any(d.code in ("MATH", "FIELD_MISSING") for d in res.discrepancies)


# ---------------------------------------------------------------------------
# Bug 2: Repeated PO lines must sum quantities per po_line.id & safe fallback
# ---------------------------------------------------------------------------


def test_bug2_repeated_po_lines_cannot_bypass_qty_limit(db: Session) -> None:
    inv = _clean_invoice_for_po(db, "PO-EG-2026-0101", inv_num="BUG2-DUP-LINES")
    # Duplicate every line (so each line is within remaining qty alone, but summed is 2x)
    inv.lines = [ln.model_copy() for ln in inv.lines] + [ln.model_copy() for ln in inv.lines]
    inv.net = sum((ln.line_total or Decimal(0) for ln in inv.lines), Decimal("0.00"))
    inv.vat_amount = q2(inv.net * Decimal("0.14"))
    inv.total = q2(inv.net + inv.vat_amount)

    res = evaluate_invoice(
        db,
        sha256="3" * 64,
        extracted=inv,
        agreement=_agreed(),
        today=date(2026, 12, 15),
    )
    codes = {d.code for d in res.discrepancies}
    assert res.verdict == "EXCEPTION_REVIEW"
    assert "QTY_OVER" in codes


def test_bug2_positional_fallback_does_not_mis_map_after_coded_line(db: Session) -> None:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-EG-2026-0101"))
    assert po is not None
    po_lines = sorted(po.lines, key=lambda x: x.line_number)
    assert len(po_lines) == 2

    # Line 0 explicitly cites po_lines[1] (VALV-200); Line 1 has no item_code.
    # Positional fallback must NOT map Line 1 onto po_lines[1] (already used by Line 0)
    # nor silently guess across mixed coded/uncoded lines.
    inv_lines = [
        ExtractedLine(
            item_code=po_lines[1].item_code,
            description="Valve",
            quantity=Decimal(1),
            unit_price=po_lines[1].unit_price,
            line_total=po_lines[1].unit_price,
        ),
        ExtractedLine(
            item_code=None,
            description="Unlabeled line",
            quantity=Decimal(1),
            unit_price=po_lines[1].unit_price,
            line_total=po_lines[1].unit_price,
        ),
    ]
    matched, unmatched = _match_invoice_lines_to_po(inv_lines, po_lines)
    assert len(matched) == 1
    assert matched[0].po_line.id == po_lines[1].id
    assert len(unmatched) == 1


def test_bug2_positional_fallback_does_not_steal_explicitly_coded_po_line(db: Session) -> None:
    """Line 0 has no item_code while Line 1 explicitly cites po_lines[0] (PUMP-100).
    Positional fallback must NOT map Line 0 onto PUMP-100 (stealing/duplicating it)."""
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-EG-2026-0101"))
    assert po is not None
    po_lines = sorted(po.lines, key=lambda x: x.line_number)
    assert len(po_lines) == 2

    inv_lines = [
        ExtractedLine(
            item_code=None,
            description="Unlabeled line",
            quantity=Decimal(1),
            unit_price=po_lines[1].unit_price,
            line_total=po_lines[1].unit_price,
        ),
        ExtractedLine(
            item_code=po_lines[0].item_code,
            description="Pump",
            quantity=Decimal(1),
            unit_price=po_lines[0].unit_price,
            line_total=po_lines[0].unit_price,
        ),
    ]
    matched, unmatched = _match_invoice_lines_to_po(inv_lines, po_lines)
    # Line 1 matches po_lines[0] via explicit code; Line 0 cannot steal po_lines[0]!
    assert len(matched) == 1
    assert matched[0].po_line.id == po_lines[0].id
    assert matched[0].invoice_line.item_code == po_lines[0].item_code
    assert len(unmatched) == 1


# ---------------------------------------------------------------------------
# Bug 3: Numeric agreement must compare whole parsed Decimal tokens, not substrings
# ---------------------------------------------------------------------------


def _base_parsed_invoice(**overrides: object) -> ExtractedInvoice:
    data: dict[str, object] = {
        "supplier_name": "Nile Industrial Supplies",
        "supplier_tax_id": "310-445-892",
        "invoice_number": "INV-17",
        "invoice_date": "2026-12-10",
        "currency": "EGP",
        "po_number": "PO-12",
        "iban": "EG380019000500000000263180002",
        "net": Decimal("100.00"),
        "vat_amount": Decimal("14.00"),
        "total": Decimal("114.00"),
        "lines": [
            ExtractedLine(
                item_code="PUMP-100",
                description="Pump",
                quantity=Decimal(2),
                unit_price=Decimal("50.00"),
                line_total=Decimal("100.00"),
            )
        ],
    }
    data.update(overrides)
    return ExtractedInvoice.model_validate(data)


def test_bug3_leading_digit_amount_mismatch_is_caught() -> None:
    parsed = _base_parsed_invoice(total=Decimal("114.00"))
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    # Page actually says 1114.00, NOT 114.00!
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: INV-17  Date: 2026-12-10\n"
        "PO: PO-12  IBAN: EG380019000500000000263180002  Currency: EGP\n"
        "PUMP-100 Pump 2 50.00 100.00\n"
        "Net: 100.00  VAT: 14.00  Total: 1114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert any(d.field_name == "total" for d in report.disagreed_fields)


def test_bug3_exact_decimal_tokens_support_arabic_indic_and_thousands() -> None:
    parsed = _base_parsed_invoice(
        net=Decimal("1000.00"),
        vat_amount=Decimal("140.00"),
        total=Decimal("1140.00"),
        lines=[
            ExtractedLine(
                item_code="PUMP-100",
                description="Pump",
                quantity=Decimal(2),
                unit_price=Decimal("500.00"),
                line_total=Decimal("1000.00"),
            )
        ],
    )
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    ocr = (
        "310-445-892  INV-17  ٢٠٢٦-١٢-١٠  PO-12\n"
        "EG38 0019 0005 0000 0000 2631 8000 2  EGP\n"
        "PUMP-100 ٢ ٥٠٠٫٠٠ ١٬٠٠٠٫٠٠\n"
        "الصافي: ١٬٠٠٠٫٠٠  الضريبة: ١٤٠٫٠٠  الإجمالي: 1,140.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is True, f"Unexpected disagreements: {report.disagreed_fields}"


# ---------------------------------------------------------------------------
# Bug 4: Truncated identifiers and dates must NOT match longer tokens
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field_name", "truncated_value"),
    [
        ("invoice_number", "INV-1"),
        ("po_number", "PO-1"),
        ("iban", "EG380019"),
        ("supplier_tax_id", "310-445"),
    ],
)
def test_bug4_truncated_identifiers_are_rejected(field_name: str, truncated_value: str) -> None:
    parsed = _base_parsed_invoice(**{field_name: truncated_value})
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: INV-17  Date: 2026-12-10\n"
        "PO: PO-12  IBAN: EG380019000500000000263180002  Currency: EGP\n"
        "PUMP-100 Pump 2 50.00 100.00\n"
        "Net: 100.00  VAT: 14.00  Total: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert any(d.field_name == field_name for d in report.disagreed_fields)


def test_bug4_date_must_not_match_inside_longer_digit_string() -> None:
    parsed = _base_parsed_invoice(invoice_date="2026-12-10")
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: INV-17  Ref: 992026121088\n"
        "PO: PO-12  IBAN: EG380019000500000000263180002  Currency: EGP\n"
        "PUMP-100 Pump 2 50.00 100.00\n"
        "Net: 100.00  VAT: 14.00  Total: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert any(d.field_name == "invoice_date" for d in report.disagreed_fields)


def test_bug4_internal_spacing_and_hyphen_variations_still_match() -> None:
    parsed = _base_parsed_invoice(
        invoice_number="INV-17",
        po_number="PO-12",
        iban="EG380019000500000000263180002",
    )
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    ocr = (
        "Tax ID: 310 445 892\n"
        "Invoice: INV / 17  Date: 10/12/2026\n"
        "PO: PO 12  IBAN: EG38 0019 0005 0000 0000 2631 8000 2  Currency: EGP\n"
        "PUMP-100 Pump 2 50.00 100.00\n"
        "Net: 100.00  VAT: 14.00  Total: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is True, f"Unexpected disagreements: {report.disagreed_fields}"


# ---------------------------------------------------------------------------
# Gap 5: Reader B must verify each line's qty, unit_price, and line_total on OCR row
# ---------------------------------------------------------------------------


def test_gap5_reader_b_catches_line_item_disagreement() -> None:
    parsed = _base_parsed_invoice(
        lines=[
            ExtractedLine(
                item_code="PUMP-100",
                description="Pump",
                quantity=Decimal(2),
                unit_price=Decimal("50.00"),
                line_total=Decimal("100.00"),
            )
        ]
    )
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    # Headers match, but OCR line row shows qty=5 and unit_price=20.00 (not 2 and 50.00)
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: INV-17  Date: 2026-12-10\n"
        "PO: PO-12  IBAN: EG380019000500000000263180002  Currency: EGP\n"
        "PUMP-100 Pump 5 20.00 100.00\n"
        "Net: 100.00  VAT: 14.00  Total: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)

    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert any(d.field_name.startswith("line[1]") for d in report.disagreed_fields)


# ---------------------------------------------------------------------------
# Gap 6: Manual approval / posting must refuse incomplete lines
# ---------------------------------------------------------------------------


def test_gap6_posting_refuses_incomplete_lines_on_manual_approval(db: Session) -> None:
    inv = _clean_invoice_for_po(db, "PO-EG-2026-0101", inv_num="GAP6-MANUAL")
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == "PO-EG-2026-0101"))
    assert po is not None

    # Corrupt line quantity to None as if a bad extraction reached manual approval
    inv.lines[0].quantity = None
    doc = Document(
        correlation_id="corr-gap6",
        filename="gap6.pdf",
        file_path="/tmp/gap6.pdf",
        sha256="6" * 64,
        file_size_bytes=1024,
        page_count=1,
        state="APPROVED",
        vendor_id=po.vendor_id,
        po_id=po.id,
        currency=po.currency,
        net_amount=inv.net,
        vat_amount=inv.vat_amount,
        total_amount=inv.total,
    )
    db.add(doc)
    db.commit()

    po_lines_sorted = sorted(po.lines, key=lambda x: x.line_number)
    matched_lines, _ = _match_invoice_lines_to_po(inv.lines, po_lines_sorted)
    with pytest.raises(PostingError, match="incomplete"):
        post_approved_invoice(
            db,
            document=doc,
            extracted=inv,
            matched_lines=matched_lines,
            correlation_id=doc.correlation_id,
            actor_role="admin",
        )
