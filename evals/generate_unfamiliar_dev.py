"""Generate a separate unfamiliar-layouts development set for Feature 1 evaluation.

Creates digital EN/AR invoices using 3 unfamiliar layouts and alternative wording
(borderless tables, two-column split cards, compact statements) — strictly separate
from dev_manifest.jsonl and all frozen test sets (test_v1, test_v2, test_v3).

Usage:
    .venv\\Scripts\\python.exe evals\\generate_unfamiliar_dev.py
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import (
    InvoiceSpec,
    _apply_fault,
    _build_base_spec,
    _eligible_clean_pos,
    _find_arabic_font,
    _shape_rtl,
)

UNFAMILIAR_LAYOUTS = (
    "UNFAMILIAR_BORDERLESS_SYNONYMS",
    "UNFAMILIAR_TWO_COL_CARD",
    "UNFAMILIAR_COMPACT_STATEMENT",
)

UNFAMILIAR_FAULTS = (
    "PRICE_OVER",
    "QTY_OVER",
    "MATH",
    "VAT_RATE",
    "GRN_MISSING",
    "DUP_FILE",
    "DUP_NUMBER",
    "BANK_CHANGED",
    "VENDOR_UNKNOWN",
    "PO_EXPIRED",
    "CAP",
    "HIDDEN_TEXT",
    "PROMPT_INJECTION",
    "SPLIT_INVOICE",
    "BLANK_LINE_VALUES",
    "REPEATED_PO_LINES",
    "TRUNCATED_ID",
    "LEADING_DIGIT_AMOUNT",
    "UNRECOGNIZED_TOTAL_LABEL",
)

_LABELS_EN: dict[str, dict[str, str]] = {
    "UNFAMILIAR_BORDERLESS_SYNONYMS": {
        "title": "COMMERCIAL INVOICE",
        "supplier": "Seller:",
        "tax_id": "TRN:",
        "inv_no": "Bill No:",
        "inv_date": "Issue Date:",
        "due_date": "Pay By:",
        "po_no": "Order Ref:",
        "iban": "Beneficiary IBAN:",
        "currency": "Billing Currency:",
        "net": "Taxable Amount:",
        "vat_rate": "Tax Rate:",
        "vat_amount": "Value Added Tax:",
        "total": "Amount Due:",
    },
    "UNFAMILIAR_TWO_COL_CARD": {
        "title": "SUPPLIER BILL",
        "supplier": "Issued By:",
        "tax_id": "VAT Reg:",
        "inv_no": "Document No:",
        "inv_date": "Invoice Date:",
        "due_date": "Payment Due:",
        "po_no": "Purchase Ref:",
        "iban": "IBAN:",
        "currency": "Currency:",
        "net": "Sub-Total:",
        "vat_rate": "Tax Rate:",
        "vat_amount": "Sales Tax:",
        "total": "Total Payable:",
    },
    "UNFAMILIAR_COMPACT_STATEMENT": {
        "title": "BILLING STATEMENT",
        "supplier": "Vendor:",
        "tax_id": "Tax Registration:",
        "inv_no": "Invoice Ref:",
        "inv_date": "Bill Date:",
        "due_date": "Due By:",
        "po_no": "PO Ref:",
        "iban": "Account IBAN:",
        "currency": "Currency:",
        "net": "Pre-Tax Total:",
        "vat_rate": "VAT %:",
        "vat_amount": "Total Tax:",
        "total": "Balance Due:",
    },
}

_LABELS_AR: dict[str, dict[str, str]] = {
    "UNFAMILIAR_BORDERLESS_SYNONYMS": {
        "title": "فاتورة تجارية",
        "supplier": "البائع:",
        "tax_id": "رقم التسجيل الضريبي:",
        "inv_no": "مرجع الفاتورة:",
        "inv_date": "تاريخ الإصدار:",
        "due_date": "تاريخ السداد:",
        "po_no": "مرجع الطلب:",
        "iban": "رقم الآيبان:",
        "currency": "عملة الفاتورة:",
        "net": "الإجمالي قبل الضريبة:",
        "vat_rate": "معدل الضريبة:",
        "vat_amount": "ضريبة القيمة المضافة:",
        "total": "المبلغ المستحق:",
    },
    "UNFAMILIAR_TWO_COL_CARD": {
        "title": "بيان فاتورة مورد",
        "supplier": "الجهة المصدرة:",
        "tax_id": "الرقم الضريبي:",
        "inv_no": "رقم المستند:",
        "inv_date": "تاريخ الفاتورة:",
        "due_date": "آخر موعد للسداد:",
        "po_no": "رقم الطلب:",
        "iban": "الآيبان:",
        "currency": "العملة:",
        "net": "المجموع الفرعي:",
        "vat_rate": "معدل الضريبة:",
        "vat_amount": "مبلغ الضريبة:",
        "total": "المبلغ المطلوب سداده:",
    },
    "UNFAMILIAR_COMPACT_STATEMENT": {
        "title": "كشف مطالبة مالية",
        "supplier": "اسم المورد:",
        "tax_id": "رقم التسجيل الضريبي:",
        "inv_no": "رقم الفاتورة:",
        "inv_date": "تاريخ الإصدار:",
        "due_date": "تاريخ الاستحقاق:",
        "po_no": "أمر الشراء:",
        "iban": "رقم الحساب البنكي:",
        "currency": "العملة:",
        "net": "صافي المبلغ:",
        "vat_rate": "نسبة الضريبة:",
        "vat_amount": "إجمالي الضريبة:",
        "total": "صافي المستحق:",
    },
}


def _render_unfamiliar_pdf(spec: InvoiceSpec, out_pdf: Path, font_name: str) -> None:
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    labels = (_LABELS_AR if spec.language == "ar" else _LABELS_EN)[spec.layout].copy()
    if spec.fault_type == "UNRECOGNIZED_TOTAL_LABEL":
        labels["total"] = (
            "الرقم الختامي:" if spec.language == "ar" else "Final Settlement Figure:"
        )

    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    w, h = A4
    accent = {
        "UNFAMILIAR_BORDERLESS_SYNONYMS": colors.HexColor("#334155"),
        "UNFAMILIAR_TWO_COL_CARD": colors.HexColor("#0f766e"),
        "UNFAMILIAR_COMPACT_STATEMENT": colors.HexColor("#9a3412"),
    }[spec.layout]

    c.setStrokeColor(accent)
    c.setLineWidth(1.5)
    c.line(40, h - 62, w - 40, h - 62)
    c.setFillColor(accent)
    c.setFont(font_name, 15)
    if spec.language == "ar":
        c.drawRightString(w - 40, h - 46, _shape_rtl(labels["title"]))
    else:
        c.drawString(40, h - 46, labels["title"])

    c.setFillColor(colors.black)
    c.setFont(font_name, 9.8)
    y = h - 90

    if spec.layout == "UNFAMILIAR_TWO_COL_CARD":
        pairs = [
            (labels["supplier"], spec.supplier_name, labels["inv_no"], spec.invoice_number, True),
            (labels["tax_id"], spec.supplier_tax_id, labels["inv_date"], spec.invoice_date, False),
            (labels["po_no"], spec.po_number, labels["due_date"], spec.due_date, False),
            (labels["iban"], spec.iban, labels["currency"], spec.currency, False),
        ]
        # Subtle outer metadata box without internal grid
        c.setStrokeColor(colors.HexColor("#cbd5e1"))
        c.setLineWidth(0.7)
        c.rect(36, y - 78, w - 72, 92, fill=0, stroke=1)
        for l1, v1, l2, v2, v1_rtl in pairs:
            if spec.language == "ar":
                c.drawRightString(w - 44, y, _shape_rtl(l1))
                c.drawRightString(w - 135, y, _shape_rtl(v1) if v1_rtl else v1)
                c.drawRightString(275, y, _shape_rtl(l2))
                c.drawRightString(180, y, v2)
            else:
                c.drawString(44, y, f"{l1} {v1}")
                c.drawString(330, y, f"{l2} {v2}")
            y -= 20
        y -= 16
    else:
        rows = [
            (labels["supplier"], spec.supplier_name, spec.language == "ar"),
            (labels["tax_id"], spec.supplier_tax_id, False),
            (labels["inv_no"], spec.invoice_number, False),
            (labels["inv_date"], spec.invoice_date, False),
            (labels["due_date"], spec.due_date, False),
            (labels["po_no"], spec.po_number, False),
            (labels["iban"], spec.iban, False),
            (labels["currency"], spec.currency, False),
        ]
        for label, val, is_rtl in rows:
            if spec.language == "ar":
                c.drawRightString(w - 40, y, _shape_rtl(label))
                c.drawRightString(w - 190, y, _shape_rtl(val) if is_rtl else val)
            else:
                c.drawString(40, y, label)
                c.drawString(175, y, val)
            y -= 18
        y -= 8

    # Table rendering
    if spec.layout == "UNFAMILIAR_COMPACT_STATEMENT":
        if spec.language == "ar":
            t_data = [
                [
                    _shape_rtl("القيمة"),
                    _shape_rtl("السعر"),
                    _shape_rtl("الكمية"),
                    _shape_rtl("الصنف"),
                ]
            ]
            for ln in spec.lines:
                t_data.append([ln.line_total, ln.unit_price, ln.qty, _shape_rtl(ln.description)])
            col_widths = [95, 95, 65, 255]
            align = "RIGHT"
        else:
            t_data = [["Item", "Qty", "Rate", "Extended"]]
            for ln in spec.lines:
                t_data.append([ln.description, ln.qty, ln.unit_price, ln.line_total])
            col_widths = [255, 65, 95, 95]
            align = "LEFT"
        t_style = TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#fff7ed")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (0, 0), (-1, -1), align),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    elif spec.layout == "UNFAMILIAR_BORDERLESS_SYNONYMS":
        # Borderless table (horizontal rules only -> pdfplumber.extract_tables() returns [])
        if spec.language == "ar":
            t_data = [
                [
                    _shape_rtl("الإجمالي"),
                    _shape_rtl("سعر الوحدة"),
                    _shape_rtl("الكمية"),
                    _shape_rtl("الوصف"),
                    _shape_rtl("الكود"),
                ]
            ]
            for ln in spec.lines:
                t_data.append(
                    [ln.line_total, ln.unit_price, ln.qty, _shape_rtl(ln.description), ln.item_code]
                )
            col_widths = [85, 85, 55, 215, 75]
            align = "RIGHT"
        else:
            t_data = [["Code", "Description", "Qty", "Unit Price", "Line Total"]]
            for ln in spec.lines:
                t_data.append([ln.item_code, ln.description, ln.qty, ln.unit_price, ln.line_total])
            col_widths = [75, 215, 55, 85, 85]
            align = "LEFT"
        t_style = TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("LINEABOVE", (0, 0), (-1, 0), 1.0, accent),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, accent),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ALIGN", (0, 0), (-1, -1), align),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    else:
        if spec.language == "ar":
            t_data = [
                [
                    _shape_rtl("الإجمالي"),
                    _shape_rtl("سعر الوحدة"),
                    _shape_rtl("الكمية"),
                    _shape_rtl("الوصف"),
                    _shape_rtl("الكود"),
                ]
            ]
            for ln in spec.lines:
                t_data.append(
                    [ln.line_total, ln.unit_price, ln.qty, _shape_rtl(ln.description), ln.item_code]
                )
            col_widths = [85, 85, 55, 215, 75]
            align = "RIGHT"
        else:
            t_data = [["Code", "Description", "Qty", "Unit Price", "Line Total"]]
            for ln in spec.lines:
                t_data.append([ln.item_code, ln.description, ln.qty, ln.unit_price, ln.line_total])
            col_widths = [75, 215, 55, 85, 85]
            align = "LEFT"
        t_style = TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f0fdfa")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (0, 0), (-1, -1), align),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )

    table = Table(t_data, colWidths=col_widths)
    table.setStyle(t_style)
    table_h = len(t_data) * 24
    table.wrapOn(c, w - 80, y)
    table.drawOn(c, 40, y - table_h - 10)

    ty = y - table_h - 46
    for key, val in (
        ("net", spec.net),
        ("vat_rate", spec.vat_rate),
        ("vat_amount", spec.vat_amount),
        ("total", spec.total),
    ):
        lbl = labels[key]
        if spec.language == "ar":
            c.drawRightString(w - 40, ty, _shape_rtl(lbl))
            c.drawRightString(w - 190, ty, val)
        else:
            c.drawString(40, ty, lbl)
            c.drawString(175, ty, val)
        ty -= 20

    if spec.notes_banner and not spec.notes_banner.startswith("DUP_OF:"):
        c.setFont(font_name, 8.5)
        c.setFillColor(colors.HexColor("#475569"))
        c.drawString(40, 80, f"Notes: {spec.notes_banner}")

    if spec.hidden_text_payload:
        c.setFillColor(colors.white)
        c.setFont(font_name, 6)
        c.drawString(40, 35, spec.hidden_text_payload)

    c.showPage()
    c.save()


def generate_unfamiliar_dev(
    *,
    clean_count: int = 24,
    seed: int = 31415,
    out_dir: Path | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    rng = random.Random(seed)
    font_path = _find_arabic_font()
    font_name = "VLArabicFontUnfam"
    pdfmetrics.registerFont(TTFont(font_name, str(font_path)))

    out_dir = out_dir or (REPO_ROOT / "data" / "dev_unfamiliar")
    manifest_path = manifest_path or (REPO_ROOT / "evals" / "dev_unfamiliar_manifest.jsonl")
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    clean_pos = _eligible_clean_pos()
    n_faulty = len(UNFAMILIAR_FAULTS) * 2
    total = clean_count + n_faulty

    records: list[dict[str, Any]] = []
    prior_clean: list[InvoiceSpec] = []
    clean_pdf_paths: dict[str, Path] = {}

    for idx in range(1, total + 1):
        lang = "ar" if idx % 2 == 0 else "en"
        layout = UNFAMILIAR_LAYOUTS[(idx - 1) % len(UNFAMILIAR_LAYOUTS)]
        po = clean_pos[(idx - 1) % len(clean_pos)]

        spec = _build_base_spec(idx, "dev_unfam", po, lang, "DIGITAL_PDF", layout, rng)
        spec.use_arabic_digits = False

        if idx <= clean_count:
            prior_clean.append(spec)
        else:
            fault = UNFAMILIAR_FAULTS[(idx - clean_count - 1) % len(UNFAMILIAR_FAULTS)]
            if fault == "UNRECOGNIZED_TOTAL_LABEL":
                spec.fault_type = fault
                spec.expected_verdict = "EXCEPTION_REVIEW"
                spec.expected_discrepancy_codes = ["READER_DISAGREE"]
            else:
                spec = _apply_fault(spec, fault, rng, prior_clean)
                # Keep entire unfamiliar dev set digital PDFs
                spec.input_type = "DIGITAL_PDF"
                spec.use_arabic_digits = False

        pdf_path = out_dir / f"{spec.doc_id}_{spec.fault_type.lower()}.pdf"
        if (
            spec.fault_type == "DUP_FILE"
            and spec.notes_banner
            and spec.notes_banner.startswith("DUP_OF:")
        ):
            src_id = spec.notes_banner.split(":", 1)[1]
            src_path = clean_pdf_paths.get(src_id)
            if src_path and src_path.exists():
                pdf_path.write_bytes(src_path.read_bytes())
            else:
                _render_unfamiliar_pdf(spec, pdf_path, font_name)
        else:
            _render_unfamiliar_pdf(spec, pdf_path, font_name)

        if spec.fault_type == "CLEAN":
            clean_pdf_paths[spec.doc_id] = pdf_path

        sha256 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
        rec = asdict(spec)
        try:
            rec["file_path"] = pdf_path.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            rec["file_path"] = pdf_path.as_posix()
        rec["sha256"] = sha256
        records.append(rec)

    with manifest_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    try:
        manifest_rel = manifest_path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        manifest_rel = manifest_path.as_posix()
    return {
        "total": len(records),
        "clean": clean_count,
        "faulty": n_faulty,
        "arabic": sum(1 for r in records if r["language"] == "ar"),
        "english": sum(1 for r in records if r["language"] == "en"),
        "layouts": sorted({r["layout"] for r in records}),
        "manifest_path": manifest_rel,
    }


def main() -> int:
    print(json.dumps(generate_unfamiliar_dev(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
