"""Strict Pydantic schemas for dual-reader invoice extraction.

Invoice text is untrusted data: readers can ONLY populate this schema and can never
set a payment verdict, override rules, or invoke tools.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.arabic_text import normalize_digits

TWO_PLACES = Decimal("0.01")


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    s = normalize_digits(str(value)).strip()
    s = s.replace(",", "").replace(" ", "").replace("%", "")
    # Strip trailing/leading currency codes if attached
    s = re.sub(r"^(EGP|SAR|AED|USD|EUR)\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*(EGP|SAR|AED|USD|EUR)$", "", s, flags=re.IGNORECASE)
    if not s:
        return None
    try:
        parsed = Decimal(s)
    except InvalidOperation:
        return None
    return parsed if parsed.is_finite() else None


class ExtractedLine(BaseModel):
    model_config = ConfigDict(extra="ignore")

    description: str | None = None
    item_code: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    vat_category: str | None = None

    @field_validator("quantity", "unit_price", "line_total", mode="before")
    @classmethod
    def _coerce_dec(cls, v: Any) -> Decimal | None:
        return _parse_decimal(v)


class ExtractedInvoice(BaseModel):
    model_config = ConfigDict(extra="ignore")

    supplier_name: str | None = None
    supplier_tax_id: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    currency: str | None = None
    po_number: str | None = None
    iban: str | None = None
    net: Decimal | None = None
    vat_rate: Decimal | None = None
    vat_amount: Decimal | None = None
    total: Decimal | None = None
    lines: list[ExtractedLine] = Field(default_factory=list)

    @field_validator("net", "vat_amount", "total", mode="before")
    @classmethod
    def _coerce_money(cls, v: Any) -> Decimal | None:
        val = _parse_decimal(v)
        if val is None:
            return None
        return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    @field_validator("vat_rate", mode="before")
    @classmethod
    def _coerce_vat_rate(cls, v: Any) -> Decimal | None:
        val = _parse_decimal(v)
        if val is None:
            return None
        # Normalize percentage inputs like 14 or 14% -> 0.14
        if val > Decimal(1):
            val = val / Decimal(100)
        return val.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    @field_validator("currency", mode="before")
    @classmethod
    def _norm_currency(cls, v: Any) -> str | None:
        if v is None:
            return None
        s = str(v).strip().upper()
        return s or None


class ReaderOutput(BaseModel):
    reader: str  # "READER_A" or "READER_B"
    engine_name: str
    raw_text: str = ""
    parsed: ExtractedInvoice | None = None
    hidden_text_detected: bool = False
    hidden_text_sample: str | None = None
    duration_ms: int = 0
    error: str | None = None


class FieldDisagreement(BaseModel):
    field_name: str
    reader_a_value: str
    reader_b_excerpt: str


class AgreementReport(BaseModel):
    agreed: bool
    missing_fields: list[str] = Field(default_factory=list)
    disagreed_fields: list[FieldDisagreement] = Field(default_factory=list)
    checked_fields: int = 0
    matched_fields: int = 0
