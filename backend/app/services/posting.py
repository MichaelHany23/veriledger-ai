"""Double-entry AP journal posting, immutable reversal, and append-only audit service.

Accounting entries (Section 3):
  - Goods Receipt (seeded / ERP): DR Inventory (1200) / CR GR/IR Clearing (2150)
  - Approved Invoice:
      DR GR/IR Clearing (2150)           = sum(qty * PO unit price)
      DR or CR Purchase Price Variance   = invoiced net - GR/IR clearing (when non-zero)
      DR Input VAT (1300)                = VAT amount (when > 0)
      CR Accounts Payable (2000)         = Grand Total
Entries must balance strictly (SUM(debit) == SUM(credit)), are never edited,
and one invoice can create only one posting.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, Document, JournalEntry, JournalLine
from app.schemas.invoice import ExtractedInvoice
from app.services.rules_engine import MatchedLine, q2

ACCT_INVENTORY = ("1200", "Inventory")
ACCT_INPUT_VAT = ("1300", "Input VAT")
ACCT_AP = ("2000", "Accounts Payable")
ACCT_GRIR = ("2150", "GR/IR Clearing")
ACCT_PPV = ("5100", "Purchase Price Variance")


class PostingError(ValueError):
    """Raised when a journal posting violates accounting or state invariants."""


def record_audit_event(
    db: Session,
    *,
    correlation_id: str,
    entity_type: str,
    entity_id: str | int,
    action: str,
    actor_role: str = "system",
    actor_user_id: int | None = None,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        correlation_id=correlation_id,
        entity_type=entity_type,
        entity_id=str(entity_id),
        action=action,
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        payload=payload,
    )
    db.add(event)
    return event


def _assert_balanced(lines: list[JournalLine]) -> tuple[Decimal, Decimal]:
    total_debit = sum((q2(ln.debit) for ln in lines), Decimal("0.00"))
    total_credit = sum((q2(ln.credit) for ln in lines), Decimal("0.00"))
    if total_debit <= Decimal("0.00"):
        raise PostingError("Journal entry must have positive debit and credit totals.")
    if total_debit != total_credit:
        raise PostingError(
            f"Unbalanced journal entry: debit={total_debit:.2f} != credit={total_credit:.2f}"
        )
    return total_debit, total_credit


def post_approved_invoice(
    db: Session,
    *,
    document: Document,
    extracted: ExtractedInvoice,
    matched_lines: list[MatchedLine],
    correlation_id: str,
    actor_user_id: int | None = None,
    actor_role: str = "system",
    posting_date: date | None = None,
) -> JournalEntry:
    """Create the single balanced AP journal entry for an approved invoice and update billed_qty."""
    if document.state not in ("AUTO_APPROVED", "APPROVED"):
        raise PostingError(
            f"Cannot post document #{document.id} in state '{document.state}'; "
            "must be AUTO_APPROVED or APPROVED."
        )

    existing_je = db.scalar(
        select(JournalEntry).where(
            JournalEntry.document_id == document.id,
            JournalEntry.entry_type == "INVOICE_POSTING",
        )
    )
    if existing_je is not None:
        raise PostingError(
            f"Document #{document.id} already has posting {existing_je.entry_number}."
        )

    if extracted.total is None or extracted.net is None:
        raise PostingError("Cannot post invoice without net and total amounts.")

    # Fail closed: refuse to post zero-line, incomplete, or non-positive invoice lines
    if not extracted.lines:
        raise PostingError(f"Cannot post invoice #{document.id} with no line items.")

    for idx, ln in enumerate(extracted.lines, start=1):
        if (
            ln.quantity is None
            or ln.unit_price is None
            or ln.line_total is None
            or ln.quantity <= Decimal(0)
            or ln.unit_price <= Decimal(0)
        ):
            raise PostingError(
                f"Cannot post invoice #{document.id}: line {idx} is incomplete "
                "(quantity, unit_price, and line_total must be present and > 0)."
            )

    total = q2(extracted.total)
    vat_amount = q2(extracted.vat_amount or Decimal("0.00"))
    net_implied = q2(total - vat_amount)
    currency = (extracted.currency or document.currency or "EGP").upper()
    p_date = posting_date or date.today()

    if matched_lines:
        for idx, ml in enumerate(matched_lines, start=1):
            if ml.invoice_line.quantity is None or ml.invoice_line.quantity <= Decimal(0):
                raise PostingError(
                    f"Cannot post invoice #{document.id}: matched line {idx} is incomplete "
                    "(quantity must be present and > 0)."
                )
        grir_amount = sum(
            (
                q2(ml.invoice_line.quantity * ml.po_line.unit_price)  # type: ignore[operator]
                for ml in matched_lines
            ),
            Decimal("0.00"),
        )
    else:
        # Fallback for manual exception approvals where a PO was absent
        grir_amount = net_implied

    ppv = q2(net_implied - grir_amount)

    lines: list[JournalLine] = []
    if grir_amount > Decimal("0.00"):
        lines.append(
            JournalLine(
                account_code=ACCT_GRIR[0],
                account_name=ACCT_GRIR[1],
                debit=grir_amount,
                credit=Decimal("0.00"),
                memo=f"Clear GR/IR for invoice {extracted.invoice_number or document.id}",
            )
        )

    if ppv > Decimal("0.00"):
        lines.append(
            JournalLine(
                account_code=ACCT_PPV[0],
                account_name=ACCT_PPV[1],
                debit=ppv,
                credit=Decimal("0.00"),
                memo="Unfavorable purchase price variance",
            )
        )
    elif ppv < Decimal("0.00"):
        lines.append(
            JournalLine(
                account_code=ACCT_PPV[0],
                account_name=ACCT_PPV[1],
                debit=Decimal("0.00"),
                credit=abs(ppv),
                memo="Favorable purchase price variance",
            )
        )

    if vat_amount > Decimal("0.00"):
        lines.append(
            JournalLine(
                account_code=ACCT_INPUT_VAT[0],
                account_name=ACCT_INPUT_VAT[1],
                debit=vat_amount,
                credit=Decimal("0.00"),
                memo=f"Input VAT ({currency})",
            )
        )

    lines.append(
        JournalLine(
            account_code=ACCT_AP[0],
            account_name=ACCT_AP[1],
            debit=Decimal("0.00"),
            credit=total,
            memo=f"Accounts Payable for {extracted.invoice_number or document.id}",
        )
    )

    total_debit, total_credit = _assert_balanced(lines)

    entry = JournalEntry(
        entry_number=f"JE-INV-{document.id:06d}",
        entry_type="INVOICE_POSTING",
        document_id=document.id,
        currency=currency,
        posting_date=p_date,
        description=(
            f"AP posting for invoice {extracted.invoice_number or document.filename} "
            f"(PO {extracted.po_number or 'N/A'})"
        ),
        lines=lines,
    )
    db.add(entry)

    # Update billed quantities on matched PO lines
    for ml in matched_lines:
        if ml.invoice_line.quantity is not None:
            ml.po_line.billed_qty = ml.po_line.billed_qty + ml.invoice_line.quantity

    document.state = "POSTED"
    db.flush()

    record_audit_event(
        db,
        correlation_id=correlation_id,
        entity_type="journal_entry",
        entity_id=entry.id,
        action="INVOICE_POSTED",
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        payload={
            "document_id": document.id,
            "entry_number": entry.entry_number,
            "currency": currency,
            "total_debit": str(total_debit),
            "total_credit": str(total_credit),
            "ppv": str(ppv),
        },
    )
    return entry


def reverse_journal_entry(
    db: Session,
    *,
    entry_id: int,
    reason: str,
    correlation_id: str,
    actor_user_id: int | None = None,
    actor_role: str = "admin",
    posting_date: date | None = None,
) -> JournalEntry:
    """Create a balanced reversing journal entry (posted entries are never edited)."""
    if not reason or not reason.strip():
        raise PostingError("A written reason is required to reverse a journal entry.")

    orig = db.scalar(select(JournalEntry).where(JournalEntry.id == entry_id))
    if orig is None:
        raise PostingError(f"Journal entry #{entry_id} not found.")

    already_reversed = db.scalar(
        select(JournalEntry).where(JournalEntry.reverses_entry_id == orig.id)
    )
    if already_reversed is not None:
        raise PostingError(
            f"Journal entry {orig.entry_number} was already reversed by "
            f"{already_reversed.entry_number}."
        )

    rev_lines = [
        JournalLine(
            account_code=ln.account_code,
            account_name=ln.account_name,
            debit=q2(ln.credit),
            credit=q2(ln.debit),
            memo=f"Reversal of {orig.entry_number}: {ln.memo or ''}".strip(),
        )
        for ln in orig.lines
    ]
    total_debit, total_credit = _assert_balanced(rev_lines)

    reversal = JournalEntry(
        entry_number=f"REV-{orig.entry_number}",
        entry_type="REVERSAL",
        document_id=orig.document_id,
        grn_id=orig.grn_id,
        reverses_entry_id=orig.id,
        currency=orig.currency,
        posting_date=posting_date or date.today(),
        description=f"Reversal of {orig.entry_number}: {reason.strip()}",
        lines=rev_lines,
    )
    db.add(reversal)
    db.flush()

    record_audit_event(
        db,
        correlation_id=correlation_id,
        entity_type="journal_entry",
        entity_id=reversal.id,
        action="JOURNAL_REVERSED",
        actor_user_id=actor_user_id,
        actor_role=actor_role,
        payload={
            "reverses_entry_id": orig.id,
            "reverses_entry_number": orig.entry_number,
            "reversal_entry_number": reversal.entry_number,
            "reason": reason.strip(),
            "total_debit": str(total_debit),
            "total_credit": str(total_credit),
        },
    )
    return reversal
