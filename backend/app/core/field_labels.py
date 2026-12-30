"""Single source of truth for English/Arabic invoice field labels and synonyms.

Loads labels from ``field_labels.json`` and compiles strict regexes for:
- Reader A digital PDF fast-path header extraction
- Reader B label-anchored exact Decimal verification (net, vat_amount, total)
- RTL table header detection
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.services.arabic_text import normalize_for_agreement

LABELS_CONFIG_PATH = Path(__file__).with_name("field_labels.json")

_NEXT_LABEL_STOP = r"(?=\s+[A-Za-z\u0600-\u06FF][A-Za-z\u0600-\u06FF\s]*:|\s*$)"

_HEADER_VALUE_CAPTURE: dict[str, tuple[str, int]] = {
    "supplier_name": (rf"([^:\n]+?){_NEXT_LABEL_STOP}", re.IGNORECASE),
    "supplier_tax_id": (r"([A-Za-z0-9\-_.]+)", re.IGNORECASE),
    "invoice_number": (rf"([^:\n]+?){_NEXT_LABEL_STOP}", re.IGNORECASE),
    "invoice_date": (r"([0-9]{4}-[0-9]{2}-[0-9]{2})", re.IGNORECASE),
    "due_date": (r"([0-9]{4}-[0-9]{2}-[0-9]{2})", re.IGNORECASE),
    "po_number": (r"([A-Za-z0-9\-/_.]+)", re.IGNORECASE),
    "iban": (rf"([A-Za-z0-9 ]+?){_NEXT_LABEL_STOP}", re.IGNORECASE),
    "currency": (r"([A-Z]{3})", re.IGNORECASE),
    "net": (r"([0-9,\.]+)", re.IGNORECASE),
    "vat_rate": (r"%?([0-9\.]+)%?", re.IGNORECASE),
    "vat_amount": (r"([0-9,\.]+)", re.IGNORECASE),
    "total": (r"([0-9,\.]+)", re.IGNORECASE),
}


@lru_cache
def load_field_labels() -> dict[str, Any]:
    """Load and cache the EN/AR field label configuration JSON."""
    return json.loads(LABELS_CONFIG_PATH.read_text(encoding="utf-8"))


def _escape_label_en(label: str, *, normalized: bool = False) -> str:
    """Escape an English label allowing flexible whitespace and word boundaries."""
    src = label.strip().upper() if normalized else label.strip()
    parts = [re.escape(tok) for tok in src.split()]
    body = r"\s+".join(parts)
    # Add word boundaries only where the label starts/ends with an alphanumeric character
    prefix = r"\b" if src[0].isalnum() else ""
    suffix = r"\b" if src[-1].isalnum() else ""
    return f"{prefix}{body}{suffix}"


def _escape_label_ar(label: str, *, normalized: bool = False) -> str:
    """Escape an Arabic label allowing flexible whitespace."""
    src = normalize_for_agreement(label) if normalized else label.strip()
    return r"\s+".join(re.escape(tok) for tok in src.split())


def build_header_patterns() -> dict[str, tuple[re.Pattern[str], ...]]:
    """Compile Reader A fast-path header label regexes from field_labels.json."""
    cfg = load_field_labels()
    out: dict[str, tuple[re.Pattern[str], ...]] = {}
    for field_name, langs in cfg["header_labels"].items():
        capture, flags = _HEADER_VALUE_CAPTURE[field_name]
        en_labels = sorted(langs.get("en", []), key=len, reverse=True)
        ar_labels = sorted(langs.get("ar", []), key=len, reverse=True)
        compiled: list[re.Pattern[str]] = []
        if en_labels:
            en_alt = "|".join(_escape_label_en(lbl) for lbl in en_labels)
            compiled.append(re.compile(rf"(?:{en_alt})\s*:\s*{capture}", flags))
        if ar_labels:
            ar_alt = "|".join(_escape_label_ar(lbl) for lbl in ar_labels)
            compiled.append(re.compile(rf"(?:{ar_alt})\s*:\s*{capture}"))
        out[field_name] = tuple(compiled)
    return out


def build_amount_label_patterns() -> tuple[
    dict[str, re.Pattern[str]],
    re.Pattern[str],
    tuple[str, ...],
    re.Pattern[str],
    re.Pattern[str],
]:
    """Compile Reader B label-anchored amount regexes from field_labels.json.

    Returns:
        (amount_label_res, any_amount_label_re, table_header_tokens,
         vat_rate_label_re, vat_amount_explicit_re)
    """
    cfg = load_field_labels()

    def _compile_terms(en_terms: list[str], ar_terms: list[str]) -> list[str]:
        parts: list[str] = []
        for lbl in sorted(en_terms, key=len, reverse=True):
            up = lbl.strip().upper()
            if up == "VAT":
                parts.append(r"\bVAT\b(?!\s+(?:RATE|REG|NO|NUMBER|%))")
            elif up == "TOTAL":
                parts.append(
                    r"(?<!PRE-TAX\s)(?<!PRE\sTAX\s)(?<!SUB-)(?<!SUB\s)(?<!SUB)"
                    r"(?<!LINE\s)(?<!NET\s)\bTOTAL\b(?!\s+TAX\b)"
                )
            else:
                parts.append(_escape_label_en(lbl, normalized=True))
        for lbl in sorted(ar_terms, key=len, reverse=True):
            norm = normalize_for_agreement(lbl)
            if norm == "الضريبه":
                parts.append(
                    r"(?<!نسبه\s)(?<!معدل\s)(?<!قبل\s)(?<!اجمالي\s)الضريبه"
                )
            elif norm == "الاجمالي":
                parts.append(
                    r"(?<!نسبه\s)الاجمالي(?!\s+قبل\s+الضريبه)"
                )
            else:
                parts.append(_escape_label_ar(lbl, normalized=True))
        return parts

    amount_label_res: dict[str, re.Pattern[str]] = {}
    all_parts: list[str] = []
    for field_name in ("net", "vat_amount", "total"):
        section = cfg["amount_labels"][field_name]
        terms = _compile_terms(section.get("en", []), section.get("ar", []))
        amount_label_res[field_name] = re.compile(r"(?:" + "|".join(terms) + r")")
        all_parts.extend(terms)

    # Also include VAT Rate / Tax Rate labels in _ANY_AMOUNT_LABEL_RE so multi-label
    # rows slice accurately between labels.
    vat_rate_cfg = cfg["vat_rate_labels"]
    vat_rate_parts = _compile_terms(vat_rate_cfg.get("en", []), vat_rate_cfg.get("ar", []))
    vat_rate_re = re.compile(r"(?:" + "|".join(vat_rate_parts) + r")")
    all_parts.extend(vat_rate_parts)

    vat_explicit_cfg = cfg["vat_amount_explicit_labels"]
    vat_explicit_parts = _compile_terms(
        vat_explicit_cfg.get("en", []), vat_explicit_cfg.get("ar", [])
    )
    vat_explicit_re = re.compile(r"(?:" + "|".join(vat_explicit_parts) + r")")

    # Sort combined alternation longest-first to avoid partial prefix slicing
    ordered_all = sorted(set(all_parts), key=len, reverse=True)
    any_amount_label_re = re.compile(r"(?:" + "|".join(ordered_all) + r")")

    excl = cfg["total_line_exclusions"]
    table_header_tokens = tuple(
        [t.upper() for t in excl.get("en", [])]
        + [normalize_for_agreement(t) for t in excl.get("ar", [])]
    )
    return amount_label_res, any_amount_label_re, table_header_tokens, vat_rate_re, vat_explicit_re


def get_rtl_table_header_tokens() -> tuple[str, ...]:
    """Return Arabic tokens indicating a right-to-left invoice line table."""
    cfg = load_field_labels()
    return tuple(cfg.get("rtl_table_header_tokens", []))
