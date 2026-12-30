"""SQLAlchemy 2.0 ORM models for all 13 VeriLedger (قَيد) tables."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    __table_args__ = (
        CheckConstraint("role IN ('reviewer', 'admin')", name="ck_users_role"),
    )


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(255), nullable=False)
    name_ar: Mapped[str] = mapped_column(String(255), nullable=False)
    tax_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    iban: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="APPROVED")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    purchase_orders: Mapped[list[PurchaseOrder]] = relationship(back_populates="vendor")

    __table_args__ = (
        CheckConstraint("country_code IN ('EG', 'SA', 'AE')", name="ck_vendors_country"),
        CheckConstraint("currency IN ('EGP', 'SAR', 'AED')", name="ck_vendors_currency"),
        CheckConstraint(
            "status IN ('APPROVED', 'PENDING', 'BLOCKED')", name="ck_vendors_status"
        ),
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    po_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"), nullable=False, index=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="OPEN")
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    vendor: Mapped[Vendor] = relationship(back_populates="purchase_orders")
    lines: Mapped[list[POLine]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )
    goods_receipts: Mapped[list[GoodsReceipt]] = relationship(back_populates="purchase_order")

    __table_args__ = (
        CheckConstraint("status IN ('OPEN', 'CLOSED', 'EXPIRED')", name="ck_po_status"),
        CheckConstraint("total_amount >= 0", name="ck_po_total_nonneg"),
    )


class POLine(Base):
    __tablename__ = "po_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    po_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    item_code: Mapped[str] = mapped_column(String(64), nullable=False)
    description_en: Mapped[str] = mapped_column(String(255), nullable=False)
    description_ar: Mapped[str] = mapped_column(String(255), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False, default="EA")
    ordered_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    billed_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0.000")
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    vat_category: Mapped[str] = mapped_column(String(16), nullable=False, default="STANDARD")
    line_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    grn_lines: Mapped[list[GRNLine]] = relationship(back_populates="po_line")

    __table_args__ = (
        UniqueConstraint("po_id", "line_number", name="uq_po_lines_po_line_number"),
        CheckConstraint("ordered_qty > 0", name="ck_po_lines_ordered_pos"),
        CheckConstraint("billed_qty >= 0", name="ck_po_lines_billed_nonneg"),
        CheckConstraint("unit_price >= 0", name="ck_po_lines_price_nonneg"),
        CheckConstraint("vat_category IN ('STANDARD', 'EXEMPT')", name="ck_po_lines_vat_cat"),
    )


class GoodsReceipt(Base):
    __tablename__ = "goods_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grn_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    po_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id"), nullable=False, index=True
    )
    received_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="goods_receipts")
    lines: Mapped[list[GRNLine]] = relationship(
        back_populates="goods_receipt", cascade="all, delete-orphan"
    )


class GRNLine(Base):
    __tablename__ = "grn_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    grn_id: Mapped[int] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    po_line_id: Mapped[int] = mapped_column(
        ForeignKey("po_lines.id"), nullable=False, index=True
    )
    received_qty: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)

    goods_receipt: Mapped[GoodsReceipt] = relationship(back_populates="lines")
    po_line: Mapped[POLine] = relationship(back_populates="grn_lines")

    __table_args__ = (
        CheckConstraint("received_qty > 0", name="ck_grn_lines_received_pos"),
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    input_type: Mapped[str] = mapped_column(String(32), nullable=False, default="DIGITAL_PDF")
    language: Mapped[str] = mapped_column(String(16), nullable=False, default="en")
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="RECEIVED", index=True)

    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("vendors.id"), nullable=True)
    po_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_orders.id"), nullable=True)
    normalized_invoice_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    net_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    vat_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    number_released: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    n8n_resume_url: Mapped[str | None] = mapped_column(String(512), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )

    extractions: Mapped[list[Extraction]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    discrepancies: Mapped[list[Discrepancy]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    decisions: Mapped[list[Decision]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    corrections: Mapped[list[ExtractionCorrection]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="ExtractionCorrection.id",
    )

    __table_args__ = (
        CheckConstraint(
            "state IN ('RECEIVED', 'EXTRACTED', 'AUTO_APPROVED', 'EXCEPTION_REVIEW', "
            "'REJECTED_DUPLICATE', 'APPROVED', 'REJECTED', 'POSTED', 'FAILED')",
            name="ck_documents_state",
        ),
        CheckConstraint(
            "input_type IN ('DIGITAL_PDF', 'SCANNED_PDF')", name="ck_documents_input_type"
        ),
        CheckConstraint("language IN ('en', 'ar', 'mixed')", name="ck_documents_language"),
        Index(
            "uq_documents_active_vendor_inv_num",
            "vendor_id",
            "normalized_invoice_number",
            unique=True,
            sqlite_where=text(
                "vendor_id IS NOT NULL AND normalized_invoice_number IS NOT NULL "
                "AND state NOT IN ('REJECTED_DUPLICATE', 'FAILED') AND number_released = 0"
            ),
            postgresql_where=text(
                "vendor_id IS NOT NULL AND normalized_invoice_number IS NOT NULL "
                "AND state NOT IN ('REJECTED_DUPLICATE', 'FAILED') AND number_released = false"
            ),
        ),
    )


class Extraction(Base):
    __tablename__ = "extractions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reader: Mapped[str] = mapped_column(String(16), nullable=False)
    engine_name: Mapped[str] = mapped_column(String(128), nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    document: Mapped[Document] = relationship(back_populates="extractions")

    __table_args__ = (
        CheckConstraint("reader IN ('READER_A', 'READER_B')", name="ck_extractions_reader"),
    )


class Discrepancy(Base):
    __tablename__ = "discrepancies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    field_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expected_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actual_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    document: Mapped[Document] = relationship(back_populates="discrepancies")

    __table_args__ = (
        CheckConstraint("severity IN ('REJECT', 'REVIEW')", name="ck_discrepancies_severity"),
        CheckConstraint(
            "code IN ('DUP_FILE', 'DUP_NUMBER', 'DUP_NEAR', 'FIELD_MISSING', "
            "'READER_DISAGREE', 'MATH', 'VAT_RATE', 'VENDOR', 'BANK_CHANGED', "
            "'PO', 'GRN_MISSING', 'QTY_OVER', 'PRICE_OVER', 'CAP')",
            name="ck_discrepancies_code",
        ),
    )


class Decision(Base):
    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    decided_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    document: Mapped[Document] = relationship(back_populates="decisions")

    __table_args__ = (
        CheckConstraint(
            "decision IN ('AUTO_APPROVED', 'APPROVED', 'REJECTED', "
            "'REJECTED_DUPLICATE', 'RELEASED_NUMBER')",
            name="ck_decisions_decision",
        ),
    )


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    entry_type: Mapped[str] = mapped_column(String(32), nullable=False)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True)
    grn_id: Mapped[int | None] = mapped_column(ForeignKey("goods_receipts.id"), nullable=True)
    reverses_entry_id: Mapped[int | None] = mapped_column(
        ForeignKey("journal_entries.id"), nullable=True
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    posting_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    lines: Mapped[list[JournalLine]] = relationship(
        back_populates="journal_entry", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('GOODS_RECEIPT', 'INVOICE_POSTING', 'REVERSAL')",
            name="ck_journal_entries_type",
        ),
        Index(
            "uq_journal_entries_one_posting_per_doc",
            "document_id",
            unique=True,
            sqlite_where=text("document_id IS NOT NULL AND entry_type = 'INVOICE_POSTING'"),
            postgresql_where=text("document_id IS NOT NULL AND entry_type = 'INVOICE_POSTING'"),
        ),
    )


class JournalLine(Base):
    __tablename__ = "journal_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[int] = mapped_column(
        ForeignKey("journal_entries.id", ondelete="CASCADE"), nullable=False, index=True
    )
    account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    account_name: Mapped[str] = mapped_column(String(128), nullable=False)
    debit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    credit: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    memo: Mapped[str | None] = mapped_column(String(255), nullable=True)

    journal_entry: Mapped[JournalEntry] = relationship(back_populates="lines")

    __table_args__ = (
        CheckConstraint("debit >= 0 AND credit >= 0", name="ck_journal_lines_nonneg"),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0)",
            name="ck_journal_lines_one_sided",
        ),
    )


class ExtractionCorrection(Base):
    """Immutable log of reviewer corrections; original READER_A extractions stay untouched."""

    __tablename__ = "extraction_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    corrected_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    original_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    corrected_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    changes_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    sensitive_fields_changed: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    had_original_bank_mismatch: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    original_bank_mismatch_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    document: Mapped[Document] = relationship(back_populates="corrections")
    corrected_by_user: Mapped[User] = relationship("User")


class AuditEvent(Base):
    """Append-only audit log. PostgreSQL triggers block UPDATE and DELETE."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False, default="system")
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
