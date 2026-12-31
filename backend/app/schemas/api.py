"""Request and response Pydantic schemas for the /api/v1 REST endpoints."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class FieldChangeOut(BaseModel):
    field: str
    old: Any = None
    new: Any = None


class OriginalBankMismatchOut(BaseModel):
    field_name: str = "iban"
    expected_value: str | None = None
    actual_value: str | None = None
    message: str


class ExtractionCorrectionOut(BaseModel):
    id: int
    document_id: int
    corrected_by_user_id: int
    corrected_by_email: str | None = None
    original_json: dict[str, Any] | None = None
    corrected_json: dict[str, Any]
    changes: list[FieldChangeOut] = Field(default_factory=list)
    sensitive_fields_changed: list[str] = Field(default_factory=list)
    had_original_bank_mismatch: bool = False
    original_bank_mismatch: OriginalBankMismatchOut | None = None
    created_at: datetime


def _validate_finite_numeric(value: Any) -> Any:
    if value is None or value == "":
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Numeric values must be finite.")
        return value
    s = str(value).strip().replace(",", "").replace(" ", "").replace("%", "")
    if not s:
        return None
    try:
        parsed = Decimal(s)
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric value.") from exc
    if not parsed.is_finite():
        raise ValueError("Numeric values must be finite.")
    return value


class CorrectedLineIn(BaseModel):
    item_code: str | None = None
    description: str | None = None
    quantity: Decimal | str | float | None = None
    unit: str | None = None
    unit_price: Decimal | str | float | None = None
    line_total: Decimal | str | float | None = None
    vat_category: str | None = None

    @field_validator("quantity", "unit_price", "line_total", mode="before")
    @classmethod
    def _check_finite_line(cls, v: Any) -> Any:
        return _validate_finite_numeric(v)


class CorrectExtractionRequest(BaseModel):
    supplier_name: str | None = None
    supplier_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    po_number: str | None = None
    iban: str | None = None
    net: Decimal | str | float | None = None
    vat_rate: Decimal | str | float | None = None
    vat_amount: Decimal | str | float | None = None
    total: Decimal | str | float | None = None
    lines: list[CorrectedLineIn] = Field(default_factory=list)

    @field_validator("net", "vat_rate", "vat_amount", "total", mode="before")
    @classmethod
    def _check_finite_header(cls, v: Any) -> Any:
        return _validate_finite_numeric(v)


class CorrectExtractionResponse(BaseModel):
    document_id: int
    correction_id: int
    state: str
    rerun_verdict: str
    changes: list[FieldChangeOut] = Field(default_factory=list)
    sensitive_fields_changed: list[str] = Field(default_factory=list)
    had_original_bank_mismatch: bool = False
    original_bank_mismatch: OriginalBankMismatchOut | None = None
    effective_extraction: dict[str, Any]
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
    effective_extraction: dict[str, Any] | None = None
    corrections: list[ExtractionCorrectionOut] = Field(default_factory=list)
    sensitive_fields_changed: list[str] = Field(default_factory=list)
    original_bank_mismatch: OriginalBankMismatchOut | None = None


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
