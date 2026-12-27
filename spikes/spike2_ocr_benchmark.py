"""Week 1 Spike 2: Benchmark Reader B OCR candidates on 10 Arabic & English invoice pages.

Candidates:
  1. Tesseract (ara+eng) via pytesseract
  2. Nuqta Arabic OCR 0.8B via local Ollama (hf.co/SalahALHaismawi/Nuqta-Arabic-OCR-0.8B-GGUF:Q4_K_M)

Measures:
  - 9-field agreement recall (exact fields required by Section 2.1 of the build spec):
    tax_id, invoice_number, invoice_date, currency, net, vat, total, po_number, iban
  - Arabic vs English accuracy, Digital-render vs Simulated-scan accuracy
  - Average & total seconds per page
  - GPU VRAM usage (MiB via nvidia-smi)

Run from repository root:
    .venv\\Scripts\\python.exe spikes\\spike2_ocr_benchmark.py
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import arabic_reshaper
import httpx
import pypdfium2 as pdfium
import pytesseract
from bidi.algorithm import get_display
from PIL import Image, ImageEnhance, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.arabic_text import normalize_for_agreement

OLLAMA_BASE_URL = "http://localhost:11434"
NUQTA_MODEL = "hf.co/SalahALHaismawi/Nuqta-Arabic-OCR-0.8B-GGUF:Q4_K_M"
TESSERACT_EXE = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
TESSDATA_DIR = REPO_ROOT / "spikes" / "tessdata"


@dataclass(frozen=True)
class BenchInvoice:
    doc_id: str
    lang: str  # "ar" or "en"
    simulated_scan: bool
    supplier: str
    tax_id: str
    invoice_number: str
    invoice_date: str
    po_number: str
    iban: str
    currency: str
    net: str
    vat_rate: str
    vat: str
    total: str
    use_arabic_digits: bool = False


INVOICES: tuple[BenchInvoice, ...] = (
    # 5 Arabic invoices (3 clean renders, 2 simulated scans)
    BenchInvoice(
        doc_id="ar_01_eg_clean",
        lang="ar",
        simulated_scan=False,
        supplier="شركة النيل للتوريدات الصناعية",
        tax_id="310-445-892",
        invoice_number="EG-2026-1001",
        invoice_date="2026-12-01",
        po_number="PO-EG-2026-0101",
        iban="EG380019000500000000263180002",
        currency="EGP",
        net="10000.00",
        vat_rate="14%",
        vat="1400.00",
        total="11400.00",
        use_arabic_digits=False,
    ),
    BenchInvoice(
        doc_id="ar_02_eg_arabic_digits_clean",
        lang="ar",
        simulated_scan=False,
        supplier="شركة الدلتا للمعدات الهندسية",
        tax_id="412-889-104",
        invoice_number="EG-2026-1002",
        invoice_date="2026-12-03",
        po_number="PO-EG-2026-0102",
        iban="EG800002000156789012345678901",
        currency="EGP",
        net="25000.00",
        vat_rate="14%",
        vat="3500.00",
        total="28500.00",
        use_arabic_digits=True,
    ),
    BenchInvoice(
        doc_id="ar_03_sa_clean",
        lang="ar",
        simulated_scan=False,
        supplier="مؤسسة الرياض للأنظمة الكهربائية",
        tax_id="300987654300003",
        invoice_number="SA-2026-2003",
        invoice_date="2026-12-05",
        po_number="PO-SA-2026-0203",
        iban="SA0380000000608010167519",
        currency="SAR",
        net="2000.00",
        vat_rate="15%",
        vat="300.00",
        total="2300.00",
    ),
    BenchInvoice(
        doc_id="ar_04_eg_scan",
        lang="ar",
        simulated_scan=True,
        supplier="شركة الإسكندرية للتجارة والتوريد",
        tax_id="519-223-771",
        invoice_number="EG-2026-1004",
        invoice_date="2026-12-08",
        po_number="PO-EG-2026-0104",
        iban="EG210003000400000000112233445",
        currency="EGP",
        net="15000.00",
        vat_rate="14%",
        vat="2100.00",
        total="17100.00",
    ),
    BenchInvoice(
        doc_id="ar_05_ae_scan",
        lang="ar",
        simulated_scan=True,
        supplier="شركة الخليج للحلول التقنية",
        tax_id="100456789000003",
        invoice_number="AE-2026-3005",
        invoice_date="2026-12-10",
        po_number="PO-AE-2026-0305",
        iban="AE070331234567890123456",
        currency="AED",
        net="3000.00",
        vat_rate="5%",
        vat="150.00",
        total="3150.00",
    ),
    # 5 English invoices (3 clean renders, 2 simulated scans)
    BenchInvoice(
        doc_id="en_06_eg_clean",
        lang="en",
        simulated_scan=False,
        supplier="Nile Industrial Supplies Ltd",
        tax_id="310-445-892",
        invoice_number="INV-EG-2026-5006",
        invoice_date="2026-12-11",
        po_number="PO-EG-2026-0506",
        iban="EG380019000500000000263180002",
        currency="EGP",
        net="18500.00",
        vat_rate="14%",
        vat="2590.00",
        total="21090.00",
    ),
    BenchInvoice(
        doc_id="en_07_sa_clean",
        lang="en",
        simulated_scan=False,
        supplier="Riyadh Precision Controls LLC",
        tax_id="300112233400003",
        invoice_number="INV-SA-2026-5007",
        invoice_date="2026-12-12",
        po_number="PO-SA-2026-0507",
        iban="SA4420000001234567899911",
        currency="SAR",
        net="2800.00",
        vat_rate="15%",
        vat="420.00",
        total="3220.00",
    ),
    BenchInvoice(
        doc_id="en_08_ae_clean",
        lang="en",
        simulated_scan=False,
        supplier="Emirates Logistics Equipment FZCO",
        tax_id="100998877600003",
        invoice_number="INV-AE-2026-5008",
        invoice_date="2026-12-14",
        po_number="PO-AE-2026-0508",
        iban="AE120260001015544332211",
        currency="AED",
        net="3400.00",
        vat_rate="5%",
        vat="170.00",
        total="3570.00",
    ),
    BenchInvoice(
        doc_id="en_09_eg_scan",
        lang="en",
        simulated_scan=True,
        supplier="Cairo Hydraulics Engineering SAE",
        tax_id="622-901-334",
        invoice_number="INV-EG-2026-5009",
        invoice_date="2026-12-16",
        po_number="PO-EG-2026-0509",
        iban="EG150004000200000000998877665",
        currency="EGP",
        net="32000.00",
        vat_rate="14%",
        vat="4480.00",
        total="36480.00",
    ),
    BenchInvoice(
        doc_id="en_10_ae_scan",
        lang="en",
        simulated_scan=True,
        supplier="Gulf Industrial Valves Trading",
        tax_id="100776655400003",
        invoice_number="INV-AE-2026-5010",
        invoice_date="2026-12-18",
        po_number="PO-AE-2026-0510",
        iban="AE890330000019181716151",
        currency="AED",
        net="2600.00",
        vat_rate="5%",
        vat="130.00",
        total="2730.00",
    ),
)

_WESTERN_TO_ARABIC = str.maketrans("0123456789.%", "٠١٢٣٤٥٦٧٨٩٫٪")


def _to_display_num(value: str, use_arabic_digits: bool) -> str:
    return value.translate(_WESTERN_TO_ARABIC) if use_arabic_digits else value


def _shape_rtl(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def _find_font() -> Path:
    for candidate in (
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ):
        if candidate.exists():
            return candidate
    raise FileNotFoundError("No Arabic-capable TrueType font found.")


def _generate_pdf(inv: BenchInvoice, out_pdf: Path, font_name: str) -> None:
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(out_pdf), pagesize=A4)
    w, h = A4

    if inv.lang == "ar":
        c.setFont(font_name, 16)
        c.drawRightString(w - 40, h - 50, _shape_rtl("فاتورة ضريبية"))
        c.setFont(font_name, 11)
        y = h - 85
        rows = [
            ("المورد:", inv.supplier, True),
            ("الرقم الضريبي:", inv.tax_id, False),
            ("رقم الفاتورة:", inv.invoice_number, False),
            ("تاريخ الفاتورة:", inv.invoice_date, False),
            ("رقم أمر الشراء:", inv.po_number, False),
            ("رقم الحساب البنكي:", inv.iban, False),
            ("العملة:", inv.currency, False),
        ]
        for label, val, is_rtl in rows:
            c.drawRightString(w - 40, y, _shape_rtl(label))
            c.drawRightString(w - 170, y, _shape_rtl(val) if is_rtl else val)
            y -= 22

        table_data = [
            [_shape_rtl("الإجمالي"), _shape_rtl("سعر الوحدة"), _shape_rtl("الكمية"), _shape_rtl("الوصف")],
            [
                _shape_rtl(_to_display_num(inv.net, inv.use_arabic_digits)),
                _shape_rtl(_to_display_num(inv.net, inv.use_arabic_digits)),
                _shape_rtl(_to_display_num("1", inv.use_arabic_digits)),
                _shape_rtl("توريد معدات صناعية"),
            ],
        ]
        table = Table(table_data, colWidths=[110, 110, 70, 220])
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), font_name),
                    ("FONTSIZE", (0, 0), (-1, -1), 10),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ]
            )
        )
        table.wrapOn(c, w - 80, y)
        table.drawOn(c, 40, y - 65)

        ty = y - 105
        totals = [
            ("الصافي:", _to_display_num(inv.net, inv.use_arabic_digits)),
            ("نسبة الضريبة:", _to_display_num(inv.vat_rate, inv.use_arabic_digits)),
            ("قيمة الضريبة:", _to_display_num(inv.vat, inv.use_arabic_digits)),
            ("الإجمالي النهائي:", _to_display_num(inv.total, inv.use_arabic_digits)),
        ]
        for label, val in totals:
            c.drawRightString(w - 40, ty, _shape_rtl(label))
            c.drawRightString(w - 170, ty, _shape_rtl(val) if inv.use_arabic_digits else val)
            ty -= 22
    else:
        c.setFont(font_name, 16)
        c.drawString(40, h - 50, "TAX INVOICE")
        c.setFont(font_name, 11)
        y = h - 85
        rows = [
            ("Supplier:", inv.supplier),
            ("Tax ID:", inv.tax_id),
            ("Invoice Number:", inv.invoice_number),
            ("Invoice Date:", inv.invoice_date),
            ("PO Number:", inv.po_number),
            ("Bank IBAN:", inv.iban),
            ("Currency:", inv.currency),
        ]
        for label, val in rows:
            c.drawString(40, y, label)
            c.drawString(165, y, val)
            y -= 22

        table_data = [
            ["Description", "Qty", "Unit Price", "Line Total"],
            ["Industrial Equipment Supply", "1", inv.net, inv.net],
        ]
        table = Table(table_data, colWidths=[230, 60, 110, 110])
        table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, -1), font_name),
                    ("FONTSIZE", (0, 0), (-1, -1), 10),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ]
            )
        )
        table.wrapOn(c, w - 80, y)
        table.drawOn(c, 40, y - 65)

        ty = y - 105
        for label, val in (
            ("Net Amount:", inv.net),
            ("VAT Rate:", inv.vat_rate),
            ("VAT Amount:", inv.vat),
            ("Grand Total:", inv.total),
        ):
            c.drawString(40, ty, label)
            c.drawString(165, ty, val)
            ty -= 22

    c.showPage()
    c.save()


def _render_pdf_to_image(pdf_path: Path, simulated_scan: bool) -> Image.Image:
    doc = pdfium.PdfDocument(str(pdf_path))
    page = doc[0]
    bitmap = page.render(scale=200 / 72)
    img = bitmap.to_pil().convert("RGB")
    doc.close()

    if simulated_scan:
        # Mild skew, slight blur, and paper-like contrast reduction.
        img = img.rotate(0.8, expand=True, fillcolor=(245, 244, 240))
        img = img.filter(ImageFilter.GaussianBlur(radius=0.5))
        img = ImageEnhance.Contrast(img).enhance(0.88)
    return img


def _gpu_vram_mib() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        return int(out.splitlines()[0])
    except (OSError, subprocess.SubprocessError, ValueError):
        return -1


def _score_fields(inv: BenchInvoice, ocr_text: str) -> tuple[int, int, list[str]]:
    norm = normalize_for_agreement(ocr_text)
    norm_compact = norm.replace(" ", "")
    expected = {
        "tax_id": inv.tax_id,
        "invoice_number": inv.invoice_number,
        "invoice_date": inv.invoice_date,
        "currency": inv.currency,
        "net": inv.net,
        "vat": inv.vat,
        "total": inv.total,
        "po_number": inv.po_number,
        "iban": inv.iban,
    }
    missed: list[str] = []
    for key, val in expected.items():
        nv = normalize_for_agreement(val)
        # Allow minor spacing differences inside IBANs or hyphenated codes.
        if nv not in norm and nv.replace(" ", "") not in norm_compact:
            missed.append(f"{key}={val}")
    return len(expected) - len(missed), len(expected), missed


def _run_tesseract(img: Image.Image) -> tuple[str, float]:
    pytesseract.pytesseract.tesseract_cmd = str(TESSERACT_EXE)
    # Pure-ASCII relative path without quotes (Windows Tesseract treats quotes literally).
    tessdata_rel = TESSDATA_DIR.relative_to(Path.cwd()).as_posix()
    config = f"--tessdata-dir {tessdata_rel} --oem 1 --psm 6"
    t0 = time.perf_counter()
    text = pytesseract.image_to_string(img, lang="ara+eng", config=config)
    return text, time.perf_counter() - t0


def _run_ollama_ocr(img: Image.Image, client: httpx.Client, model_name: str) -> tuple[str, float]:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    payload = {
        "model": model_name,
        "stream": False,
        "think": False,
        "keep_alive": "5m",
        "options": {"temperature": 0, "num_predict": 1024},
        "messages": [
            {
                "role": "user",
                "content": "Extract all text, numbers, dates, codes, and IBAN from this invoice image verbatim.",
                "images": [b64],
            }
        ],
    }
    t0 = time.perf_counter()
    resp = client.post(f"{OLLAMA_BASE_URL}/api/chat", json=payload, timeout=180.0)
    resp.raise_for_status()
    elapsed = time.perf_counter() - t0
    data = resp.json()
    return data.get("message", {}).get("content", ""), elapsed


def _unload_ollama_model(client: httpx.Client, model: str) -> None:
    try:
        client.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={"model": model, "keep_alive": 0},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        print(f"  [warn] failed to unload {model}: {exc}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--engines",
        nargs="+",
        default=["tesseract", "nuqta"],
        choices=["tesseract", "nuqta", "ollama"],
        help="Which OCR candidate(s) to benchmark.",
    )
    parser.add_argument("--ollama-model", default=NUQTA_MODEL, help="Ollama model tag for --engines ollama.")
    args = parser.parse_args()

    font_path = _find_font()
    pdfmetrics.registerFont(TTFont("BenchFont", str(font_path)))

    out_dir = REPO_ROOT / "spikes" / "out" / "spike2"
    out_dir.mkdir(parents=True, exist_ok=True)

    images: list[tuple[BenchInvoice, Image.Image]] = []
    for inv in INVOICES:
        pdf_path = out_dir / f"{inv.doc_id}.pdf"
        _generate_pdf(inv, pdf_path, "BenchFont")
        img = _render_pdf_to_image(pdf_path, inv.simulated_scan)
        img.save(out_dir / f"{inv.doc_id}.png")
        images.append((inv, img))

    results_json_path = REPO_ROOT / "evals" / "spike2_ocr_results.json"
    results: dict[str, dict] = {}
    if results_json_path.exists():
        results = json.loads(results_json_path.read_text(encoding="utf-8"))

    # 1. Benchmark Tesseract (ara+eng)
    if "tesseract" in args.engines:
        print("=== Running Candidate 1: Tesseract (ara+eng) ===")
        vram_before = _gpu_vram_mib()
        tess_records = []
        for inv, img in images:
            text, sec = _run_tesseract(img)
            hits, total, missed = _score_fields(inv, text)
            tess_records.append(
                {
                    "doc_id": inv.doc_id,
                    "lang": inv.lang,
                    "scan": inv.simulated_scan,
                    "hits": hits,
                    "total": total,
                    "sec": sec,
                    "missed": missed,
                }
            )
            print(f"  {inv.doc_id:28s} | {hits}/{total} | {sec:5.2f}s | missed={missed}")
        vram_after = _gpu_vram_mib()
        results["tesseract"] = {
            "label": "Tesseract (`ara+eng`)",
            "records": tess_records,
            "vram_before_mib": vram_before,
            "vram_peak_mib": max(vram_before, vram_after),
        }

    # 2. Benchmark Ollama vision/OCR candidate
    ollama_targets: list[tuple[str, str, str]] = []
    if "nuqta" in args.engines:
        ollama_targets.append(("nuqta_0.8b", "Nuqta Arabic OCR 0.8B (Q4_K_M)", NUQTA_MODEL))
    if "ollama" in args.engines:
        ollama_targets.append((args.ollama_model, f"Ollama (`{args.ollama_model}`)", args.ollama_model))

    for key, label, model_name in ollama_targets:
        print(f"\n=== Running Candidate: {label} ===")
        records = []
        vram_peak = _gpu_vram_mib()
        with httpx.Client() as client:
            for inv, img in images:
                text, sec = _run_ollama_ocr(img, client, model_name)
                vram_now = _gpu_vram_mib()
                vram_peak = max(vram_peak, vram_now)
                hits, total, missed = _score_fields(inv, text)
                records.append(
                    {
                        "doc_id": inv.doc_id,
                        "lang": inv.lang,
                        "scan": inv.simulated_scan,
                        "hits": hits,
                        "total": total,
                        "sec": sec,
                        "missed": missed,
                    }
                )
                print(
                    f"  {inv.doc_id:28s} | {hits}/{total} | {sec:5.2f}s | "
                    f"vram={vram_now}MiB | missed={missed}"
                )
            _unload_ollama_model(client, model_name)
        results[key] = {
            "label": label,
            "records": records,
            "vram_peak_mib": vram_peak,
        }

    # Summarize and write evals/spike2_ocr_results.md
    summary_lines = [
        "# Week 1 Spike 2: Reader B OCR Candidate Benchmark",
        "",
        (
            "Tested on 10 rendered invoice pages (5 Arabic, 5 English; 6 clean renders, "
            "4 simulated scans) across all 9 required agreement fields (`tax_id`, "
            "`invoice_number`, `invoice_date`, `currency`, `net`, `vat`, `total`, "
            "`po_number`, `iban`)."
        ),
        "",
        "| Candidate | Overall Field Recall | Arabic Recall | English Recall | Clean Recall | Scan Recall | Avg Sec / Page | Peak GPU VRAM (MiB) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for key, entry in results.items():
        label = entry.get("label", key)
        recs = entry["records"]
        tot_h = sum(r["hits"] for r in recs)
        tot_n = sum(r["total"] for r in recs)
        ar_h = sum(r["hits"] for r in recs if r["lang"] == "ar")
        ar_n = sum(r["total"] for r in recs if r["lang"] == "ar")
        en_h = sum(r["hits"] for r in recs if r["lang"] == "en")
        en_n = sum(r["total"] for r in recs if r["lang"] == "en")
        cl_h = sum(r["hits"] for r in recs if not r["scan"])
        cl_n = sum(r["total"] for r in recs if not r["scan"])
        sc_h = sum(r["hits"] for r in recs if r["scan"])
        sc_n = sum(r["total"] for r in recs if r["scan"])
        avg_s = sum(r["sec"] for r in recs) / len(recs)
        vram = entry["vram_peak_mib"]
        summary_lines.append(
            f"| {label} | {tot_h}/{tot_n} ({100*tot_h/tot_n:.1f}%) | "
            f"{ar_h}/{ar_n} ({100*ar_h/ar_n:.1f}%) | {en_h}/{en_n} ({100*en_h/en_n:.1f}%) | "
            f"{cl_h}/{cl_n} ({100*cl_h/cl_n:.1f}%) | {sc_h}/{sc_n} ({100*sc_h/sc_n:.1f}%) | "
            f"{avg_s:.2f}s | {vram} |"
        )

    report_path = REPO_ROOT / "evals" / "spike2_ocr_results.md"
    report_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    results_json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nReport written to {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
