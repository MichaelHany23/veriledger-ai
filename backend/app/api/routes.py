"""FastAPI /api/v1 REST endpoints for VeriLedger (قَيد)."""

from __future__ import annotations

import json
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Header,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.core.security import (
    Actor,
    create_access_token,
    get_current_user,
    get_ingest_actor,
    require_admin,
    require_service_key,
    verify_password,
)
from app.db.models import (
    AuditEvent,
    Decision,
    Document,
    ExtractionCorrection,
    JournalEntry,
    POLine,
    PurchaseOrder,
    User,
    Vendor,
)
from app.db.session import get_db
from app.schemas.api import (
    AuditEventOut,
    CorrectExtractionRequest,
    CorrectExtractionResponse,
    DecideExceptionRequest,
    DecideExceptionResponse,
    DiscrepancyOut,
    DocumentDetailOut,
    ExceptionSummaryOut,
    ExtractionCorrectionOut,
    FieldChangeOut,
    GRNSummaryOut,
    IngestResponse,
    JournalEntryOut,
    LedgerResponse,
    LoginRequest,
    LoginResponse,
    MarkFailedRequest,
    OriginalBankMismatchOut,
    POLineOut,
    PurchaseOrderOut,
    RegisterResumeUrlRequest,
    ReleaseNumberRequest,
    ReverseEntryRequest,
    UserOut,
    VendorOut,
    VendorUpdateRequest,
)
from app.schemas.invoice import ExtractedInvoice
from app.services.corrections import (
    CorrectionConflictError,
    CorrectionValidationError,
    apply_reviewer_correction,
    get_effective_extracted_invoice,
    sensitive_editors_for_document,
)
from app.services.ingest import ingest_pdf_document
from app.services.n8n_callback import (
    ResumeURLError,
    notify_n8n_decision,
    validate_resume_url,
)
from app.services.pdf_intake import PDFValidationError
from app.services.posting import (
    PostingError,
    post_approved_invoice,
    record_audit_event,
    reverse_journal_entry,
)
from app.services.rules_engine import _match_invoice_lines_to_po, normalize_iban, q2

router = APIRouter()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------


@router.post("/auth/login", response_model=LoginResponse, tags=["auth"])
def login(
    body: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    token = create_access_token(user, settings=settings)
    return LoginResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
def auth_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


# ---------------------------------------------------------------------------
# Documents & Ingestion
# ---------------------------------------------------------------------------


@router.post("/documents/ingest", response_model=IngestResponse, tags=["documents"])
async def ingest_document(
    file: UploadFile = File(...),
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-Id"),
    actor: Actor = Depends(get_ingest_actor),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> IngestResponse:
    pdf_bytes = await file.read()
    try:
        res = ingest_pdf_document(
            db,
            pdf_bytes=pdf_bytes,
            filename=file.filename or "invoice.pdf",
            actor=actor,
            correlation_id=x_correlation_id,
            settings=settings,
        )
    except PDFValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return IngestResponse(
        document_id=res.document_id,
        correlation_id=res.correlation_id,
        state=res.state,
        verdict=res.verdict,
        duplicate_of_document_id=res.duplicate_of_document_id,
        journal_entry_number=res.journal_entry_number,
        discrepancies=[
            DiscrepancyOut(
                code=d.code,
                severity=d.severity,
                field_name=d.field_name,
                expected_value=d.expected_value,
                actual_value=d.actual_value,
                message=d.message,
            )
            for d in res.discrepancies
        ],
    )


def _require_human_user(
    x_service_key: str | None = Header(default=None, alias="X-Service-Key"),
    current_user: User = Depends(get_current_user),
) -> User:
    """Strictly block X-Service-Key (even alongside a JWT) from human correction endpoints."""
    if x_service_key is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Service key is not permitted on reviewer correction endpoints.",
        )
    return current_user


def _serialize_correction(corr: ExtractionCorrection) -> ExtractionCorrectionOut:
    orig_bm = (
        OriginalBankMismatchOut(**corr.original_bank_mismatch_json)
        if corr.original_bank_mismatch_json
        else None
    )
    return ExtractionCorrectionOut(
        id=corr.id,
        document_id=corr.document_id,
        corrected_by_user_id=corr.corrected_by_user_id,
        corrected_by_email=corr.corrected_by_user.email if corr.corrected_by_user else None,
        original_json=corr.original_json,
        corrected_json=corr.corrected_json,
        changes=[FieldChangeOut(**c) for c in (corr.changes_json or [])],
        sensitive_fields_changed=list(corr.sensitive_fields_changed or []),
        had_original_bank_mismatch=corr.had_original_bank_mismatch,
        original_bank_mismatch=orig_bm,
        created_at=corr.created_at,
    )


@router.get("/documents/{doc_id}", response_model=DocumentDetailOut, tags=["documents"])
def get_document(
    doc_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetailOut:
    doc = db.scalar(
        select(Document)
        .where(Document.id == doc_id)
        .options(
            selectinload(Document.extractions),
            selectinload(Document.discrepancies),
            selectinload(Document.decisions),
            selectinload(Document.corrections).selectinload(
                ExtractionCorrection.corrected_by_user
            ),
        )
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    entries = db.scalars(
        select(JournalEntry)
        .where(JournalEntry.document_id == doc.id)
        .options(selectinload(JournalEntry.lines))
        .order_by(JournalEntry.id)
    ).all()

    effective, orig_json, has_corr = get_effective_extracted_invoice(doc)
    serialized_corrections = [_serialize_correction(c) for c in doc.corrections]
    sensitive_fields: list[str] = []
    orig_bm: OriginalBankMismatchOut | None = None
    if has_corr:
        latest = doc.corrections[-1]
        first = doc.corrections[0]
        sensitive_fields = list(latest.sensitive_fields_changed or [])
        if first.had_original_bank_mismatch and first.original_bank_mismatch_json:
            orig_bm = OriginalBankMismatchOut(**first.original_bank_mismatch_json)
    else:
        bank_disc = next((d for d in doc.discrepancies if d.code == "BANK_CHANGED"), None)
        if bank_disc is not None:
            orig_bm = OriginalBankMismatchOut(
                field_name=bank_disc.field_name or "iban",
                expected_value=bank_disc.expected_value,
                actual_value=bank_disc.actual_value,
                message=bank_disc.message,
            )

    return DocumentDetailOut(
        id=doc.id,
        correlation_id=doc.correlation_id,
        filename=doc.filename,
        sha256=doc.sha256,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        input_type=doc.input_type,
        language=doc.language,
        state=doc.state,
        vendor_id=doc.vendor_id,
        po_id=doc.po_id,
        normalized_invoice_number=doc.normalized_invoice_number,
        invoice_date=doc.invoice_date,
        currency=doc.currency,
        net_amount=doc.net_amount,
        vat_amount=doc.vat_amount,
        total_amount=doc.total_amount,
        number_released=doc.number_released,
        n8n_resume_url=doc.n8n_resume_url,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        extractions=list(doc.extractions),
        discrepancies=list(doc.discrepancies),
        decisions=list(doc.decisions),
        journal_entries=[JournalEntryOut.model_validate(e) for e in entries],
        effective_extraction=(
            effective.model_dump(mode="json") if effective is not None else orig_json
        ),
        corrections=serialized_corrections,
        sensitive_fields_changed=sensitive_fields,
        original_bank_mismatch=orig_bm,
    )


@router.get("/documents/{doc_id}/file", tags=["documents"])
def get_document_file(
    doc_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    doc = db.scalar(select(Document).where(Document.id == doc_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF file not found on disk."
        )
    return FileResponse(path=path, media_type="application/pdf", filename=doc.filename)


@router.post("/documents/{doc_id}/release-number", tags=["documents"])
def release_rejected_invoice_number(
    doc_id: int,
    body: ReleaseNumberRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Admin-only: release a rejected invoice's number so a corrected resubmission can pass."""
    if not body.reason or not body.reason.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A written reason is required to release an invoice number.",
        )

    doc = db.scalar(select(Document).where(Document.id == doc_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.state != "REJECTED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only REJECTED invoices can have their number released (current: {doc.state}).",
        )

    doc.number_released = True
    db.add(
        Decision(
            document_id=doc.id,
            decided_by_user_id=admin_user.id,
            decision="RELEASED_NUMBER",
            reason_code="ADMIN_RELEASE",
            reason_text=body.reason.strip(),
        )
    )
    record_audit_event(
        db,
        correlation_id=doc.correlation_id,
        entity_type="document",
        entity_id=doc.id,
        action="INVOICE_NUMBER_RELEASED",
        actor_user_id=admin_user.id,
        actor_role=admin_user.role,
        payload={
            "normalized_invoice_number": doc.normalized_invoice_number,
            "reason": body.reason.strip(),
        },
    )
    db.commit()
    return {
        "document_id": doc.id,
        "number_released": doc.number_released,
        "normalized_invoice_number": doc.normalized_invoice_number,
    }


@router.post("/documents/{doc_id}/resume-url", tags=["documents"])
def register_n8n_resume_url(
    doc_id: int,
    body: RegisterResumeUrlRequest,
    actor: Actor = Depends(require_service_key),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    """n8n service-key only: register a Wait-node resumeUrl on a document awaiting review."""
    try:
        clean_url = validate_resume_url(body.resume_url, settings=settings)
    except ResumeURLError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    doc = db.scalar(select(Document).where(Document.id == doc_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    doc.n8n_resume_url = clean_url
    record_audit_event(
        db,
        correlation_id=doc.correlation_id,
        entity_type="document",
        entity_id=doc.id,
        action="N8N_RESUME_URL_REGISTERED",
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        payload={"resume_url": clean_url},
    )
    db.commit()
    return {"document_id": doc.id, "n8n_resume_url": doc.n8n_resume_url}


@router.post("/documents/{doc_id}/mark-failed", tags=["documents"])
def mark_document_failed(
    doc_id: int,
    body: MarkFailedRequest,
    actor: Actor = Depends(require_service_key),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """n8n Error workflow callback: mark a document FAILED and log correlation ID."""
    doc = db.scalar(select(Document).where(Document.id == doc_id))
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.state == "POSTED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot mark an already POSTED document as FAILED.",
        )

    doc.state = "FAILED"
    record_audit_event(
        db,
        correlation_id=body.correlation_id or doc.correlation_id,
        entity_type="document",
        entity_id=doc.id,
        action="N8N_WORKFLOW_FAILED",
        actor_user_id=actor.user_id,
        actor_role=actor.role,
        payload={"error_message": body.error_message[:500]},
    )
    db.commit()
    return {"document_id": doc.id, "state": doc.state, "correlation_id": doc.correlation_id}


# ---------------------------------------------------------------------------
# Exception Review Queue & Human Decisions
# ---------------------------------------------------------------------------


@router.get("/exceptions", response_model=list[ExceptionSummaryOut], tags=["exceptions"])
def list_exceptions(
    state: str = Query(default="EXCEPTION_REVIEW"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExceptionSummaryOut]:
    stmt = (
        select(Document)
        .options(selectinload(Document.discrepancies))
        .order_by(desc(Document.created_at), desc(Document.id))
    )
    if state.upper() != "ALL":
        stmt = stmt.where(Document.state == state)

    docs = db.scalars(stmt).all()
    return [
        ExceptionSummaryOut(
            id=d.id,
            correlation_id=d.correlation_id,
            filename=d.filename,
            state=d.state,
            language=d.language,
            input_type=d.input_type,
            vendor_id=d.vendor_id,
            po_id=d.po_id,
            normalized_invoice_number=d.normalized_invoice_number,
            invoice_date=d.invoice_date,
            currency=d.currency,
            total_amount=d.total_amount,
            created_at=d.created_at,
            discrepancies=[DiscrepancyOut.model_validate(x) for x in d.discrepancies],
        )
        for d in docs
    ]


@router.post(
    "/exceptions/{doc_id}/correct",
    response_model=CorrectExtractionResponse,
    tags=["exceptions"],
)
def correct_exception_extraction(
    doc_id: int,
    body: CorrectExtractionRequest,
    current_user: User = Depends(_require_human_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CorrectExtractionResponse:
    """Human reviewer/admin correction: saves edit, reruns all rules, never auto-approves."""
    doc = db.scalar(
        select(Document)
        .where(Document.id == doc_id)
        .options(
            selectinload(Document.extractions),
            selectinload(Document.discrepancies),
            selectinload(Document.corrections),
        )
        .with_for_update()
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    corrected = ExtractedInvoice.model_validate(body.model_dump())
    try:
        correction, rerun_verdict, discrepancies = apply_reviewer_correction(
            db,
            doc=doc,
            corrected=corrected,
            user=current_user,
            settings=settings,
        )
    except CorrectionConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except CorrectionValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    db.commit()
    if doc.state == "REJECTED_DUPLICATE":
        notify_n8n_decision(
            db,
            doc=doc,
            decision="REJECTED_DUPLICATE",
            reason_code="DUP_NUMBER",
            reason_text="Duplicate invoice detected after reviewer correction.",
            decided_by_email=current_user.email,
            journal_entry_number=None,
            settings=settings,
        )
    orig_bm = (
        OriginalBankMismatchOut(**correction.original_bank_mismatch_json)
        if correction.original_bank_mismatch_json
        else None
    )
    return CorrectExtractionResponse(
        document_id=doc.id,
        correction_id=correction.id,
        state=doc.state,
        rerun_verdict=rerun_verdict,
        changes=[FieldChangeOut(**c) for c in correction.changes_json],
        sensitive_fields_changed=list(correction.sensitive_fields_changed),
        had_original_bank_mismatch=correction.had_original_bank_mismatch,
        original_bank_mismatch=orig_bm,
        effective_extraction=correction.corrected_json,
        discrepancies=[
            DiscrepancyOut(
                code=d.code,
                severity=d.severity,
                field_name=d.field_name,
                expected_value=d.expected_value,
                actual_value=d.actual_value,
                message=d.message,
            )
            for d in discrepancies
        ],
    )


@router.get("/corrections/export", tags=["exceptions"])
def export_corrections(
    export_format: Literal["jsonl", "json"] = Query(default="jsonl", alias="format"),
    all_versions: bool = Query(default=False),
    _: User = Depends(_require_human_user),
    db: Session = Depends(get_db),
) -> Response:
    """Export reviewer corrections as labelled data (JSONL or JSON) for later evaluation."""
    rows = db.scalars(
        select(ExtractionCorrection)
        .options(
            selectinload(ExtractionCorrection.document).selectinload(Document.extractions),
            selectinload(ExtractionCorrection.corrected_by_user),
        )
        .order_by(ExtractionCorrection.document_id, ExtractionCorrection.id)
    ).all()

    if not all_versions:
        latest_by_doc: dict[int, ExtractionCorrection] = {}
        for corr in rows:
            latest_by_doc[corr.document_id] = corr
        selected = list(latest_by_doc.values())
    else:
        selected = list(rows)

    records: list[dict[str, object]] = []
    for corr in selected:
        doc = corr.document
        ra = next((e for e in doc.extractions if e.reader == "READER_A"), None) if doc else None
        records.append(
            {
                "document_id": corr.document_id,
                "correction_id": corr.id,
                "filename": doc.filename if doc else None,
                "sha256": doc.sha256 if doc else None,
                "input_type": doc.input_type if doc else None,
                "language": doc.language if doc else None,
                "document_state": doc.state if doc else None,
                "reader_a_engine": ra.engine_name if ra else None,
                "original_extraction": corr.original_json,
                "corrected_extraction": corr.corrected_json,
                "field_changes": corr.changes_json,
                "sensitive_fields_changed": corr.sensitive_fields_changed,
                "had_original_bank_mismatch": corr.had_original_bank_mismatch,
                "original_bank_mismatch": corr.original_bank_mismatch_json,
                "corrected_by_user_id": corr.corrected_by_user_id,
                "corrected_by_email": (
                    corr.corrected_by_user.email if corr.corrected_by_user else None
                ),
                "corrected_at": corr.created_at.isoformat(),
            }
        )

    if export_format == "json":
        return Response(
            content=json.dumps(records, ensure_ascii=False, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="veriledger_corrections.json"'},
        )
    ndjson = "\n".join(json.dumps(r, ensure_ascii=False) for r in records)
    if ndjson:
        ndjson += "\n"
    return Response(
        content=ndjson,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="veriledger_corrections.jsonl"'},
    )


@router.post(
    "/exceptions/{doc_id}/decide",
    response_model=DecideExceptionResponse,
    tags=["exceptions"],
)
def decide_exception(
    doc_id: int,
    body: DecideExceptionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DecideExceptionResponse:
    """Human reviewer/admin approval or rejection of an EXCEPTION_REVIEW document."""
    doc = db.scalar(
        select(Document)
        .where(Document.id == doc_id)
        .options(
            selectinload(Document.extractions),
            selectinload(Document.corrections),
        )
        .with_for_update()
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.state != "EXCEPTION_REVIEW":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document #{doc.id} is in state '{doc.state}', not EXCEPTION_REVIEW.",
        )

    if body.decision == "APPROVED":
        if current_user.id in sensitive_editors_for_document(doc):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Four-eyes control: a different user must approve this invoice because "
                    "you edited a sensitive field (IBAN, tax ID, or total)."
                ),
            )
        if not body.reason_text or not body.reason_text.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approving an exception requires a written reason.",
            )

        extracted, _, _ = get_effective_extracted_invoice(doc)
        if extracted is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot approve & post document with no structured extraction data.",
            )

        matched_lines = []
        if doc.po_id is not None and extracted.lines:
            locked_po_lines = list(
                db.scalars(
                    select(POLine)
                    .where(POLine.po_id == doc.po_id)
                    .options(selectinload(POLine.grn_lines))
                    .order_by(POLine.line_number)
                    .with_for_update()
                ).all()
            )
            matched_lines, _ = _match_invoice_lines_to_po(extracted.lines, locked_po_lines)

        doc.state = "APPROVED"
        db.add(
            Decision(
                document_id=doc.id,
                decided_by_user_id=current_user.id,
                decision="APPROVED",
                reason_code=body.reason_code or "MANUAL_OVERRIDE",
                reason_text=body.reason_text.strip(),
            )
        )
        record_audit_event(
            db,
            correlation_id=doc.correlation_id,
            entity_type="document",
            entity_id=doc.id,
            action="EXCEPTION_APPROVED",
            actor_user_id=current_user.id,
            actor_role=current_user.role,
            payload={
                "reason_code": body.reason_code or "MANUAL_OVERRIDE",
                "reason_text": body.reason_text.strip(),
            },
        )
        try:
            je = post_approved_invoice(
                db,
                document=doc,
                extracted=extracted,
                matched_lines=matched_lines,
                correlation_id=doc.correlation_id,
                actor_user_id=current_user.id,
                actor_role=current_user.role,
            )
        except PostingError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        db.commit()
        resumed = notify_n8n_decision(
            db,
            doc=doc,
            decision="APPROVED",
            reason_code=body.reason_code or "MANUAL_OVERRIDE",
            reason_text=body.reason_text.strip(),
            decided_by_email=current_user.email,
            journal_entry_number=je.entry_number,
            settings=settings,
        )
        return DecideExceptionResponse(
            document_id=doc.id,
            state=doc.state,
            decision="APPROVED",
            journal_entry_number=je.entry_number,
            n8n_resumed=resumed,
        )

    # REJECTED path
    if not body.reason_code or not body.reason_code.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rejecting an invoice requires a reason_code.",
        )

    doc.state = "REJECTED"
    db.add(
        Decision(
            document_id=doc.id,
            decided_by_user_id=current_user.id,
            decision="REJECTED",
            reason_code=body.reason_code.strip(),
            reason_text=(body.reason_text or "").strip() or None,
        )
    )
    record_audit_event(
        db,
        correlation_id=doc.correlation_id,
        entity_type="document",
        entity_id=doc.id,
        action="EXCEPTION_REJECTED",
        actor_user_id=current_user.id,
        actor_role=current_user.role,
        payload={
            "reason_code": body.reason_code.strip(),
            "reason_text": (body.reason_text or "").strip() or None,
        },
    )
    db.commit()
    resumed = notify_n8n_decision(
        db,
        doc=doc,
        decision="REJECTED",
        reason_code=body.reason_code.strip(),
        reason_text=(body.reason_text or "").strip() or None,
        decided_by_email=current_user.email,
        journal_entry_number=None,
        settings=settings,
    )
    return DecideExceptionResponse(
        document_id=doc.id,
        state=doc.state,
        decision="REJECTED",
        journal_entry_number=None,
        n8n_resumed=resumed,
    )


# ---------------------------------------------------------------------------
# Ledger, PO/GRN Lookup & Reversals
# ---------------------------------------------------------------------------


@router.get("/ledger", response_model=LedgerResponse, tags=["ledger"])
def list_ledger(
    entry_type: str | None = Query(default=None),
    document_id: int | None = Query(default=None),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LedgerResponse:
    stmt = (
        select(JournalEntry)
        .options(selectinload(JournalEntry.lines))
        .order_by(desc(JournalEntry.id))
    )
    if entry_type:
        stmt = stmt.where(JournalEntry.entry_type == entry_type)
    if document_id is not None:
        stmt = stmt.where(JournalEntry.document_id == document_id)

    entries = db.scalars(stmt).all()
    all_balanced = True
    for e in entries:
        dr = sum((q2(ln.debit) for ln in e.lines), Decimal("0.00"))
        cr = sum((q2(ln.credit) for ln in e.lines), Decimal("0.00"))
        if dr != cr or dr <= Decimal("0.00"):
            all_balanced = False
            break

    return LedgerResponse(
        entry_count=len(entries),
        all_balanced=all_balanced,
        entries=[JournalEntryOut.model_validate(e) for e in entries],
    )


@router.post("/ledger/{entry_id}/reverse", response_model=JournalEntryOut, tags=["ledger"])
def reverse_ledger_entry(
    entry_id: int,
    body: ReverseEntryRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> JournalEntryOut:
    try:
        rev = reverse_journal_entry(
            db,
            entry_id=entry_id,
            reason=body.reason,
            correlation_id=str(uuid.uuid4()),
            actor_user_id=admin_user.id,
            actor_role=admin_user.role,
        )
    except PostingError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    db.commit()
    db.refresh(rev)
    return JournalEntryOut.model_validate(rev)


@router.get("/purchase-orders", response_model=list[PurchaseOrderOut], tags=["ledger"])
def list_purchase_orders(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[PurchaseOrderOut]:
    pos = db.scalars(
        select(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.vendor),
            selectinload(PurchaseOrder.lines).selectinload(POLine.grn_lines),
            selectinload(PurchaseOrder.goods_receipts),
        )
        .order_by(PurchaseOrder.po_number)
    ).all()
    result: list[PurchaseOrderOut] = []
    for po in pos:
        line_outs = [
            POLineOut(
                id=pl.id,
                line_number=pl.line_number,
                item_code=pl.item_code,
                description_en=pl.description_en,
                description_ar=pl.description_ar,
                unit=pl.unit,
                ordered_qty=pl.ordered_qty,
                billed_qty=pl.billed_qty,
                received_qty=sum((gl.received_qty for gl in pl.grn_lines), Decimal(0)),
                unit_price=pl.unit_price,
                vat_category=pl.vat_category,
                line_total=pl.line_total,
            )
            for pl in sorted(po.lines, key=lambda x: x.line_number)
        ]
        grn_outs = [
            GRNSummaryOut(
                id=g.id,
                grn_number=g.grn_number,
                received_date=g.received_date,
                notes=g.notes,
            )
            for g in po.goods_receipts
        ]
        result.append(
            PurchaseOrderOut(
                id=po.id,
                po_number=po.po_number,
                vendor_id=po.vendor_id,
                vendor_code=po.vendor.code,
                vendor_name_en=po.vendor.name_en,
                vendor_name_ar=po.vendor.name_ar,
                country_code=po.country_code,
                currency=po.currency,
                status=po.status,
                issue_date=po.issue_date,
                expiry_date=po.expiry_date,
                total_amount=po.total_amount,
                lines=line_outs,
                goods_receipts=grn_outs,
            )
        )
    return result


# ---------------------------------------------------------------------------
# Vendors (Admin-only writes; Reviewers read-only)
# ---------------------------------------------------------------------------


@router.get("/vendors", response_model=list[VendorOut], tags=["vendors"])
def list_vendors(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VendorOut]:
    vendors = db.scalars(select(Vendor).order_by(Vendor.code)).all()
    return [VendorOut.model_validate(v) for v in vendors]


@router.patch("/vendors/{vendor_id}", response_model=VendorOut, tags=["vendors"])
def update_vendor(
    vendor_id: int,
    body: VendorUpdateRequest,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> VendorOut:
    vendor = db.scalar(select(Vendor).where(Vendor.id == vendor_id))
    if vendor is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vendor not found.")

    changes: dict[str, object] = {}
    if body.status is not None and body.status != vendor.status:
        changes["status"] = {"old": vendor.status, "new": body.status}
        vendor.status = body.status
    if body.iban is not None:
        new_iban = normalize_iban(body.iban)
        if new_iban and new_iban != vendor.iban:
            changes["iban"] = {"old": vendor.iban, "new": new_iban}
            vendor.iban = new_iban

    if changes:
        record_audit_event(
            db,
            correlation_id=str(uuid.uuid4()),
            entity_type="vendor",
            entity_id=vendor.id,
            action="VENDOR_UPDATED",
            actor_user_id=admin_user.id,
            actor_role=admin_user.role,
            payload=changes,
        )
        db.commit()
        db.refresh(vendor)
    return VendorOut.model_validate(vendor)


# ---------------------------------------------------------------------------
# Audit Log (Append-Only)
# ---------------------------------------------------------------------------


@router.get("/audit", response_model=list[AuditEventOut], tags=["audit"])
def list_audit_events(
    correlation_id: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditEventOut]:
    stmt = select(AuditEvent).order_by(desc(AuditEvent.id)).limit(limit)
    if correlation_id:
        stmt = stmt.where(AuditEvent.correlation_id == correlation_id)
    if entity_id:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    events = db.scalars(stmt).all()
    return [AuditEventOut.model_validate(e) for e in events]
