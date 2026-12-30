"""End-to-end invoice ingestion orchestrator.

Pipeline:
    upload -> fingerprint -> read (two readers) -> validate -> 3-way match
    -> verdict -> auto-post or queue for review

Fail-closed: any unhandled exception marks the document FAILED and never auto-approves.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import Actor
from app.db.models import Decision, Discrepancy, Document, Extraction
from app.services.pdf_intake import validate_and_fingerprint_pdf
from app.services.posting import post_approved_invoice, record_audit_event
from app.services.readers import run_dual_readers
from app.services.rules_engine import DiscrepancyItem, evaluate_invoice, q2


def _safe_filename(filename: str) -> str:
    base = Path(filename or "invoice.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:180] or "invoice.pdf"


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


@dataclass
class IngestResult:
    document_id: int | None
    correlation_id: str
    state: str
    verdict: str
    duplicate_of_document_id: int | None = None
    journal_entry_number: str | None = None
    discrepancies: list[DiscrepancyItem] = field(default_factory=list)


def ingest_pdf_document(
    db: Session,
    *,
    pdf_bytes: bytes,
    filename: str,
    actor: Actor,
    correlation_id: str | None = None,
    settings: Settings | None = None,
) -> IngestResult:
    """Validate, persist, extract, evaluate, and auto-post/queue a PDF invoice."""
    cfg = settings or get_settings()
    corr_id = (correlation_id or "").strip() or str(uuid.uuid4())

    # 1. Validate format, size, pages, and compute SHA-256 fingerprint
    fp = validate_and_fingerprint_pdf(
        pdf_bytes,
        max_size_mb=cfg.max_pdf_size_mb,
        max_pages=cfg.max_pdf_pages,
    )

    # 2. Fast-path DUP_FILE check before inserting (documents.sha256 is UNIQUE)
    existing_file = db.scalar(select(Document).where(Document.sha256 == fp.sha256))
    if existing_file is not None:
        dup_item = DiscrepancyItem(
            code="DUP_FILE",
            severity="REJECT",
            field_name="sha256",
            expected_value="unique file hash",
            actual_value=fp.sha256[:16],
            message=(
                f"Exact file duplicate of document #{existing_file.id} ({existing_file.filename})."
            ),
        )
        record_audit_event(
            db,
            correlation_id=corr_id,
            entity_type="document",
            entity_id=existing_file.id,
            action="DUPLICATE_FILE_REJECTED",
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            payload={
                "uploaded_filename": filename,
                "existing_document_id": existing_file.id,
                "sha256": fp.sha256,
            },
        )
        db.commit()
        return IngestResult(
            document_id=existing_file.id,
            correlation_id=corr_id,
            state="REJECTED_DUPLICATE",
            verdict="REJECTED_DUPLICATE",
            duplicate_of_document_id=existing_file.id,
            discrepancies=[dup_item],
        )

    # 3. Persist file to upload_dir and insert Document in RECEIVED state
    upload_root = Path(cfg.upload_dir)
    upload_root.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_filename(filename)
    stored_path = upload_root / f"{corr_id}_{safe_name}"
    stored_path.write_bytes(pdf_bytes)

    doc = Document(
        correlation_id=corr_id,
        filename=filename or safe_name,
        file_path=str(stored_path),
        sha256=fp.sha256,
        file_size_bytes=fp.file_size_bytes,
        page_count=fp.page_count,
        input_type=fp.input_type,
        language=fp.language,
        state="RECEIVED",
    )
    db.add(doc)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing_race = db.scalar(select(Document).where(Document.sha256 == fp.sha256))
        dup_item = DiscrepancyItem(
            code="DUP_FILE",
            severity="REJECT",
            field_name="sha256",
            message="Concurrent duplicate file rejected by database uniqueness constraint.",
        )
        return IngestResult(
            document_id=existing_race.id if existing_race else None,
            correlation_id=corr_id,
            state="REJECTED_DUPLICATE",
            verdict="REJECTED_DUPLICATE",
            duplicate_of_document_id=existing_race.id if existing_race else None,
            discrepancies=[dup_item],
        )

    # 4. Dual-reader extraction -> 14 deterministic rules -> verdict -> auto-post or review
    try:
        reader_a, reader_b, agreement = run_dual_readers(pdf_bytes, fp.input_type)

        db.add(
            Extraction(
                document_id=doc.id,
                reader="READER_A",
                engine_name=reader_a.engine_name,
                raw_text=reader_a.raw_text,
                parsed_json=(
                    reader_a.parsed.model_dump(mode="json") if reader_a.parsed is not None else None
                ),
                duration_ms=reader_a.duration_ms,
            )
        )
        db.add(
            Extraction(
                document_id=doc.id,
                reader="READER_B",
                engine_name=reader_b.engine_name,
                raw_text=reader_b.raw_text,
                parsed_json=None,
                duration_ms=reader_b.duration_ms,
            )
        )
        doc.state = "EXTRACTED"

        eval_res = evaluate_invoice(
            db,
            sha256=fp.sha256,
            extracted=reader_a.parsed,
            agreement=agreement,
            current_document_id=doc.id,
            settings=cfg,
        )

        # Populate document header fields
        doc.vendor_id = eval_res.vendor.id if eval_res.vendor else None
        doc.po_id = eval_res.purchase_order.id if eval_res.purchase_order else None
        doc.normalized_invoice_number = eval_res.normalized_invoice_number
        if reader_a.parsed is not None:
            doc.invoice_date = _parse_date(reader_a.parsed.invoice_date)
            doc.currency = reader_a.parsed.currency
            doc.net_amount = q2(reader_a.parsed.net) if reader_a.parsed.net is not None else None
            doc.vat_amount = (
                q2(reader_a.parsed.vat_amount) if reader_a.parsed.vat_amount is not None else None
            )
            doc.total_amount = (
                q2(reader_a.parsed.total) if reader_a.parsed.total is not None else None
            )

        for item in eval_res.discrepancies:
            db.add(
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

        doc.state = eval_res.verdict
        if eval_res.verdict in ("AUTO_APPROVED", "REJECTED_DUPLICATE"):
            db.add(
                Decision(
                    document_id=doc.id,
                    decided_by_user_id=None,
                    decision=eval_res.verdict,
                    reason_code=eval_res.verdict,
                    reason_text="Automated deterministic verdict",
                )
            )

        record_audit_event(
            db,
            correlation_id=corr_id,
            entity_type="document",
            entity_id=doc.id,
            action="DOCUMENT_INGESTED",
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            payload={
                "filename": doc.filename,
                "input_type": doc.input_type,
                "language": doc.language,
                "reader_a_engine": reader_a.engine_name,
                "reader_b_engine": reader_b.engine_name,
                "verdict": eval_res.verdict,
                "discrepancy_codes": [d.code for d in eval_res.discrepancies],
            },
        )

        journal_entry_number: str | None = None
        if eval_res.verdict == "AUTO_APPROVED" and reader_a.parsed is not None:
            je = post_approved_invoice(
                db,
                document=doc,
                extracted=reader_a.parsed,
                matched_lines=eval_res.matched_lines,
                correlation_id=corr_id,
                actor_user_id=actor.user_id,
                actor_role=actor.role,
            )
            journal_entry_number = je.entry_number

        db.commit()
        return IngestResult(
            document_id=doc.id,
            correlation_id=corr_id,
            state=doc.state,
            verdict=eval_res.verdict,
            journal_entry_number=journal_entry_number,
            discrepancies=eval_res.discrepancies,
        )

    except IntegrityError:
        # Race condition on active (vendor_id, normalized_invoice_number) unique index
        db.rollback()
        dup_item = DiscrepancyItem(
            code="DUP_NUMBER",
            severity="REJECT",
            field_name="invoice_number",
            message="Concurrent duplicate invoice number rejected by database constraint.",
        )
        return IngestResult(
            document_id=None,
            correlation_id=corr_id,
            state="REJECTED_DUPLICATE",
            verdict="REJECTED_DUPLICATE",
            discrepancies=[dup_item],
        )

    except Exception as exc:
        # Fail closed: mark FAILED, log audit event, never approve
        db.rollback()
        failed_doc = Document(
            correlation_id=corr_id,
            filename=filename or safe_name,
            file_path=str(stored_path),
            sha256=fp.sha256,
            file_size_bytes=fp.file_size_bytes,
            page_count=fp.page_count,
            input_type=fp.input_type,
            language=fp.language,
            state="FAILED",
        )
        db.add(failed_doc)
        db.flush()
        record_audit_event(
            db,
            correlation_id=corr_id,
            entity_type="document",
            entity_id=failed_doc.id,
            action="INGEST_FAILED",
            actor_user_id=actor.user_id,
            actor_role=actor.role,
            payload={"error": str(exc)},
        )
        db.commit()
        return IngestResult(
            document_id=failed_doc.id,
            correlation_id=corr_id,
            state="FAILED",
            verdict="FAILED",
        )
