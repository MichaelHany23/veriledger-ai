"""Week 1 Spike 1: Generate Arabic/English digital PDFs and verify pdfplumber + Arabic repair.

Run from repository root:
    python spikes/spike1_arabic_pdf.py
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import arabic_reshaper
import pdfplumber
from bidi.algorithm import get_display
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

# Allow running directly from repo root without installing the package globally.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.arabic_text import normalize_for_agreement, repair_pdf_text


@dataclass(frozen=True)
class SampleInvoice:
    filename: str
    title_ar: str
    supplier_ar: str
    tax_id: str
    invoice_number: str
    invoice_date: str
    po_number: str
    iban: str
    currency: str
    net_display: str
    vat_rate_display: str
    vat_display: str
    total_display: str
    expected_net: str
    expected_vat: str
    expected_total: str
    lines: tuple[tuple[str, str, str, str], ...]  # desc_ar, qty, unit_price, line_total


SAMPLES: tuple[SampleInvoice, ...] = (
    SampleInvoice(
        filename="spike1_eg_arabic.pdf",
        title_ar="فاتورة ضريبية",
        supplier_ar="شركة النيل للتوريدات الصناعية",
        tax_id="310-445-892",
        invoice_number="EG-2026-0101",
        invoice_date="2026-12-20",
        po_number="PO-EG-2026-0088",
        iban="EG380019000500000000263180002",
        currency="EGP",
        net_display="١٠٠٠٠٫٠٠",
        vat_rate_display="١٤٪",
        vat_display="١٤٠٠٫٠٠",
        total_display="١١٤٠٠٫٠٠",
        expected_net="10000.00",
        expected_vat="1400.00",
        expected_total="11400.00",
        lines=(
            ("مضخة مياه صناعية", "٢", "٣٥٠٠٫٠٠", "٧٠٠٠٫٠٠"),
            ("صمام ضغط عالي", "٣", "١٠٠٠٫٠٠", "٣٠٠٠٫٠٠"),
        ),
    ),
    SampleInvoice(
        filename="spike1_sa_arabic.pdf",
        title_ar="فاتورة ضريبية مبسطة",
        supplier_ar="مؤسسة الرياض للمعدات الكهربائية",
        tax_id="300987654300003",
        invoice_number="SA-2026-0205",
        invoice_date="2026-12-22",
        po_number="PO-SA-2026-0014",
        iban="SA0380000000608010167519",
        currency="SAR",
        net_display="2000.00",
        vat_rate_display="15%",
        vat_display="300.00",
        total_display="2300.00",
        expected_net="2000.00",
        expected_vat="300.00",
        expected_total="2300.00",
        lines=(
            ("كابل كهرباء نحاسي", "10", "150.00", "1500.00"),
            ("لوحة توزيع فرعية", "1", "500.00", "500.00"),
        ),
    ),
    SampleInvoice(
        filename="spike1_ae_bilingual.pdf",
        title_ar="فاتورة ضريبية - Tax Invoice",
        supplier_ar="شركة الخليج للأنظمة الذكية",
        tax_id="100456789000003",
        invoice_number="AE-2026-0309",
        invoice_date="2026-12-24",
        po_number="PO-AE-2026-0031",
        iban="AE070331234567890123456",
        currency="AED",
        net_display="٣٠٠٠٫٠٠",
        vat_rate_display="٥٪",
        vat_display="١٥٠٫٠٠",
        total_display="٣١٥٠٫٠٠",
        expected_net="3000.00",
        expected_vat="150.00",
        expected_total="3150.00",
        lines=(
            ("حساس حرارة صناعي", "٦", "٥٠٠٫٠٠", "٣٠٠٠٫٠٠"),
        ),
    ),
)


def _find_arabic_font() -> Path:
    candidates = [
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError("No Arabic-capable TrueType font found on this system.")


def _shape_rtl(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def generate_invoice_pdf(sample: SampleInvoice, output_path: Path, font_name: str) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output_path), pagesize=A4)
    width, height = A4

    c.setFont(font_name, 16)
    c.drawRightString(width - 40, height - 50, _shape_rtl(sample.title_ar))

    c.setFont(font_name, 11)
    y = height - 85
    header_rows = [
        ("المورد:", sample.supplier_ar, True),
        ("الرقم الضريبي:", sample.tax_id, False),
        ("رقم الفاتورة:", sample.invoice_number, False),
        ("تاريخ الفاتورة:", sample.invoice_date, False),
        ("رقم أمر الشراء:", sample.po_number, False),
        ("رقم الحساب البنكي:", sample.iban, False),
        ("العملة:", sample.currency, False),
    ]
    for label, value, value_is_rtl in header_rows:
        c.drawRightString(width - 40, y, _shape_rtl(label))
        display_val = _shape_rtl(value) if value_is_rtl else value
        c.drawRightString(width - 170, y, display_val)
        y -= 20

    # Line items table (RTL column order: Total, Unit Price, Qty, Description)
    table_data = [
        [
            _shape_rtl("الإجمالي"),
            _shape_rtl("سعر الوحدة"),
            _shape_rtl("الكمية"),
            _shape_rtl("الوصف"),
        ]
    ]
    for desc, qty, price, line_total in sample.lines:
        table_data.append(
            [
                _shape_rtl(line_total),
                _shape_rtl(price),
                _shape_rtl(qty),
                _shape_rtl(desc),
            ]
        )

    table = Table(table_data, colWidths=[95, 95, 70, 250])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    table.wrapOn(c, width - 80, y)
    table_height = len(table_data) * 24
    table.drawOn(c, 40, y - table_height - 15)

    totals_y = y - table_height - 55
    totals_rows = [
        f"الصافي: {sample.net_display}",
        f"نسبة الضريبة: {sample.vat_rate_display}",
        f"قيمة الضريبة: {sample.vat_display}",
        f"الإجمالي النهائي: {sample.total_display}",
    ]
    for row in totals_rows:
        c.drawRightString(width - 40, totals_y, _shape_rtl(row))
        totals_y -= 20

    c.showPage()
    c.save()


def verify_invoice_pdf(sample: SampleInvoice, pdf_path: Path) -> list[str]:
    failures: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        raw_text = "\n".join((page.extract_text() or "") for page in pdf.pages)
        tables = pdf.pages[0].extract_tables() or []

    repaired_text = repair_pdf_text(raw_text)
    norm_text = normalize_for_agreement(repaired_text)

    expected_checks = [
        ("supplier_ar", sample.supplier_ar),
        ("tax_id", sample.tax_id),
        ("invoice_number", sample.invoice_number),
        ("invoice_date", sample.invoice_date),
        ("po_number", sample.po_number),
        ("iban", sample.iban),
        ("currency", sample.currency),
        ("net", sample.expected_net),
        ("vat", sample.expected_vat),
        ("total", sample.expected_total),
    ]
    for desc, _, _, _ in sample.lines:
        expected_checks.append(("line_desc", desc))

    for label, expected in expected_checks:
        if normalize_for_agreement(expected) not in norm_text:
            failures.append(f"Missing {label}: expected '{expected}'")

    if not tables or len(tables[0]) != len(sample.lines) + 1:
        failures.append(
            f"Table row count mismatch: got {len(tables[0]) if tables else 0}, "
            f"expected {len(sample.lines) + 1}"
        )

    print(f"=== {sample.filename} ===")
    print("Repaired text preview:")
    for line in repaired_text.splitlines():
        print(f"  {line}")
    if failures:
        print("FAILURES:")
        for f in failures:
            print(f"  - {f}")
    else:
        print("STATUS: PASS (all Arabic strings, numbers, IBAN, and table rows matched)")
    print()
    return failures


def main() -> int:
    font_path = _find_arabic_font()
    font_name = "ArabicFont"
    pdfmetrics.registerFont(TTFont(font_name, str(font_path)))
    print(f"Using font: {font_path}\n")

    out_dir = REPO_ROOT / "spikes" / "out"
    total_failures = 0
    for sample in SAMPLES:
        pdf_path = out_dir / sample.filename
        generate_invoice_pdf(sample, pdf_path, font_name)
        failures = verify_invoice_pdf(sample, pdf_path)
        total_failures += len(failures)

    if total_failures == 0:
        print(f"ALL {len(SAMPLES)} ARABIC PDF SPIKE CHECKS PASSED.")
        return 0
    print(f"SPIKE FAILED with {total_failures} error(s).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
