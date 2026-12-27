"""Idempotent seed data for VeriLedger (قَيد): users, vendors, POs, GRNs, and GRN ledger entries.

All companies, tax IDs, and IBANs are 100% fictitious.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import bcrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AuditEvent,
    GoodsReceipt,
    GRNLine,
    JournalEntry,
    JournalLine,
    POLine,
    PurchaseOrder,
    User,
    Vendor,
)
from app.db.session import SessionLocal

TWO_PLACES = Decimal("0.01")


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def _hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


SEED_USERS = [
    ("admin@veriledger.local", "VeriLedger Admin", "Admin123!", "admin"),
    ("reviewer@veriledger.local", "AP Reviewer", "Reviewer123!", "reviewer"),
]

# 9 fictitious vendors across Egypt (EG), Saudi Arabia (SA), and UAE (AE)
SEED_VENDORS = [
    {
        "code": "V-EG-001",
        "name_en": "Nile Industrial Supplies SAE",
        "name_ar": "شركة النيل للتوريدات الصناعية",
        "tax_id": "310-445-892",
        "country_code": "EG",
        "currency": "EGP",
        "iban": "EG380019000500000000263180002",
        "status": "APPROVED",
    },
    {
        "code": "V-EG-002",
        "name_en": "Delta Engineering Equipment Co.",
        "name_ar": "شركة الدلتا للمعدات الهندسية",
        "tax_id": "412-889-104",
        "country_code": "EG",
        "currency": "EGP",
        "iban": "EG800002000156789012345678901",
        "status": "APPROVED",
    },
    {
        "code": "V-EG-003",
        "name_en": "Alexandria Medical & Lab Supplies",
        "name_ar": "شركة الإسكندرية للمستلزمات الطبية",
        "tax_id": "519-223-771",
        "country_code": "EG",
        "currency": "EGP",
        "iban": "EG210003000400000000112233445",
        "status": "APPROVED",
    },
    {
        "code": "V-EG-004",
        "name_en": "Cairo Hydraulics Trading (Pending)",
        "name_ar": "شركة القاهرة للهيدروليك",
        "tax_id": "622-901-334",
        "country_code": "EG",
        "currency": "EGP",
        "iban": "EG150004000200000000998877665",
        "status": "PENDING",
    },
    {
        "code": "V-SA-001",
        "name_en": "Riyadh Electrical Systems Est.",
        "name_ar": "مؤسسة الرياض للأنظمة الكهربائية",
        "tax_id": "300987654300003",
        "country_code": "SA",
        "currency": "SAR",
        "iban": "SA0380000000608010167519",
        "status": "APPROVED",
    },
    {
        "code": "V-SA-002",
        "name_en": "Jeddah Precision Controls LLC",
        "name_ar": "شركة جدة للتحكم الدقيق",
        "tax_id": "300112233400003",
        "country_code": "SA",
        "currency": "SAR",
        "iban": "SA4420000001234567899911",
        "status": "APPROVED",
    },
    {
        "code": "V-AE-001",
        "name_en": "Gulf Smart Solutions FZCO",
        "name_ar": "شركة الخليج للحلول الذكية",
        "tax_id": "100456789000003",
        "country_code": "AE",
        "currency": "AED",
        "iban": "AE070331234567890123456",
        "status": "APPROVED",
    },
    {
        "code": "V-AE-002",
        "name_en": "Emirates Logistics Equipment LLC",
        "name_ar": "شركة الإمارات لمعدات اللوجستيات",
        "tax_id": "100998877600003",
        "country_code": "AE",
        "currency": "AED",
        "iban": "AE120260001015544332211",
        "status": "APPROVED",
    },
    {
        "code": "V-EG-005",
        "name_en": "Suspended Parts Vendor Ltd",
        "name_ar": "شركة قطع الغيار الموقوفة",
        "tax_id": "777-000-999",
        "country_code": "EG",
        "currency": "EGP",
        "iban": "EG990001000100000000000000001",
        "status": "BLOCKED",
    },
]

# Purchase Orders + Lines + optional GRN fraction (1.0=full, 0.5=partial, 0.0=no GRN)
SEED_POS = [
    # --- Egypt (EGP, 14% standard VAT + exempt medical lines, cap 50,000) ---
    {
        "po_number": "PO-EG-2026-0101",
        "vendor_code": "V-EG-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 1),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "PUMP-100",
                "Industrial Water Pump",
                "مضخة مياه صناعية",
                "EA",
                "4",
                "3500.00",
                "STANDARD",
            ),
            ("VALV-200", "High-Pressure Valve", "صمام ضغط عالي", "EA", "6", "1000.00", "STANDARD"),
        ],
    },
    {
        "po_number": "PO-EG-2026-0102",
        "vendor_code": "V-EG-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 5),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "MTR-300",
                "3-Phase Induction Motor",
                "محرك كهربائي ثلاثي الطور",
                "EA",
                "5",
                "4200.00",
                "STANDARD",
            ),
            (
                "BRG-310",
                "Heavy-Duty Bearing Kit",
                "طقم رولمان بلي صناعي",
                "SET",
                "10",
                "450.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-EG-2026-0103",
        "vendor_code": "V-EG-003",
        "status": "OPEN",
        "issue_date": date(2026, 11, 10),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "MED-401",
                "Sterile Diagnostic Kit (Exempt)",
                "طقم تشخيص طبي معقم",
                "BOX",
                "20",
                "600.00",
                "EXEMPT",
            ),
            (
                "LAB-402",
                "Lab Safety Gloves",
                "قفازات حماية معملية",
                "BOX",
                "15",
                "200.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-EG-2026-0104",
        "vendor_code": "V-EG-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 12),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        # High-value PO above EGP 50,000 cap (for CAP rule testing)
        "lines": [
            (
                "GEN-900",
                "Standby Diesel Generator 100kVA",
                "مولد ديزل احتياطي",
                "EA",
                "1",
                "62000.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-EG-2026-0105",
        "vendor_code": "V-EG-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 15),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("0.5"),  # Partial receipt (for QTY_OVER & split-invoice tests)
        "lines": [
            (
                "CMP-500",
                "Air Compressor Unit",
                "ضاغط هواء صناعي",
                "EA",
                "10",
                "2200.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-EG-2026-0106",
        "vendor_code": "V-EG-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 18),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("0.0"),  # No GRN yet (for GRN_MISSING testing)
        "lines": [
            (
                "FLT-600",
                "Hydraulic Filter Cartridge",
                "فلتر هيدروليك صناعي",
                "EA",
                "20",
                "350.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-EG-2026-0107",
        "vendor_code": "V-EG-002",
        "status": "EXPIRED",
        "issue_date": date(2026, 1, 10),
        "expiry_date": date(2026, 6, 30),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            ("BLT-700", "Conveyor Belt 20m", "سير ناقل صناعي", "ROLL", "2", "4000.00", "STANDARD"),
        ],
    },
    {
        "po_number": "PO-EG-2026-0108",
        "vendor_code": "V-EG-001",
        "status": "CLOSED",
        "issue_date": date(2026, 8, 1),
        "expiry_date": date(2026, 12, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "SEAL-800",
                "Mechanical Shaft Seal",
                "مانع تسرب ميكانيكي",
                "EA",
                "8",
                "500.00",
                "STANDARD",
            ),
        ],
    },
    # --- Saudi Arabia (SAR, 15% VAT, cap 4,000) ---
    {
        "po_number": "PO-SA-2026-0201",
        "vendor_code": "V-SA-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 2),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "CBL-101",
                "Copper Power Cable 50m",
                "كابل كهرباء نحاسي",
                "ROLL",
                "10",
                "150.00",
                "STANDARD",
            ),
            (
                "PNL-102",
                "Sub-Distribution Panel",
                "لوحة توزيع فرعية",
                "EA",
                "2",
                "500.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-SA-2026-0202",
        "vendor_code": "V-SA-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 6),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "PLC-201",
                "PLC I/O Expansion Module",
                "وحدة توسعة تحكم منطقي",
                "EA",
                "4",
                "650.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-SA-2026-0203",
        "vendor_code": "V-SA-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 9),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        # Above SAR 4,000 cap
        "lines": [
            (
                "UPS-203",
                "Online UPS 10kVA",
                "وحدة طاقة غير منقطعة",
                "EA",
                "1",
                "4800.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-SA-2026-0204",
        "vendor_code": "V-SA-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 14),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("0.0"),  # No GRN
        "lines": [
            (
                "HMI-204",
                "Industrial Touch Panel 7in",
                "شاشة تحكم صناعية",
                "EA",
                "2",
                "1100.00",
                "STANDARD",
            ),
        ],
    },
    # --- UAE (AED, 5% VAT, cap 4,000) ---
    {
        "po_number": "PO-AE-2026-0301",
        "vendor_code": "V-AE-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 3),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "SNS-301",
                "Industrial Temperature Sensor",
                "حساس حرارة صناعي",
                "EA",
                "6",
                "400.00",
                "STANDARD",
            ),
            (
                "GTW-302",
                "Modbus IoT Gateway",
                "بوابة اتصال صناعية",
                "EA",
                "1",
                "600.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-AE-2026-0302",
        "vendor_code": "V-AE-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 8),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        "lines": [
            (
                "PAL-303",
                "Heavy-Duty Pallet Jack",
                "رافعة طبالي يدوية",
                "EA",
                "2",
                "1250.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-AE-2026-0303",
        "vendor_code": "V-AE-001",
        "status": "OPEN",
        "issue_date": date(2026, 11, 11),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("1.0"),
        # Above AED 4,000 cap
        "lines": [
            (
                "SRV-304",
                "Edge Industrial Server",
                "خادم صناعي طرفي",
                "EA",
                "1",
                "5200.00",
                "STANDARD",
            ),
        ],
    },
    {
        "po_number": "PO-AE-2026-0304",
        "vendor_code": "V-AE-002",
        "status": "OPEN",
        "issue_date": date(2026, 11, 16),
        "expiry_date": date(2027, 3, 31),
        "grn_ratio": Decimal("0.5"),  # Partial GRN
        "lines": [
            (
                "RACK-305",
                "Warehouse Steel Shelving Bay",
                "وحدة أرفف مستودعات",
                "EA",
                "8",
                "350.00",
                "STANDARD",
            ),
        ],
    },
]


def seed_database(db: Session) -> dict[str, int]:
    """Idempotently populate users, vendors, POs, GRNs, and GRN journal entries."""
    counts = {"users": 0, "vendors": 0, "pos": 0, "grns": 0, "journal_entries": 0}

    # 1. Users
    for email, full_name, plain_pw, role in SEED_USERS:
        existing = db.scalar(select(User).where(User.email == email))
        if not existing:
            db.add(
                User(
                    email=email,
                    full_name=full_name,
                    password_hash=_hash_password(plain_pw),
                    role=role,
                )
            )
            counts["users"] += 1
    db.flush()

    # 2. Vendors
    vendor_by_code: dict[str, Vendor] = {}
    for v in SEED_VENDORS:
        existing = db.scalar(select(Vendor).where(Vendor.code == v["code"]))
        if not existing:
            existing = Vendor(**v)
            db.add(existing)
            counts["vendors"] += 1
        vendor_by_code[v["code"]] = existing
    db.flush()

    # 3. Purchase Orders, Lines, Goods Receipts, and Goods Receipt Journal Entries
    for po_spec in SEED_POS:
        existing_po = db.scalar(
            select(PurchaseOrder).where(PurchaseOrder.po_number == po_spec["po_number"])
        )
        if existing_po:
            continue

        vendor = vendor_by_code[po_spec["vendor_code"]]
        po_lines: list[POLine] = []
        po_total = Decimal("0.00")

        for idx, (code, desc_en, desc_ar, unit, qty_s, price_s, vat_cat) in enumerate(
            po_spec["lines"], start=1
        ):
            qty = Decimal(qty_s)
            price = Decimal(price_s)
            line_total = _q2(qty * price)
            po_total += line_total
            po_lines.append(
                POLine(
                    line_number=idx,
                    item_code=code,
                    description_en=desc_en,
                    description_ar=desc_ar,
                    unit=unit,
                    ordered_qty=qty,
                    billed_qty=Decimal("0.000"),
                    unit_price=price,
                    vat_category=vat_cat,
                    line_total=line_total,
                )
            )

        po = PurchaseOrder(
            po_number=po_spec["po_number"],
            vendor_id=vendor.id,
            country_code=vendor.country_code,
            currency=vendor.currency,
            status=po_spec["status"],
            issue_date=po_spec["issue_date"],
            expiry_date=po_spec["expiry_date"],
            total_amount=_q2(po_total),
            lines=po_lines,
        )
        db.add(po)
        db.flush()
        counts["pos"] += 1

        grn_ratio: Decimal = po_spec["grn_ratio"]
        if grn_ratio > 0:
            grn_number = po_spec["po_number"].replace("PO-", "GRN-")
            grn = GoodsReceipt(
                grn_number=grn_number,
                po_id=po.id,
                received_date=date(2026, 11, 25),
                notes=f"Seed receipt ({int(grn_ratio * 100)}% of ordered quantity)",
            )
            db.add(grn)
            db.flush()

            grn_value = Decimal("0.00")
            for pl in po.lines:
                rec_qty = (pl.ordered_qty * grn_ratio).quantize(
                    Decimal("0.001"), rounding=ROUND_HALF_UP
                )
                if rec_qty <= 0:
                    continue
                db.add(GRNLine(grn_id=grn.id, po_line_id=pl.id, received_qty=rec_qty))
                grn_value += _q2(rec_qty * pl.unit_price)

            grn_value = _q2(grn_value)
            counts["grns"] += 1

            # Balanced Goods Receipt journal entry: DR Inventory / CR GR/IR Clearing
            je = JournalEntry(
                entry_number=f"JE-{grn_number}",
                entry_type="GOODS_RECEIPT",
                grn_id=grn.id,
                currency=po.currency,
                posting_date=grn.received_date,
                description=f"Goods receipt {grn_number} against {po.po_number}",
                lines=[
                    JournalLine(
                        account_code="1200",
                        account_name="Inventory",
                        debit=grn_value,
                        credit=Decimal("0.00"),
                        memo=f"{grn_number} inventory receipt",
                    ),
                    JournalLine(
                        account_code="2150",
                        account_name="GR/IR Clearing",
                        debit=Decimal("0.00"),
                        credit=grn_value,
                        memo=f"{grn_number} unbilled receipt liability",
                    ),
                ],
            )
            db.add(je)
            counts["journal_entries"] += 1

    if any(counts.values()):
        db.add(
            AuditEvent(
                correlation_id="seed-init",
                entity_type="system",
                entity_id="seed",
                action="DATABASE_SEEDED",
                actor_role="system",
                payload=counts,
            )
        )

    db.commit()
    return counts


def main() -> None:
    with SessionLocal() as db:
        counts = seed_database(db)
    print(f"Seed complete: {counts}")


if __name__ == "__main__":
    main()
