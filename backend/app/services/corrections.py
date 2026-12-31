"""Reviewer correction service: immutable original data, rule rerun, and audit logging.

Fail-closed guarantees:
- Original READER_A extraction rows are NEVER modified.
- Saving a correction reruns all 14 deterministic rules (including duplicate rechecks).
- A corrected invoice is NEVER auto-approved; a human must approve it with a reason.
- Duplicate detections transition the document to REJECTED_DUPLICATE and lock it.
- Sensitive edits (iban, supplier_tax_id, total) are flagged and original BANK_CHANGED
  warnings stay visible even after the reviewer edits the IBAN.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Decision, Discrepancy, Document, ExtractionCorrection, User
from app.schemas.invoice import ExtractedInvoice, ReaderOutput
from app.services.posting import record_audit_event
from app.services.readers import verify_reader_agreement
from app.services.rules_engine import DiscrepancyItem, evaluate_invoice, normalize_iban, q2

SENSITIVE_FIELDS: tuple[str, ...] = ("iban", "supplier_tax_id", "total")

_HEADER_FIELDS: tuple[str, ...] = (
    "supplier_name",
    "supplier_tax_id",
    "invoice_number",
    "invoice_date",
    "due_date",
    "currency",
    "po_number",
    "iban",
    "net",
    "vat_rate",
    "vat_amount",
    "total",
)
_NUMERIC_HEADER_FIELDS = {"net", "vat_rate", "vat_amount", "total"}
_LINE_FIELDS: tuple[str, ...] = (
    "item_code",
    "description",
    "quantity",
    "unit",
    "unit_price",
    "line_total",
    "vat_category",
)
_NUMERIC_LINE_FIELDS = {"quantity", "unit_price", "line_total"}


class CorrectionConflictError(ValueError):
    """Raised when a document cannot be corrected due to its current state."""


class CorrectionValidationError(ValueError):
    """Raised when a correction payload makes no changes or is otherwise invalid."""


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def _norm_compare(field_name: str, value: Any) -> Any:
    if value is None or value == "":
        return None
    if field_name in _NUMERIC_HEADER_FIELDS or field_name in _NUMERIC_LINE_FIELDS:
        try:
            return Decimal(str(value).replace(",", "").strip()).normalize()
        except InvalidOperation:
            return str(value).strip()
    if field_name == "iban":
        return normalize_iban(str(value))
    return str(value).strip()


def _json_scalar(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return str(value)
    return value


def compute_extraction_diff(
    previous: dict[str, Any] | None,
    updated: dict[str, Any],
) -> list[dict[str, Any]]:
    """Compute exact field-level diff (old -> new) for headers and line items."""
    prev = previous or {}
    changes: list[dict[str, Any]] = []

    for field_name in _HEADER_FIELDS:
        old_val = prev.get(field_name)
        new_val = updated.get(field_name)
        if _norm_compare(field_name, old_val) != _norm_compare(field_name, new_val):
            changes.append(
                {
                    "field": field_name,
                    "old": _json_scalar(old_val),
                    "new": _json_scalar(new_val),
                }
            )

    old_lines: list[dict[str, Any]] = list(prev.get("lines") or [])
    new_lines: list[dict[str, Any]] = list(updated.get("lines") or [])
    max_len = max(len(old_lines), len(new_lines))
    for i in range(max_len):
        old_ln = old_lines[i] if i < len(old_lines) else None
        new_ln = new_lines[i] if i < len(new_lines) else None
        if old_ln is None and new_ln is not None:
            changes.append({"field": f"lines[{i}]", "old": None, "new": new_ln})
        elif old_ln is not None and new_ln is None:
            changes.append({"field": f"lines[{i}]", "old": old_ln, "new": None})
        elif old_ln is not None and new_ln is not None:
            for attr in _LINE_FIELDS:
                ov = old_ln.get(attr)
                nv = new_ln.get(attr)
                if _norm_compare(attr, ov) != _norm_compare(attr, nv):
                    changes.append(
                        {
                            "field": f"lines[{i}].{attr}",
                            "old": _json_scalar(ov),
                            "new": _json_scalar(nv),
                        }
                    )
    return changes


def compute_sensitive_changes_vs_original(
    original: dict[str, Any] | None,
    updated: dict[str, Any],
) -> list[str]:
    """Return sorted list of sensitive fields differing from the original Reader A output."""
    orig = original or {}
    changed: list[str] = []
    for field_name in SENSITIVE_FIELDS:
        if _norm_compare(field_name, orig.get(field_name)) != _norm_compare(
            field_name, updated.get(field_name)
        ):
            changed.append(field_name)
    return sorted(changed)


def sensitive_editors_for_document(doc: Document) -> set[int]:
    """Return user IDs who edited a sensitive field when sensitive changes remain active."""
    if not doc.corrections or not doc.corrections[-1].sensitive_fields_changed:
        return set()
    editors: set[int] = set()
    for corr in doc.corrections:
        if any(
            ch.get("field") in SENSITIVE_FIELDS for ch in (corr.changes_json or [])
        ):
            editors.add(corr.corrected_by_user_id)
    return editors


def get_effective_extracted_invoice(
    doc: Document,
) -> tuple[ExtractedInvoice | None, dict[str, Any] | None, bool]:
    """Return (effective ExtractedInvoice, original READER_A JSON, has_corrections)."""
    reader_a = next((e for e in doc.extractions if e.reader == "READER_A"), None)
    original_json = reader_a.parsed_json if reader_a is not None else None
    if doc.corrections:
        latest = doc.corrections[-1]
        return ExtractedInvoice.model_validate(latest.corrected_json), original_json, True
    if original_json:
        return ExtractedInvoice.model_validate(original_json), original_json, False
    return None, None, False


def _extract_original_bank_mismatch(doc: Document) -> tuple[bool, dict[str, Any] | None]:
    """Capture original BANK_CHANGED once (before any edit) and never overwrite it."""
    if doc.corrections:
        first = doc.corrections[0]
        if first.had_original_bank_mismatch and first.original_bank_mismatch_json:
            return True, dict(first.original_bank_mismatch_json)
        return False, None
    for d in doc.discrepancies:
        if d.code == "BANK_CHANGED":
            return True, {
                "field_name": d.field_name or "iban",
                "expected_value": d.expected_value,
                "actual_value": d.actual_value,
                "message": d.message,
            }
    return False, None


def apply_reviewer_correction(
    db: Session,
    *,
    doc: Document,
    corrected: ExtractedInvoice,
    user: User,
    settings: Settings,
) -> tuple[ExtractionCorrection, str, list[DiscrepancyItem]]:
    """Persist a reviewer correction, rerun all 14 rules, and keep fail-closed state."""
    if doc.state != "EXCEPTION_REVIEW":
        raise CorrectionConflictError(
            f"Document #{doc.id} is in state '{doc.state}' and cannot be corrected."
        )
    if not corrected.lines:
        raise CorrectionValidationError("At least one line item is required.")

    reader_a = next((e for e in doc.extractions if e.reader == "READER_A"), None)
    reader_b = next((e for e in doc.extractions if e.reader == "READER_B"), None)
    original_json = reader_a.parsed_json if reader_a is not None else None
    previous_json = doc.corrections[-1].corrected_json if doc.corrections else original_json
    corrected_json = corrected.model_dump(mode="json")

    changes = compute_extraction_diff(previous_json, corrected_json)
    if not changes:
        raise CorrectionValidationError("No field values were changed.")

    sensitive_changed = compute_sensitive_changes_vs_original(original_json, corrected_json)
    had_bank_mismatch, orig_bank_mismatch = _extract_original_bank_mismatch(doc)
    had_hidden_text = any(
        d.code == "READER_DISAGREE" and d.field_name == "hidden_text" for d in doc.discrepancies
    )

    # Re-verify Reader B agreement against the corrected extraction (preserving hidden_text flag)
    ra_proxy = ReaderOutput(
        reader="READER_A",
        engine_name="reviewer_correction",
        raw_text=reader_a.raw_text if reader_a and reader_a.raw_text else "",
        parsed=corrected,
        hidden_text_detected=had_hidden_text,
        hidden_text_sample="Previously detected hidden white text" if had_hidden_text else None,
    )
    rb_proxy = ReaderOutput(
        reader="READER_B",
        engine_name=reader_b.engine_name if reader_b else "missing",
        raw_text=reader_b.raw_text if reader_b and reader_b.raw_text else "",
    )
    agreement = verify_reader_agreement(ra_proxy, rb_proxy)

    eval_res = evaluate_invoice(
        db,
        sha256=doc.sha256,
        extracted=corrected,
        agreement=agreement,
        current_document_id=doc.id,
        settings=settings,
    )

    final_discrepancies = list(eval_res.discrepancies)
    # Retain original BANK_CHANGED warning even if reviewer edited IBAN to match vendor master
    if had_bank_mismatch and orig_bank_mismatch is not None:
        if not any(d.code == "BANK_CHANGED" for d in final_discrepancies):
            final_discrepancies.append(
                DiscrepancyItem(
                    code="BANK_CHANGED",
                    severity="REVIEW",
                    field_name=str(orig_bank_mismatch.get("field_name") or "iban"),
                    expected_value=orig_bank_mismatch.get("expected_value"),
                    actual_value=orig_bank_mismatch.get("actual_value"),
                    message=(
                        "Original bank mismatch warning (retained after edit): "
                        + str(
                            orig_bank_mismatch.get("message")
                            or "IBAN differed from vendor master."
                        )
                    ),
                )
            )

    # Update Document metadata; never auto-approve after a reviewer correction!
    doc.vendor_id = eval_res.vendor.id if eval_res.vendor else None
    doc.po_id = eval_res.purchase_order.id if eval_res.purchase_order else None
    doc.normalized_invoice_number = eval_res.normalized_invoice_number
    doc.invoice_date = _parse_iso_date(corrected.invoice_date)
    doc.currency = corrected.currency
    doc.net_amount = q2(corrected.net) if corrected.net is not None else None
    doc.vat_amount = q2(corrected.vat_amount) if corrected.vat_amount is not None else None
    doc.total_amount = q2(corrected.total) if corrected.total is not None else None

    if eval_res.verdict == "REJECTED_DUPLICATE":
        doc.state = "REJECTED_DUPLICATE"
        db.add(
            Decision(
                document_id=doc.id,
                decided_by_user_id=user.id,
                decision="REJECTED_DUPLICATE",
                reason_code="DUP_NUMBER",
                reason_text="Duplicate invoice detected after reviewer correction.",
            )
        )
    else:
        doc.state = "EXCEPTION_REVIEW"

    # Replace stored discrepancies with rerun results (+ retained BANK_CHANGED warning)
    doc.discrepancies.clear()
    db.flush()
    for item in final_discrepancies:
        doc.discrepancies.append(
            Discrepancy(
                document_id=doc.id,
                code=item.code,
                severity=item.severity,
                field_name=item.field_name,
                expected_value=item.expected_value,
                actual_value=item.actual_value,
                message=item.message,
            )
        )

    correction = ExtractionCorrection(
        document_id=doc.id,
        corrected_by_user_id=user.id,
        original_json=original_json,
        corrected_json=corrected_json,
        changes_json=changes,
        sensitive_fields_changed=sensitive_changed,
        had_original_bank_mismatch=had_bank_mismatch,
        original_bank_mismatch_json=orig_bank_mismatch,
    )
    db.add(correction)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # Race or partial unique index collision on (vendor_id, normalized_invoice_number)
        raise CorrectionConflictError(
            "Corrected invoice number conflicts with an existing active invoice for this vendor."
        ) from None

    record_audit_event(
        db,
        correlation_id=doc.correlation_id,
        entity_type="document",
        entity_id=doc.id,
        action="EXTRACTION_CORRECTED",
        actor_user_id=user.id,
        actor_role=user.role,
        payload={
            "actor_email": user.email,
            "correction_id": correction.id,
            "changes": changes,
            "sensitive_fields_changed": sensitive_changed,
            "had_original_bank_mismatch": had_bank_mismatch,
            "rerun_verdict": eval_res.verdict,
            "resulting_state": doc.state,
            "discrepancy_codes": [d.code for d in final_discrepancies],
        },
    )
    return correction, eval_res.verdict, final_discrepancies
