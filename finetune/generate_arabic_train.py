"""Phase 5 — Task 5.1: Generate 2,000 synthetic Arabic scanned invoice pages for QLoRA training.

Strictly uses ONLY development/training layouts (DEV_MODERN_BAR, DEV_CLASSIC_BOX,
DEV_COMPACT_GRID) so held-out test layouts (TEST_EXECUTIVE_SPLIT, TEST_MINIMAL_STRIPE)
never leak into training.

Outputs:
    data/finetune/arabic_train/images/train_0001.png ... train_2000.png
    data/finetune/arabic_train/train_manifest.jsonl (1,900 train + 100 val)

Usage:
    .venv\\Scripts\\python.exe finetune\\generate_arabic_train.py --count 2000 --seed 5050
"""

from __future__ import annotations

import argparse
import io
import json
import random
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import arabic_reshaper
import pypdfium2 as pdfium
from bidi.algorithm import get_display
from PIL import ImageEnhance, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = REPO_ROOT / "data" / "finetune" / "arabic_train"
TRAIN_LAYOUTS = ("DEV_MODERN_BAR", "DEV_CLASSIC_BOX", "DEV_COMPACT_GRID")
TWO_PLACES = Decimal("0.01")
_WESTERN_TO_ARABIC = str.maketrans("0123456789.%", "٠١٢٣٤٥٦٧٨٩٫٪")

AR_SUPPLIERS = (
    ("شركة النيل للتوريدات الصناعية", "EG", "EGP", Decimal("0.14")),
    ("شركة الدلتا للمعدات الهندسية", "EG", "EGP", Decimal("0.14")),
    ("شركة الإسكندرية للمستلزمات الطبية", "EG", "EGP", Decimal("0.14")),
    ("مجموعة القاهرة للأنظمة المتكاملة", "EG", "EGP", Decimal("0.14")),
    ("شركة المعادي للتجارة والتوزيع", "EG", "EGP", Decimal("0.14")),
    ("مؤسسة الرياض للأنظمة الكهربائية", "SA", "SAR", Decimal("0.15")),
    ("شركة جدة للتحكم الدقيق", "SA", "SAR", Decimal("0.15")),
    ("شركة الدمام للتوريدات الفنية", "SA", "SAR", Decimal("0.15")),
    ("مؤسسة الخبر للمعدات الصناعية", "SA", "SAR", Decimal("0.15")),
    ("شركة الخليج للحلول الذكية", "AE", "AED", Decimal("0.05")),
    ("شركة الإمارات لمعدات اللوجستيات", "AE", "AED", Decimal("0.05")),
    ("مجموعة دبي للتقنيات الحديثة", "AE", "AED", Decimal("0.05")),
    ("شركة أبوظبي للأجهزة والمستشعرات", "AE", "AED", Decimal("0.05")),
)

AR_ITEMS = (
    ("PUMP-100", "مضخة مياه صناعية"),
    ("VALV-200", "صمام ضغط عالي"),
    ("MTR-300", "محرك كهربائي ثلاثي الطور"),
    ("BRG-310", "طقم رولمان بلي صناعي"),
    ("MED-401", "طقم تشخيص طبي معقم"),
    ("LAB-402", "قفازات حماية معملية"),
    ("CBL-101", "كابل كهرباء نحاسي"),
    ("PNL-102", "لوحة توزيع فرعية"),
    ("PLC-201", "وحدة توسعة تحكم منطقي"),
    ("SNS-301", "حساس حرارة صناعي"),
    ("GTW-302", "بوابة اتصال صناعية"),
    ("PAL-303", "رافعة طبالي يدوية"),
    ("FLT-410", "فلتر هواء صناعي عالي الكفاءة"),
    ("UPS-520", "وحدة طاقة احتياطية"),
    ("GEN-615", "منظم جهد كهربائي"),
)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _shape_rtl(text: str) -> str:
    return get_display(arabic_reshaper.reshape(text))


def _fmt_num(val: str, arabic_digits: bool) -> str:
    return val.translate(_WESTERN_TO_ARABIC) if arabic_digits else val


def _find_arabic_font() -> Path:
    for candidate in (
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\tahoma.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf"),
    ):
        if candidate.exists():
            return candidate
    raise FileNotFoundError("No Arabic-capable TrueType font found.")


def _random_tax_id(country: str, rng: random.Random) -> str:
    if country == "EG":
        return f"{rng.randint(100, 999)}-{rng.randint(100, 999)}-{rng.randint(100, 999)}"
    if country == "SA":
        return f"300{rng.randint(1000000, 9999999)}00003"
    return f"100{rng.randint(1000000, 9999999)}00003"


def _random_iban(country: str, rng: random.Random) -> str:
    if country == "EG":
        digits = "".join(str(rng.randint(0, 9)) for _ in range(27))
        return f"EG{digits}"
    if country == "SA":
        digits = "".join(str(rng.randint(0, 9)) for _ in range(22))
        return f"SA{digits}"
    digits = "".join(str(rng.randint(0, 9)) for _ in range(21))
    return f"AE{digits}"


def _palette(layout: str) -> tuple[colors.Color, colors.Color]:
    if layout == "DEV_MODERN_BAR":
        return colors.HexColor("#0f172a"), colors.HexColor("#e2e8f0")
    if layout == "DEV_CLASSIC_BOX":
        return colors.HexColor("#1e3a5f"), colors.HexColor("#f1f5f9")
    return colors.HexColor("#14532d"), colors.HexColor("#ecfdf5")


def _render_one(task: tuple[int, int, str, str]) -> dict[str, Any]:
    idx, seed, img_dir_str, font_path_str = task
    rng = random.Random(seed + idx * 7919)
    font_name = "VLTrainArabic"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, font_path_str))

    supplier_name, country, currency, vat_rate = rng.choice(AR_SUPPLIERS)
    layout = TRAIN_LAYOUTS[(idx - 1) % len(TRAIN_LAYOUTS)]
    use_arabic_digits = rng.random() < 0.45
    degrade_heavy = rng.random() < 0.20

    tax_id = _random_tax_id(country, rng)
    iban = _random_iban(country, rng)
    inv_date = date(2025, 1, 1) + timedelta(days=rng.randint(0, 720))
    due_date = inv_date + timedelta(days=rng.choice((15, 30, 45, 60)))
    inv_sep = rng.choice(("-", "-", "/"))
    inv_num = f"{country}{inv_sep}TRN{inv_sep}{idx:05d}"
    po_num = f"PO-{country}-{inv_date.year}-{rng.randint(1000, 9999)}"

    n_lines = rng.randint(1, 3)
    chosen_items = rng.sample(AR_ITEMS, k=n_lines)
    lines_json: list[dict[str, Any]] = []
    net = Decimal("0.00")
    for code, desc in chosen_items:
        qty = rng.randint(1, 25)
        unit_price = _q2(Decimal(rng.randint(50, 4500)))
        lt = _q2(Decimal(qty) * unit_price)
        net += lt
        lines_json.append(
            {
                "item_code": code,
                "description": desc,
                "quantity": qty,
                "unit_price": float(unit_price),
                "line_total": float(lt),
            }
        )

    vat_amount = _q2(net * vat_rate)
    total = _q2(net + vat_amount)
    vat_pct = int(vat_rate * 100)

    # Render digital PDF in memory
    pdf_buf = io.BytesIO()
    accent, header_bg = _palette(layout)
    c = canvas.Canvas(pdf_buf, pagesize=A4)
    w, h = A4

    if layout == "DEV_MODERN_BAR":
        c.setFillColor(accent)
        c.rect(0, h - 70, w, 70, fill=1, stroke=0)
        c.setFillColor(colors.white)
    else:
        c.setStrokeColor(accent)
        c.setLineWidth(2)
        c.line(40, h - 68, w - 40, h - 68)
        c.setFillColor(accent)

    c.setFont(font_name, 16)
    c.drawRightString(w - 40, h - 45, _shape_rtl("فاتورة ضريبية"))
    c.setFillColor(colors.black)
    c.setFont(font_name, 10.5)

    y = h - 98
    header_rows = (
        ("المورد:", supplier_name, True),
        ("الرقم الضريبي:", tax_id, False),
        ("رقم الفاتورة:", inv_num, False),
        ("تاريخ الفاتورة:", inv_date.isoformat(), False),
        ("تاريخ الاستحقاق:", due_date.isoformat(), False),
        ("رقم أمر الشراء:", po_num, False),
        ("رقم الحساب البنكي:", iban, False),
        ("العملة:", currency, False),
    )
    for label, val, is_rtl in header_rows:
        c.drawRightString(w - 40, y, _shape_rtl(label))
        c.drawRightString(w - 175, y, _shape_rtl(val) if is_rtl else val)
        y -= 20

    table_data = [
        [
            _shape_rtl("الإجمالي"),
            _shape_rtl("سعر الوحدة"),
            _shape_rtl("الكمية"),
            _shape_rtl("الوصف"),
            _shape_rtl("الكود"),
        ]
    ]
    for ln in lines_json:
        table_data.append(
            [
                _fmt_num(f"{ln['line_total']:.2f}", use_arabic_digits),
                _fmt_num(f"{ln['unit_price']:.2f}", use_arabic_digits),
                _fmt_num(str(ln["quantity"]), use_arabic_digits),
                _shape_rtl(ln["description"]),
                ln["item_code"],
            ]
        )

    table = Table(table_data, colWidths=[90, 90, 60, 195, 80])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), font_name),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("BACKGROUND", (0, 0), (-1, 0), header_bg),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    table_h = len(table_data) * 23
    table.wrapOn(c, w - 80, y)
    table.drawOn(c, 40, y - table_h - 15)

    ty = y - table_h - 50
    totals = (
        ("الصافي:", _fmt_num(f"{net:.2f}", use_arabic_digits)),
        ("نسبة الضريبة:", _fmt_num(f"{vat_pct}%", use_arabic_digits)),
        ("قيمة الضريبة:", _fmt_num(f"{vat_amount:.2f}", use_arabic_digits)),
        ("الإجمالي النهائي:", _fmt_num(f"{total:.2f}", use_arabic_digits)),
    )
    for label, val in totals:
        c.drawRightString(w - 40, ty, _shape_rtl(label))
        c.drawRightString(w - 175, ty, _shape_rtl(val) if use_arabic_digits else val)
        ty -= 20

    c.showPage()
    c.save()

    # Rasterize to simulated scan PNG capped at 896x896 (matching QLoRA VRAM budget)
    pdf_doc = pdfium.PdfDocument(pdf_buf.getvalue())
    img = pdf_doc[0].render(scale=180 / 72).to_pil().convert("RGB")
    pdf_doc.close()

    if degrade_heavy:
        angle = rng.uniform(-2.2, 2.2)
        img = img.rotate(angle, expand=True, fillcolor=(236, 233, 226))
        img = img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(1.0, 1.7)))
        img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.58, 0.78))
    else:
        angle = rng.uniform(-1.0, 1.0)
        img = img.rotate(angle, expand=True, fillcolor=(246, 245, 240))
        img = img.filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.25, 0.65)))
        img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.85, 0.98))

    img.thumbnail((896, 896))
    img_path = Path(img_dir_str) / f"train_{idx:04d}.png"
    img.save(img_path, format="PNG", optimize=True)

    target = {
        "supplier_name": supplier_name,
        "supplier_tax_id": tax_id,
        "invoice_number": inv_num,
        "invoice_date": inv_date.isoformat(),
        "due_date": due_date.isoformat(),
        "currency": currency,
        "po_number": po_num,
        "iban": iban,
        "net": float(net),
        "vat_rate": vat_pct,
        "vat_amount": float(vat_amount),
        "total": float(total),
        "lines": lines_json,
    }

    return {
        "id": f"train_{idx:04d}",
        "split": "val" if idx > 1900 else "train",
        "layout": layout,
        "country_code": country,
        "use_arabic_digits": use_arabic_digits,
        "degrade_heavy": degrade_heavy,
        "image_path": img_path.relative_to(REPO_ROOT).as_posix(),
        "target": target,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Arabic scanned training pages.")
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=5050)
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()

    img_dir = OUT_ROOT / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    font_path = str(_find_arabic_font())

    tasks = [(i, args.seed, str(img_dir), font_path) for i in range(1, args.count + 1)]
    records: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, rec in enumerate(pool.map(_render_one, tasks, chunksize=20), start=1):
            records.append(rec)
            if i % 250 == 0 or i == args.count:
                print(f"Generated {i}/{args.count} Arabic scanned training pages...", flush=True)

    manifest_path = OUT_ROOT / "train_manifest.jsonl"
    with manifest_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    layouts = sorted({r["layout"] for r in records})
    assert all(ly.startswith("DEV_") for ly in layouts), f"Test layout leakage: {layouts}"
    ar_dig = sum(1 for r in records if r["use_arabic_digits"])
    heavy = sum(1 for r in records if r["degrade_heavy"])
    print(
        json.dumps(
            {
                "total": len(records),
                "train": sum(1 for r in records if r["split"] == "train"),
                "val": sum(1 for r in records if r["split"] == "val"),
                "arabic_digits": ar_dig,
                "heavy_degrade": heavy,
                "layouts": layouts,
                "manifest": str(manifest_path.relative_to(REPO_ROOT)),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
