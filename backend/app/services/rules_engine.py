"""Deterministic 14-rule validation & 3-way matching engine for VeriLedger (قَيد).

All monetary arithmetic uses Python Decimal (2 decimal places, ROUND_HALF_UP).
Every rule runs so reviewers see the complete set of discrepancies; duplicate
verdicts (DUP_FILE / DUP_NUMBER) outrank review verdicts.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.countries import COUNTRY_CONFIGS, CountryTaxConfig
from app.db.models import Document, POLine, PurchaseOrder, Vendor
from app.schemas.invoice import AgreementReport, ExtractedInvoice, ExtractedLine
from app.services.arabic_text import normalize_digits

TWO_PLACES = Decimal("0.01")

CURRENCY_TO_COUNTRY: dict[str, str] = {
    "EGP": "EG",
    "SAR": "SA",
    "AED": "AE",
}


def q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def normalize_invoice_number(raw: str | None) -> str | None:
    """Strip spaces, hyphens, slashes, and punctuation so reformatted duplicates collide."""
    if not raw:
        return None
    cleaned = re.sub(r"[^A-Z0-9]", "", normalize_digits(raw).upper())
    return cleaned or None


def normalize_tax_id(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"[^A-Z0-9]", "", normalize_digits(raw).upper())


def normalize_iban(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", "", normalize_digits(raw).upper())


@dataclass
class DiscrepancyItem:
    code: str
    severity: str  # "REJECT" or "REVIEW"
    message: str
    field_name: str | None = None
    expected_value: str | None = None
    actual_value: str | None = None


@dataclass
class MatchedLine:
    invoice_line: ExtractedLine
    po_line: POLine
    received_qty: Decimal
    remaining_billable_qty: Decimal


@dataclass
class EvaluationResult:
    verdict: str  # "AUTO_APPROVED", "EXCEPTION_REVIEW", or "REJECTED_DUPLICATE"
    discrepancies: list[DiscrepancyItem] = field(default_factory=list)
    vendor: Vendor | None = None
    purchase_order: PurchaseOrder | None = None
    matched_lines: list[MatchedLine] = field(default_factory=list)
    normalized_invoice_number: str | None = None


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _get_country_cap(currency: str | None, settings: Settings) -> Decimal | None:
    if not currency:
        return None
    caps = {
        "EGP": settings.cap_egp,
        "SAR": settings.cap_sar,
        "AED": settings.cap_aed,
    }
    return caps.get(currency.upper())


def _resolve_country_config(
    vendor: Vendor | None,
    currency: str | None,
    settings: Settings,
) -> CountryTaxConfig | None:
    if vendor and vendor.country_code in COUNTRY_CONFIGS:
        return COUNTRY_CONFIGS[vendor.country_code]
    if currency and currency.upper() in CURRENCY_TO_COUNTRY:
        return COUNTRY_CONFIGS[CURRENCY_TO_COUNTRY[currency.upper()]]
    return COUNTRY_CONFIGS.get(settings.default_country)


def _match_invoice_lines_to_po(
    inv_lines: list[ExtractedLine],
    po_lines: list[POLine],
) -> tuple[list[MatchedLine], list[ExtractedLine]]:
    """Match invoice lines to PO lines by explicit item_code first, then safe positional fallback.

    Pass 1 matches all lines with explicit item_codes (allowing multiple invoice lines
    referencing the same item_code to match that PO line so combined quantities are summed).
    Pass 2 applies positional fallback ONLY to uncoded lines when line counts match and the
    target PO line was NOT already claimed by an explicit code or another positional line.
    """
    by_code = {pl.item_code.strip().upper(): pl for pl in po_lines}
    resolved: list[POLine | None] = [None] * len(inv_lines)
    claimed_po_ids: set[int] = set()

    # Pass 1: explicit item_code matches
    for idx, il in enumerate(inv_lines):
        if il.item_code and il.item_code.strip():
            po_line = by_code.get(il.item_code.strip().upper())
            if po_line is not None:
                resolved[idx] = po_line
                claimed_po_ids.add(po_line.id)

    # Pass 2: positional fallback only for uncoded lines when counts match and slot is unclaimed
    if len(inv_lines) == len(po_lines):
        for idx, il in enumerate(inv_lines):
            if resolved[idx] is None and not (il.item_code and il.item_code.strip()):
                candidate = po_lines[idx]
                if candidate.id not in claimed_po_ids:
                    resolved[idx] = candidate
                    claimed_po_ids.add(candidate.id)

    matched: list[MatchedLine] = []
    unmatched: list[ExtractedLine] = []
    for il, po_line in zip(inv_lines, resolved, strict=True):
        if po_line is None:
            unmatched.append(il)
            continue
        received = sum((gl.received_qty for gl in po_line.grn_lines), Decimal(0))
        remaining = received - po_line.billed_qty
        matched.append(
            MatchedLine(
                invoice_line=il,
                po_line=po_line,
                received_qty=received,
                remaining_billable_qty=remaining,
            )
        )
    return matched, unmatched


def evaluate_invoice(
    db: Session,
    *,
    sha256: str,
    extracted: ExtractedInvoice | None,
    agreement: AgreementReport,
    current_document_id: int | None = None,
    settings: Settings | None = None,
    today: date | None = None,
) -> EvaluationResult:
    """Execute all 14 deterministic AP checks and 3-way match against PostgreSQL/SQLAlchemy."""
    cfg = settings or get_settings()
    ref_today = today or date.today()
    discrepancies: list[DiscrepancyItem] = []

    # 1. DUP_FILE — SHA-256 already seen
    dup_file_stmt = select(Document).where(Document.sha256 == sha256)
    if current_document_id is not None:
        dup_file_stmt = dup_file_stmt.where(Document.id != current_document_id)
    existing_file = db.scalar(dup_file_stmt)
    if existing_file is not None:
        discrepancies.append(
            DiscrepancyItem(
                code="DUP_FILE",
                severity="REJECT",
                field_name="sha256",
                expected_value="unique file hash",
                actual_value=sha256[:16],
                message=(
                    f"Exact file duplicate of document #{existing_file.id} "
                    f"({existing_file.filename})."
                ),
            )
        )

    # 4 & 5. FIELD_MISSING / READER_DISAGREE (from dual-reader agreement report)
    for missing_field in agreement.missing_fields:
        discrepancies.append(
            DiscrepancyItem(
                code="FIELD_MISSING",
                severity="REVIEW",
                field_name=missing_field,
                expected_value="non-empty value",
                actual_value="missing",
                message=f"Required field '{missing_field}' could not be extracted.",
            )
        )

    for disag in agreement.disagreed_fields:
        discrepancies.append(
            DiscrepancyItem(
                code="READER_DISAGREE",
                severity="REVIEW",
                field_name=disag.field_name,
                expected_value=disag.reader_a_value[:200],
                actual_value=disag.reader_b_excerpt[:200],
                message=f"Reader A and Reader B disagreed on '{disag.field_name}'.",
            )
        )

    if extracted is None:
        verdict = (
            "REJECTED_DUPLICATE"
            if any(d.severity == "REJECT" for d in discrepancies)
            else "EXCEPTION_REVIEW"
        )
        return EvaluationResult(verdict=verdict, discrepancies=discrepancies)

    norm_inv_num = normalize_invoice_number(extracted.invoice_number)
    inv_date = _parse_iso_date(extracted.invoice_date)

    # 8. VENDOR — lookup by normalized tax_id and require APPROVED status
    vendor: Vendor | None = None
    norm_tid = normalize_tax_id(extracted.supplier_tax_id)
    if norm_tid:
        all_vendors = db.scalars(select(Vendor)).all()
        vendor = next((v for v in all_vendors if normalize_tax_id(v.tax_id) == norm_tid), None)

    if vendor is None:
        discrepancies.append(
            DiscrepancyItem(
                code="VENDOR",
                severity="REVIEW",
                field_name="supplier_tax_id",
                expected_value="approved vendor in master data",
                actual_value=extracted.supplier_tax_id or "missing",
                message="Supplier tax ID does not match any registered vendor.",
            )
        )
    elif vendor.status != "APPROVED":
        discrepancies.append(
            DiscrepancyItem(
                code="VENDOR",
                severity="REVIEW",
                field_name="vendor.status",
                expected_value="APPROVED",
                actual_value=vendor.status,
                message=(
                    f"Vendor {vendor.code} ({vendor.name_en}) status is "
                    f"{vendor.status}, not APPROVED."
                ),
            )
        )

    # 2. DUP_NUMBER — same vendor + normalized invoice number (active, not released)
    if vendor is not None and norm_inv_num:
        dup_num_stmt = select(Document).where(
            Document.vendor_id == vendor.id,
            Document.normalized_invoice_number == norm_inv_num,
            Document.state.notin_(("REJECTED_DUPLICATE", "FAILED")),
            Document.number_released.is_(False),
        )
        if current_document_id is not None:
            dup_num_stmt = dup_num_stmt.where(Document.id != current_document_id)
        existing_num = db.scalar(dup_num_stmt)
        if existing_num is not None:
            discrepancies.append(
                DiscrepancyItem(
                    code="DUP_NUMBER",
                    severity="REJECT",
                    field_name="invoice_number",
                    expected_value="unique per vendor",
                    actual_value=extracted.invoice_number,
                    message=(
                        f"Duplicate invoice number '{extracted.invoice_number}' (normalized "
                        f"'{norm_inv_num}') already recorded on document #{existing_num.id}."
                    ),
                )
            )

    # 3. DUP_NEAR — same vendor, total_amount, and invoice_date (different invoice number)
    if vendor is not None and extracted.total is not None and inv_date is not None:
        near_stmt = select(Document).where(
            Document.vendor_id == vendor.id,
            Document.total_amount == q2(extracted.total),
            Document.invoice_date == inv_date,
            Document.state.notin_(("REJECTED_DUPLICATE", "FAILED")),
            Document.number_released.is_(False),
        )
        if current_document_id is not None:
            near_stmt = near_stmt.where(Document.id != current_document_id)
        if norm_inv_num:
            near_stmt = near_stmt.where(Document.normalized_invoice_number != norm_inv_num)
        existing_near = db.scalar(near_stmt)
        if existing_near is not None:
            discrepancies.append(
                DiscrepancyItem(
                    code="DUP_NEAR",
                    severity="REVIEW",
                    field_name="total",
                    expected_value="no matching vendor+total+date",
                    actual_value=f"{extracted.total:.2f} on {inv_date.isoformat()}",
                    message=(
                        f"Potential near-duplicate of document #{existing_near.id}: same vendor, "
                        f"total ({extracted.total:.2f}), and date ({inv_date.isoformat()})."
                    ),
                )
            )

    # 9. BANK_CHANGED — IBAN differs from supplier record
    if vendor is not None and extracted.iban:
        ext_iban = normalize_iban(extracted.iban)
        master_iban = normalize_iban(vendor.iban)
        if ext_iban != master_iban:
            discrepancies.append(
                DiscrepancyItem(
                    code="BANK_CHANGED",
                    severity="REVIEW",
                    field_name="iban",
                    expected_value=master_iban,
                    actual_value=ext_iban,
                    message=(
                        f"Invoice IBAN ({ext_iban}) differs from approved vendor master IBAN "
                        f"({master_iban})."
                    ),
                )
            )

    # 10. PO — lookup Purchase Order and lock its PO lines for 3-way matching
    po: PurchaseOrder | None = None
    locked_po_lines: list[POLine] = []
    matched_lines: list[MatchedLine] = []

    if extracted.po_number:
        po = db.scalar(
            select(PurchaseOrder)
            .where(PurchaseOrder.po_number == extracted.po_number.strip())
            .options(selectinload(PurchaseOrder.goods_receipts))
        )

    if po is None:
        discrepancies.append(
            DiscrepancyItem(
                code="PO",
                severity="REVIEW",
                field_name="po_number",
                expected_value="valid open PO",
                actual_value=extracted.po_number or "missing",
                message=f"Purchase order '{extracted.po_number}' not found.",
            )
        )
    else:
        # Row-level lock on po_lines so concurrent invoices cannot double-consume quantity
        locked_po_lines = list(
            db.scalars(
                select(POLine)
                .where(POLine.po_id == po.id)
                .options(selectinload(POLine.grn_lines))
                .order_by(POLine.line_number)
                .with_for_update()
            ).all()
        )

        if po.status != "OPEN":
            discrepancies.append(
                DiscrepancyItem(
                    code="PO",
                    severity="REVIEW",
                    field_name="po.status",
                    expected_value="OPEN",
                    actual_value=po.status,
                    message=f"Purchase order {po.po_number} is {po.status}, not OPEN.",
                )
            )
        if po.expiry_date < (inv_date or ref_today):
            discrepancies.append(
                DiscrepancyItem(
                    code="PO",
                    severity="REVIEW",
                    field_name="po.expiry_date",
                    expected_value=f"<= {po.expiry_date.isoformat()}",
                    actual_value=(inv_date or ref_today).isoformat(),
                    message=(
                        f"Purchase order {po.po_number} expired on {po.expiry_date.isoformat()}."
                    ),
                )
            )
        if vendor is not None and po.vendor_id != vendor.id:
            discrepancies.append(
                DiscrepancyItem(
                    code="PO",
                    severity="REVIEW",
                    field_name="po.vendor_id",
                    expected_value=str(vendor.id),
                    actual_value=str(po.vendor_id),
                    message=f"Purchase order {po.po_number} belongs to a different supplier.",
                )
            )
        if extracted.currency and po.currency.upper() != extracted.currency.upper():
            discrepancies.append(
                DiscrepancyItem(
                    code="PO",
                    severity="REVIEW",
                    field_name="currency",
                    expected_value=po.currency,
                    actual_value=extracted.currency,
                    message=(
                        f"Invoice currency {extracted.currency} does not match "
                        f"PO currency {po.currency}."
                    ),
                )
            )

        # 11. GRN_MISSING — at least one goods receipt required
        if not po.goods_receipts:
            discrepancies.append(
                DiscrepancyItem(
                    code="GRN_MISSING",
                    severity="REVIEW",
                    field_name="goods_receipts",
                    expected_value=">= 1 goods receipt",
                    actual_value="0",
                    message=f"No goods receipt (GRN) recorded against {po.po_number}.",
                )
            )

        # 12 & 13. 3-way line matching: QTY_OVER and PRICE_OVER
        if extracted.lines:
            matched_lines, unmatched_lines = _match_invoice_lines_to_po(
                extracted.lines, locked_po_lines
            )
            for uline in unmatched_lines:
                discrepancies.append(
                    DiscrepancyItem(
                        code="PO",
                        severity="REVIEW",
                        field_name="lines",
                        expected_value="item present on PO",
                        actual_value=uline.item_code or uline.description or "unknown",
                        message=(
                            f"Invoice line '{uline.item_code or uline.description}' "
                            f"not found on {po.po_number}."
                        ),
                    )
                )

            price_tol_mult = Decimal(1) + (cfg.price_tolerance_pct / Decimal(100))

            # Bug 2 fix: sum invoice quantities per matched po_line.id so repeated lines cannot
            # bypass the remaining billable quantity limit.
            grouped_by_po_line: dict[int, list[MatchedLine]] = {}
            for ml in matched_lines:
                grouped_by_po_line.setdefault(ml.po_line.id, []).append(ml)

            if po.goods_receipts:
                for group in grouped_by_po_line.values():
                    first = group[0]
                    pl = first.po_line
                    qty_values = [
                        ml.invoice_line.quantity
                        for ml in group
                        if ml.invoice_line.quantity is not None
                    ]
                    if qty_values:
                        total_billed_on_inv = sum(qty_values, Decimal(0))
                        if total_billed_on_inv > first.remaining_billable_qty:
                            discrepancies.append(
                                DiscrepancyItem(
                                    code="QTY_OVER",
                                    severity="REVIEW",
                                    field_name=f"line:{pl.item_code}.quantity",
                                    expected_value=f"<= {first.remaining_billable_qty}",
                                    actual_value=str(total_billed_on_inv),
                                    message=(
                                        f"Line {pl.item_code}: combined billed qty "
                                        f"{total_billed_on_inv} across {len(qty_values)} "
                                        f"invoice line(s) exceeds remaining unbilled received "
                                        f"qty {first.remaining_billable_qty} (received "
                                        f"{first.received_qty}, already billed {pl.billed_qty})."
                                    ),
                                )
                            )

            for ml in matched_lines:
                il = ml.invoice_line
                pl = ml.po_line
                if il.unit_price is not None:
                    max_price = q2(pl.unit_price * price_tol_mult)
                    if il.unit_price > max_price:
                        discrepancies.append(
                            DiscrepancyItem(
                                code="PRICE_OVER",
                                severity="REVIEW",
                                field_name=f"line:{pl.item_code}.unit_price",
                                expected_value=(
                                    f"<= {max_price:.2f} "
                                    f"(PO {pl.unit_price:.2f} +{cfg.price_tolerance_pct}%)"
                                ),
                                actual_value=f"{il.unit_price:.2f}",
                                message=(
                                    f"Line {pl.item_code}: unit price {il.unit_price:.2f} exceeds "
                                    f"PO price {pl.unit_price:.2f} by more than "
                                    f"{cfg.price_tolerance_pct}%."
                                ),
                            )
                        )
        else:
            discrepancies.append(
                DiscrepancyItem(
                    code="FIELD_MISSING",
                    severity="REVIEW",
                    field_name="lines",
                    expected_value=">= 1 invoice line",
                    actual_value="0",
                    message="No invoice line items extracted for 3-way matching.",
                )
            )

    # 6. Line completeness & MATH — fail closed on missing/non-positive line values and net sum
    tol = cfg.math_tolerance
    line_sum = Decimal("0.00")
    all_lines_have_totals = bool(extracted.lines)
    for idx, ln in enumerate(extracted.lines, start=1):
        missing_line_attrs: list[str] = []
        if ln.quantity is None:
            missing_line_attrs.append("quantity")
        if ln.unit_price is None:
            missing_line_attrs.append("unit_price")
        if ln.line_total is None:
            missing_line_attrs.append("line_total")

        for attr in missing_line_attrs:
            discrepancies.append(
                DiscrepancyItem(
                    code="FIELD_MISSING",
                    severity="REVIEW",
                    field_name=f"line[{idx}].{attr}",
                    expected_value="positive numeric value",
                    actual_value="missing",
                    message=f"Line {idx} is missing required field '{attr}'.",
                )
            )

        if ln.quantity is not None and ln.quantity <= Decimal(0):
            discrepancies.append(
                DiscrepancyItem(
                    code="MATH",
                    severity="REVIEW",
                    field_name=f"line[{idx}].quantity",
                    expected_value="> 0",
                    actual_value=str(ln.quantity),
                    message=f"Line {idx} quantity ({ln.quantity}) must be greater than zero.",
                )
            )
        if ln.unit_price is not None and ln.unit_price <= Decimal(0):
            discrepancies.append(
                DiscrepancyItem(
                    code="MATH",
                    severity="REVIEW",
                    field_name=f"line[{idx}].unit_price",
                    expected_value="> 0",
                    actual_value=f"{ln.unit_price:.2f}",
                    message=(
                        f"Line {idx} unit price ({ln.unit_price:.2f}) must be greater than zero."
                    ),
                )
            )

        if not missing_line_attrs:
            assert (
                ln.quantity is not None
                and ln.unit_price is not None
                and ln.line_total is not None
            )
            expected_lt = q2(ln.quantity * ln.unit_price)
            if abs(expected_lt - q2(ln.line_total)) > tol:
                discrepancies.append(
                    DiscrepancyItem(
                        code="MATH",
                        severity="REVIEW",
                        field_name=f"line[{idx}].line_total",
                        expected_value=f"{expected_lt:.2f}",
                        actual_value=f"{ln.line_total:.2f}",
                        message=(
                            f"Line {idx} arithmetic mismatch: {ln.quantity} x {ln.unit_price:.2f} "
                            f"= {expected_lt:.2f}, invoice states {ln.line_total:.2f}."
                        ),
                    )
                )
            line_sum += q2(ln.line_total)
        else:
            all_lines_have_totals = False

    if extracted.net is not None:
        if not all_lines_have_totals:
            discrepancies.append(
                DiscrepancyItem(
                    code="MATH",
                    severity="REVIEW",
                    field_name="net",
                    expected_value="verifiable sum of complete line totals",
                    actual_value=f"{extracted.net:.2f}",
                    message=(
                        f"Cannot verify invoice net ({extracted.net:.2f}) because line totals "
                        "are missing or incomplete."
                    ),
                )
            )
        elif abs(line_sum - q2(extracted.net)) > tol:
            discrepancies.append(
                DiscrepancyItem(
                    code="MATH",
                    severity="REVIEW",
                    field_name="net",
                    expected_value=f"{line_sum:.2f}",
                    actual_value=f"{extracted.net:.2f}",
                    message=(
                        f"Line sum ({line_sum:.2f}) does not equal invoice net "
                        f"({extracted.net:.2f})."
                    ),
                )
            )

    if (
        extracted.net is not None
        and extracted.vat_amount is not None
        and extracted.total is not None
    ):
        expected_total = q2(extracted.net + extracted.vat_amount)
        if abs(expected_total - q2(extracted.total)) > tol:
            discrepancies.append(
                DiscrepancyItem(
                    code="MATH",
                    severity="REVIEW",
                    field_name="total",
                    expected_value=f"{expected_total:.2f}",
                    actual_value=f"{extracted.total:.2f}",
                    message=(
                        f"Header arithmetic mismatch: net ({extracted.net:.2f}) + VAT "
                        f"({extracted.vat_amount:.2f}) = {expected_total:.2f}, invoice states "
                        f"{extracted.total:.2f}."
                    ),
                )
            )

    # 7. VAT_RATE — valid for country and PO line tax categories (STANDARD vs EXEMPT)
    country_cfg = _resolve_country_config(vendor, extracted.currency, cfg)
    if country_cfg is not None:
        if extracted.vat_rate is not None and extracted.vat_rate not in country_cfg.valid_vat_rates:
            discrepancies.append(
                DiscrepancyItem(
                    code="VAT_RATE",
                    severity="REVIEW",
                    field_name="vat_rate",
                    expected_value=", ".join(str(r) for r in country_cfg.valid_vat_rates),
                    actual_value=str(extracted.vat_rate),
                    message=(
                        f"VAT rate {extracted.vat_rate} is not valid for {country_cfg.name} "
                        f"(allowed: {[str(r) for r in country_cfg.valid_vat_rates]})."
                    ),
                )
            )
        if extracted.vat_amount is not None and extracted.net is not None and extracted.net > 0:
            if matched_lines and all(
                ml.invoice_line.line_total is not None for ml in matched_lines
            ):
                expected_vat = sum(
                    (
                        q2(
                            q2(ml.invoice_line.line_total or Decimal(0))
                            * (
                                country_cfg.standard_vat_rate
                                if ml.po_line.vat_category == "STANDARD"
                                else Decimal(0)
                            )
                        )
                        for ml in matched_lines
                    ),
                    Decimal("0.00"),
                )
                if abs(q2(extracted.vat_amount) - expected_vat) > tol:
                    discrepancies.append(
                        DiscrepancyItem(
                            code="VAT_RATE",
                            severity="REVIEW",
                            field_name="vat_amount",
                            expected_value=f"{expected_vat:.2f}",
                            actual_value=f"{extracted.vat_amount:.2f}",
                            message=(
                                f"VAT amount ({extracted.vat_amount:.2f}) does not match expected "
                                f"{country_cfg.name} VAT ({expected_vat:.2f}) for PO line "
                                f"categories."
                            ),
                        )
                    )
            else:
                valid_vats = [q2(extracted.net * r) for r in country_cfg.valid_vat_rates]
                if not any(abs(q2(extracted.vat_amount) - ev) <= tol for ev in valid_vats):
                    discrepancies.append(
                        DiscrepancyItem(
                            code="VAT_RATE",
                            severity="REVIEW",
                            field_name="vat_amount",
                            expected_value=" or ".join(f"{v:.2f}" for v in valid_vats),
                            actual_value=f"{extracted.vat_amount:.2f}",
                            message=(
                                f"VAT amount ({extracted.vat_amount:.2f}) does not match any valid "
                                f"{country_cfg.name} VAT rate on net {extracted.net:.2f}."
                            ),
                        )
                    )

    # 14. CAP — auto-approval spending limit per currency
    if extracted.total is not None:
        cap = _get_country_cap(extracted.currency, cfg)
        if cap is None:
            discrepancies.append(
                DiscrepancyItem(
                    code="CAP",
                    severity="REVIEW",
                    field_name="currency",
                    expected_value="EGP, SAR, or AED",
                    actual_value=extracted.currency or "missing",
                    message=(
                        f"Unsupported currency '{extracted.currency}' has no configured "
                        "approval cap."
                    ),
                )
            )
        elif q2(extracted.total) > cap:
            discrepancies.append(
                DiscrepancyItem(
                    code="CAP",
                    severity="REVIEW",
                    field_name="total",
                    expected_value=f"<= {cap:.2f} {extracted.currency}",
                    actual_value=f"{extracted.total:.2f} {extracted.currency}",
                    message=(
                        f"Invoice total {extracted.total:.2f} {extracted.currency} exceeds "
                        f"auto-approval cap of {cap:.2f} {extracted.currency}."
                    ),
                )
            )

    # Final verdict hierarchy: REJECT (duplicate) outranks REVIEW; zero issues => AUTO_APPROVED
    if any(d.severity == "REJECT" for d in discrepancies):
        verdict = "REJECTED_DUPLICATE"
    elif discrepancies:
        verdict = "EXCEPTION_REVIEW"
    else:
        verdict = "AUTO_APPROVED"

    return EvaluationResult(
        verdict=verdict,
        discrepancies=discrepancies,
        vendor=vendor,
        purchase_order=po,
        matched_lines=matched_lines,
        normalized_invoice_number=norm_inv_num,
    )
