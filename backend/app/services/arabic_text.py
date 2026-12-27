"""Arabic text repair and canonical normalization for PDF extraction and reader agreement."""

from __future__ import annotations

import re
import unicodedata

from bidi.algorithm import get_display

_ARABIC_INDIC_MAP = str.maketrans(
    {
        "٠": "0",
        "١": "1",
        "٢": "2",
        "٣": "3",
        "٤": "4",
        "٥": "5",
        "٦": "6",
        "٧": "7",
        "٨": "8",
        "٩": "9",
        "۰": "0",
        "۱": "1",
        "۲": "2",
        "۳": "3",
        "۴": "4",
        "۵": "5",
        "۶": "6",
        "۷": "7",
        "۸": "8",
        "۹": "9",
        "٫": ".",
        "٬": ",",
        "٪": "%",
    }
)

# Invisible bidi / zero-width control characters that break exact matching.
_BIDI_CONTROL_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

# Arabic diacritics (tashkeel) and tatweel (kashida).
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640]")

# Arabic Presentation Forms-A (FB50-FDFF) and Forms-B (FE70-FEFF).
_PRESENTATION_FORM_RE = re.compile(r"[\ufb50-\ufdff\ufe70-\ufeff]")

# Standard Arabic block (0600-06FF).
_ARABIC_CHAR_RE = re.compile(r"[\u0600-\u06ff]")


def normalize_digits(text: str) -> str:
    """Convert Arabic-Indic and Eastern Arabic-Indic digits and separators to Western ASCII."""
    return text.translate(_ARABIC_INDIC_MAP)


def strip_bidi_controls(text: str) -> str:
    """Remove invisible Unicode directional and zero-width marks."""
    return _BIDI_CONTROL_RE.sub("", text)


def has_presentation_forms(text: str) -> bool:
    """Return True if text contains Arabic Presentation Forms (typical of visual-order PDFs)."""
    return bool(_PRESENTATION_FORM_RE.search(text))


def _looks_visually_reversed_arabic(text: str) -> bool:
    """Heuristic: visual-order PDF extraction almost always emits Arabic Presentation Forms."""
    return has_presentation_forms(text)


def repair_pdf_arabic_line(line: str, force_visual_to_logical: bool | None = None) -> str:
    """Repair a single line extracted from a digital PDF.

    Steps:
    1. Detect whether the PDF embedded visual-order Arabic (Presentation Forms) before NFKC
       collapses them to standard Arabic code points.
    2. Normalize digits (Arabic-Indic -> Western) and apply Unicode NFKC.
    3. If visual-order Arabic was present (or forced), run bidi reordering to restore
       logical reading order without reversing embedded LTR numbers/codes.
    4. Strip invisible bidi controls and normalize spaces.
    """
    if not line:
        return ""

    visual_order = (
        force_visual_to_logical
        if force_visual_to_logical is not None
        else _looks_visually_reversed_arabic(line)
    )

    cleaned = strip_bidi_controls(line)

    if visual_order and (_ARABIC_CHAR_RE.search(cleaned) or has_presentation_forms(cleaned)):
        # Run bidi reordering BEFORE NFKC so single-glyph Lam-Alef presentation ligatures
        # (e.g. ﻹ, ﻷ, ﻻ) move to their logical slot before decomposing into two characters.
        cleaned = get_display(cleaned, base_dir="R")

    normalized = unicodedata.normalize("NFKC", cleaned)
    normalized = normalize_digits(normalized)

    # Collapse horizontal whitespace while preserving clean single spaces.
    normalized = re.sub(r"[ \t]+", " ", normalized).strip()
    return normalized


def repair_pdf_text(text: str, force_visual_to_logical: bool | None = None) -> str:
    """Repair multi-line text extracted from a digital PDF."""
    if not text:
        return ""
    lines = text.splitlines()
    repaired = [
        repair_pdf_arabic_line(line, force_visual_to_logical=force_visual_to_logical)
        for line in lines
    ]
    return "\n".join(repaired)


def normalize_for_agreement(text: str) -> str:
    """Canonical normalization for comparing Reader A fields against Reader B text.

    - NFKC + Western digits
    - Remove diacritics and tatweel
    - Unify Alef variants (أ/إ/آ -> ا), Alef Maksura (ى -> ي), Teh Marbuta (ة -> ه)
    - Uppercase ASCII letters and collapse whitespace
    """
    s = strip_bidi_controls(text)
    s = unicodedata.normalize("NFKC", s)
    s = normalize_digits(s)
    s = _ARABIC_DIACRITICS_RE.sub("", s)
    s = (
        s.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    s = re.sub(r"\s+", " ", s).strip().upper()
    return s
