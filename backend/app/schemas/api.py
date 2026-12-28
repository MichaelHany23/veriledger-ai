"""Request and response Pydantic schemas for the /api/v1 REST endpoints."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class DiscrepancyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    code: str
    severity: str
    field_name: str | None = None
    expected_value: str | None = None
    actual_value: str | None = None
    message: str


class ExtractionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reader: str
    engine_name: str
    raw_text: str | None = None
    parsed_json: dict[str, Any] | None = None
    duration_ms: int
    created_at: datetime


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    decided_by_user_id: int | None = None
    decision: str
    reason_code: str | None = None
    reason_text: str | None = None
    created_at: datetime


class JournalLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    account_code: str
    account_name: str
    debit: Decimal
    credit: Decimal
    memo: str | None = None


class JournalEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    entry_number: str
    entry_type: str
    document_id: int | None = None
    grn_id: int | None = None
    reverses_entry_id: int | None = None
    currency: str
    posting_date: date
    description: str
    lines: list[JournalLineOut] = Field(default_factory=list)
    created_at: datetime


class IngestResponse(BaseModel):
    document_id: int | None
    correlation_id: str
    state: str
    verdict: str
    duplicate_of_document_id: int | None = None
    journal_entry_number: str | None = None
    discrepancies: list[DiscrepancyOut] = Field(default_factory=list)


class DocumentDetailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    correlation_id: str
    filename: str
    sha256: str
    file_size_bytes: int
    page_count: int
    input_type: str
    language: str
    state: str
    vendor_id: int | None = None
    po_id: int | None = None
    normalized_invoice_number: str | None = None
    invoice_date: date | None = None
    currency: str | None = None
    net_amount: Decimal | None = None
    vat_amount: Decimal | None = None
    total_amount: Decimal | None = None
    number_released: bool
    n8n_resume_url: str | None = None
    created_at: datetime
    updated_at: datetime
    extractions: list[ExtractionOut] = Field(default_factory=list)
    discrepancies: list[DiscrepancyOut] = Field(default_factory=list)
    decisions: list[DecisionOut] = Field(default_factory=list)
    journal_entries: list[JournalEntryOut] = Field(default_factory=list)


class ExceptionSummaryOut(BaseModel):
    id: int
    correlation_id: str
    filename: str
    state: str
    language: str
    input_type: str
    vendor_id: int | None = None
    po_id: int | None = None
    normalized_invoice_number: str | None = None
    invoice_date: date | None = None
    currency: str | None = None
    total_amount: Decimal | None = None
    created_at: datetime
    discrepancies: list[DiscrepancyOut] = Field(default_factory=list)


class DecideExceptionRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    reason_code: str | None = None
    reason_text: str | None = None


class DecideExceptionResponse(BaseModel):
    document_id: int
    state: str
    decision: str
    journal_entry_number: str | None = None
    n8n_resumed: bool = False


class RegisterResumeUrlRequest(BaseModel):
    resume_url: str


class MarkFailedRequest(BaseModel):
    correlation_id: str | None = None
    error_message: str


class ReleaseNumberRequest(BaseModel):
    reason: str


class ReverseEntryRequest(BaseModel):
    reason: str


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name_en: str
    name_ar: str
    tax_id: str
    country_code: str
    currency: str
    iban: str
    status: str


class VendorUpdateRequest(BaseModel):
    status: Literal["APPROVED", "PENDING", "BLOCKED"] | None = None
    iban: str | None = None


class POLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    line_number: int
    item_code: str
    description_en: str
    description_ar: str
    unit: str
    ordered_qty: Decimal
    billed_qty: Decimal
    received_qty: Decimal
    unit_price: Decimal
    vat_category: str
    line_total: Decimal


class GRNSummaryOut(BaseModel):
    id: int
    grn_number: str
    received_date: date
    notes: str | None = None


class PurchaseOrderOut(BaseModel):
    id: int
    po_number: str
    vendor_id: int
    vendor_code: str
    vendor_name_en: str
    vendor_name_ar: str
    country_code: str
    currency: str
    status: str
    issue_date: date
    expiry_date: date
    total_amount: Decimal
    lines: list[POLineOut] = Field(default_factory=list)
    goods_receipts: list[GRNSummaryOut] = Field(default_factory=list)


class LedgerResponse(BaseModel):
    entry_count: int
    all_balanced: bool
    entries: list[JournalEntryOut] = Field(default_factory=list)


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    correlation_id: str
    entity_type: str
    entity_id: str
    action: str
    actor_user_id: int | None = None
    actor_role: str
    payload: dict[str, Any] | None = None
    created_at: datetime
