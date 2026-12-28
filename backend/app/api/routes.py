"""FastAPI /api/v1 REST endpoints for VeriLedger (قَيد)."""

from __future__ import annotations

import uuid
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile, status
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
    JournalEntry,
    POLine,
    PurchaseOrder,
    User,
    Vendor,
)
from app.db.session import get_db
from app.schemas.api import (
    AuditEventOut,
    DecideExceptionRequest,
    DecideExceptionResponse,
    DiscrepancyOut,
    DocumentDetailOut,
    ExceptionSummaryOut,
    GRNSummaryOut,
    IngestResponse,
    JournalEntryOut,
    LedgerResponse,
    LoginRequest,
    LoginResponse,
    MarkFailedRequest,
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

    out = DocumentDetailOut.model_validate(doc)
    out.journal_entries = [JournalEntryOut.model_validate(e) for e in entries]
    return out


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
        select(Document).where(Document.id == doc_id).options(selectinload(Document.extractions))
    )
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    if doc.state != "EXCEPTION_REVIEW":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document #{doc.id} is in state '{doc.state}', not EXCEPTION_REVIEW.",
        )

    if body.decision == "APPROVED":
        if not body.reason_text or not body.reason_text.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Approving an exception requires a written reason.",
            )

        reader_a_ext = next((e for e in doc.extractions if e.reader == "READER_A"), None)
        if reader_a_ext is None or not reader_a_ext.parsed_json:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot approve & post document with no structured extraction data.",
            )
        extracted = ExtractedInvoice.model_validate(reader_a_ext.parsed_json)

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
