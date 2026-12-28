"""PDF intake validation, SHA-256 fingerprinting, language/type detection, and rendering."""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06ff\ufb50-\ufdff\ufe70-\ufeff]")
_LATIN_CHAR_RE = re.compile(r"[A-Za-z]")


class PDFValidationError(ValueError):
    """Raised when an uploaded file violates PDF format, size, or page limits."""


@dataclass(frozen=True)
class PDFFingerprint:
    sha256: str
    file_size_bytes: int
    page_count: int
    input_type: str  # "DIGITAL_PDF" or "SCANNED_PDF"
    language: str  # "ar", "en", or "mixed"


def validate_and_fingerprint_pdf(
    pdf_bytes: bytes,
    max_size_mb: int = 10,
    max_pages: int = 10,
) -> PDFFingerprint:
    """Validate PDF magic header, size, and page count; compute SHA-256 and classify input."""
    if not pdf_bytes:
        raise PDFValidationError("Uploaded file is empty.")

    max_bytes = max_size_mb * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise PDFValidationError(
            f"PDF exceeds maximum allowed size of {max_size_mb} MB."
        )

    if not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise PDFValidationError("Only valid PDF files are accepted.")

    try:
        doc = pdfium.PdfDocument(pdf_bytes)
        page_count = len(doc)
        doc.close()
    except Exception as exc:
        raise PDFValidationError(f"Could not open PDF document: {exc}") from exc

    if page_count < 1:
        raise PDFValidationError("PDF contains zero pages.")
    if page_count > max_pages:
        raise PDFValidationError(
            f"PDF has {page_count} pages, exceeding the limit of {max_pages}."
        )

    sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    # Probe text layer to classify DIGITAL_PDF vs SCANNED_PDF and detect language
    extracted_chars = ""
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            extracted_chars = "\n".join(
                (page.extract_text() or "") for page in pdf.pages
            ).strip()
    except Exception:
        extracted_chars = ""

    input_type = "DIGITAL_PDF" if len(extracted_chars) >= 30 else "SCANNED_PDF"

    ar_count = len(_ARABIC_CHAR_RE.findall(extracted_chars))
    en_count = len(_LATIN_CHAR_RE.findall(extracted_chars))
    if ar_count > 10 and en_count > 30:
        language = "mixed"
    elif ar_count > 5:
        language = "ar"
    else:
        language = "en"

    return PDFFingerprint(
        sha256=sha256,
        file_size_bytes=len(pdf_bytes),
        page_count=page_count,
        input_type=input_type,
        language=language,
    )


def render_pdf_pages_to_images(pdf_bytes: bytes, dpi: int = 200) -> list[Image.Image]:
    """Render every page of a PDF to an RGB PIL Image at the requested DPI."""
    images: list[Image.Image] = []
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        scale = dpi / 72.0
        for page_index in range(len(doc)):
            page = doc[page_index]
            bitmap = page.render(scale=scale)
            images.append(bitmap.to_pil().convert("RGB"))
    finally:
        doc.close()
    return images
