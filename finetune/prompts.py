"""Shared prompt and JSON parsing helpers for Phase 5 QLoRA training and evaluation."""

from __future__ import annotations

import json
import re
from typing import Any

ARABIC_SCAN_PROMPT = (
    "Extract the invoice fields from this scanned Arabic invoice image as strict JSON only "
    "(no markdown, no explanation). Convert any Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩) to Western "
    "ASCII digits (0-9) and use ISO YYYY-MM-DD dates. Return a single JSON object with keys: "
    "supplier_name, supplier_tax_id, invoice_number, invoice_date, due_date, currency, "
    "po_number, iban, net, vat_rate, vat_amount, total, lines (array of {sku, description, "
    "qty, unit_price, line_total}). Use null for any missing field."
)


def parse_json_payload(raw_text: str) -> dict[str, Any] | None:
    """Extract and parse a JSON object from model output, tolerating markdown fences."""
    text = raw_text.strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None
    return None
