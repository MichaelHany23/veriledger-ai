"""Unit tests for Arabic text repair and agreement normalization."""

import arabic_reshaper
from bidi.algorithm import get_display

from app.services.arabic_text import (
    has_presentation_forms,
    normalize_digits,
    normalize_for_agreement,
    repair_pdf_arabic_line,
    repair_pdf_text,
)


def _simulate_pdf_visual_text(logical_text: str) -> str:
    """Simulate how ReportLab/ERP PDFs store Arabic glyphs in visual presentation order."""
    reshaped = arabic_reshaper.reshape(logical_text)
    return get_display(reshaped)


def test_normalize_digits_arabic_indic_and_eastern() -> None:
    assert normalize_digits("فاتورة رقم ٢٠٢٦/٠٤١٥") == "فاتورة رقم 2026/0415"
    assert normalize_digits("١٢٬٣٤٥٫٦٧") == "12,345.67"
    assert normalize_digits("ضريبة ١٤٪") == "ضريبة 14%"
    assert normalize_digits("۰۱۲۳۴۵۶۷۸۹") == "0123456789"


def test_repair_visual_arabic_line_restores_logical_order() -> None:
    logical = "شركة النيل للتوريدات الصناعية"
    visual_pdf_str = _simulate_pdf_visual_text(logical)
    assert has_presentation_forms(visual_pdf_str)
    repaired = repair_pdf_arabic_line(visual_pdf_str)
    assert repaired == logical


def test_repair_lam_alef_ligatures_not_inverted() -> None:
    logical = "شركة الخليج للأنظمة الذكية - الإجمالي النهائي"
    visual_pdf_str = _simulate_pdf_visual_text(logical)
    repaired = repair_pdf_arabic_line(visual_pdf_str)
    assert repaired == logical


def test_repair_mixed_arabic_and_numbers_preserves_ltr_numbers() -> None:
    logical = "رقم الفاتورة: INV-2026-0042"
    visual_pdf_str = _simulate_pdf_visual_text(logical)
    repaired = repair_pdf_arabic_line(visual_pdf_str)
    assert "رقم الفاتورة" in repaired
    assert "INV-2026-0042" in repaired


def test_repair_logical_arabic_does_not_double_reverse() -> None:
    logical = "شركة الدلتا للتجارة - الإجمالي ١٥٠٠٠٫٠٠"
    assert not has_presentation_forms(logical)
    repaired = repair_pdf_arabic_line(logical)
    assert repaired == "شركة الدلتا للتجارة - الإجمالي 15000.00"


def test_repair_multiline_text() -> None:
    lines = [
        _simulate_pdf_visual_text("فاتورة ضريبية"),
        _simulate_pdf_visual_text("الإجمالي: ٥٧٠٠٠٫٠٠"),
    ]
    repaired = repair_pdf_text("\n".join(lines))
    assert "فاتورة ضريبية" in repaired
    assert "57000.00" in repaired


def test_normalize_for_agreement() -> None:
    a = normalize_for_agreement("شركة أَحمَد للتوريدات — ١٤٬٢٥٠٫٠٠")
    b = normalize_for_agreement("شركة احمد للتوريدات — 14,250.00")
    assert a == b
