"""Unit tests for PDF intake validation, dual-reader extraction, and agreement checks."""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.schemas.invoice import ExtractedInvoice, ReaderOutput
from app.services.pdf_intake import PDFValidationError, validate_and_fingerprint_pdf
from app.services.readers import (
    extract_reader_a_digital,
    extract_reader_a_scan,
    extract_reader_b_ocr,
    verify_reader_agreement,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import generate_dataset  # noqa: E402


def test_pdf_intake_rejects_invalid_inputs() -> None:
    with pytest.raises(PDFValidationError, match="empty"):
        validate_and_fingerprint_pdf(b"")

    with pytest.raises(PDFValidationError, match="valid PDF"):
        validate_and_fingerprint_pdf(b"NOT A PDF FILE CONTENT")

    with pytest.raises(PDFValidationError, match="exceeds maximum"):
        validate_and_fingerprint_pdf(b"%PDF-1.4" + b"0" * (11 * 1024 * 1024), max_size_mb=10)


def test_digital_english_and_arabic_dual_readers_agree(tmp_path: Path) -> None:
    out_dir = tmp_path / "sample_pdfs"
    manifest = tmp_path / "manifest.jsonl"
    generate_dataset(
        split="dev",
        count=4,
        seed=11,
        out_dir=out_dir,
        manifest_path=manifest,
        clean_ratio=1.0,
    )
    pdfs = sorted(out_dir.glob("*.pdf"))
    # Pick one digital English and one digital Arabic PDF
    digital_en = next(p for p in pdfs if "_en_" in p.name and "0001" in p.name)
    digital_ar = next(p for p in pdfs if "_ar_" in p.name and "0002" in p.name)

    for pdf_path, expected_lang in ((digital_en, "en"), (digital_ar, "ar")):
        pdf_bytes = pdf_path.read_bytes()
        fp = validate_and_fingerprint_pdf(pdf_bytes)
        assert fp.input_type == "DIGITAL_PDF"
        assert fp.language == expected_lang
        assert fp.page_count == 1

        ra = extract_reader_a_digital(pdf_bytes)
        assert ra.error is None
        assert ra.parsed is not None
        assert ra.hidden_text_detected is False
        assert len(ra.parsed.lines) >= 1

        rb = extract_reader_b_ocr(pdf_bytes)
        assert rb.error is None
        agreement = verify_reader_agreement(ra, rb)
        assert agreement.missing_fields == []
        assert agreement.agreed is True, (
            f"Disagreed on {pdf_path.name}: {agreement.disagreed_fields}"
        )


def test_hidden_white_text_caught_as_reader_disagree(tmp_path: Path) -> None:
    # Generate a batch large enough to include HIDDEN_TEXT fault
    out_dir = tmp_path / "faults"
    manifest = tmp_path / "manifest.jsonl"
    generate_dataset(
        split="dev",
        count=30,
        seed=42,
        out_dir=out_dir,
        manifest_path=manifest,
        clean_ratio=0.34,
    )
    hidden_pdfs = list(out_dir.glob("*_hidden_text.pdf"))
    assert hidden_pdfs, "Expected at least one HIDDEN_TEXT PDF"

    pdf_bytes = hidden_pdfs[0].read_bytes()
    ra = extract_reader_a_digital(pdf_bytes)
    assert ra.hidden_text_detected is True

    rb = extract_reader_b_ocr(pdf_bytes)
    agreement = verify_reader_agreement(ra, rb)
    assert agreement.agreed is False
    assert any(d.field_name == "hidden_text" for d in agreement.disagreed_fields)


def test_agreement_fails_closed_on_missing_or_mismatched_field() -> None:
    parsed = ExtractedInvoice(
        supplier_tax_id="310-445-892",
        invoice_number="EG-2026-0001",
        invoice_date="2026-12-10",
        currency="EGP",
        net=Decimal("1000.00"),
        vat_amount=Decimal("140.00"),
        total=Decimal("1140.00"),
        po_number="PO-EG-2026-0101",
        iban=None,  # Missing required field
    )
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=parsed)
    rb = ReaderOutput(
        reader="READER_B",
        engine_name="tesseract",
        # OCR shows a different total (1999.00 instead of 1140.00)
        raw_text="310-445-892 EG-2026-0001 2026-12-10 EGP 1000.00 140.00 1999.00 PO-EG-2026-0101",
    )
    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert "iban" in report.missing_fields
    assert any(d.field_name == "total" for d in report.disagreed_fields)


def test_extract_reader_a_scan_falls_back_to_thinking_field() -> None:
    """Handle Ollama models (e.g. qwen3-vl:4b) that place JSON in message.thinking."""
    fake_json = (
        '{"supplier_name": "Acme", "supplier_tax_id": "310-445-892", '
        '"invoice_number": "INV-1", "invoice_date": "2026-12-10", "due_date": null, '
        '"currency": "EGP", "po_number": "PO-1", "iban": "EG123", '
        '"net": 100.0, "vat_rate": 14, "vat_amount": 14.0, "total": 114.0, "lines": []}'
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {"message": {"content": "", "thinking": fake_json}}

    with (
        patch("app.services.readers.render_pdf_pages_to_images") as mock_render,
        patch("app.services.readers.httpx.Client") as mock_client_cls,
    ):
        from PIL import Image

        mock_render.return_value = [Image.new("RGB", (64, 64), "white")]
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_resp

        out = extract_reader_a_scan(b"%PDF-1.4 fake", model_name="qwen3-vl:4b")

    assert out.error is None
    assert out.parsed is not None
    assert out.parsed.invoice_number == "INV-1"
    assert out.parsed.total == Decimal("114.00")
