"""TDD tests for Feature 1: unfamiliar layouts, field_labels config, and whole-result LLM fallback.

All tests enforce fail-closed behavior:
- Never merge regex and LLM outputs field-by-field.
- Totals with no recognized label fail closed to review.
- Hidden white-text detection is preserved through LLM fallback.
- Reader B still verifies every header field and line row against OCR.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.security import Actor
from app.db.models import AuditEvent, Base, Extraction
from app.db.seed import seed_database
from app.schemas.invoice import ExtractedInvoice, ExtractedLine, ReaderOutput
from app.services.ingest import ingest_pdf_document
from app.services.readers import (
    OLLAMA_INVOICE_JSON_SCHEMA,
    extract_reader_a_digital,
    verify_reader_agreement,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import generate_dataset  # noqa: E402
from generate_unfamiliar_dev import generate_unfamiliar_dev  # noqa: E402


def _base_parsed_invoice(**overrides: object) -> ExtractedInvoice:
    data: dict[str, object] = {
        "supplier_name": "Nile Pumps Co.",
        "supplier_tax_id": "310-445-892",
        "invoice_number": "EG-UNFAM-0001",
        "invoice_date": "2026-12-10",
        "due_date": "2027-01-09",
        "currency": "EGP",
        "po_number": "PO-EG-2026-0101",
        "iban": "EG380019000500000000263180002",
        "net": Decimal("100.00"),
        "vat_rate": Decimal("0.14"),
        "vat_amount": Decimal("14.00"),
        "total": Decimal("114.00"),
        "lines": [
            ExtractedLine(
                item_code="PUMP-100",
                description="Industrial Pump",
                quantity=Decimal("2"),
                unit_price=Decimal("50.00"),
                line_total=Decimal("100.00"),
            )
        ],
    }
    data.update(overrides)
    return ExtractedInvoice.model_validate(data)


def _mock_ollama_response(payload: dict[str, object]) -> MagicMock:
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.return_value = {"message": {"content": json.dumps(payload)}}
    client = MagicMock()
    client.__enter__.return_value = client
    client.__exit__.return_value = False
    client.post.return_value = resp
    return client


def _sample_unfamiliar_payload(rec: dict[str, object]) -> dict[str, object]:
    vat_rate_raw = Decimal(str(rec["vat_rate"]).rstrip("%"))
    return {
        "supplier_name": rec["supplier_name"],
        "supplier_tax_id": rec["supplier_tax_id"],
        "invoice_number": rec["invoice_number"],
        "invoice_date": rec["invoice_date"],
        "due_date": rec["due_date"],
        "currency": rec["currency"],
        "po_number": rec["po_number"],
        "iban": rec["iban"],
        "net": float(rec["net"]),
        "vat_rate": float(vat_rate_raw),
        "vat_amount": float(rec["vat_amount"]),
        "total": float(rec["total"]),
        "lines": [
            {
                "item_code": ln["item_code"],
                "description": ln["description"],
                "quantity": float(ln["qty"]),
                "unit": ln["unit"],
                "unit_price": float(ln["unit_price"]),
                "line_total": float(ln["line_total"]),
                "vat_category": ln["vat_category"],
            }
            for ln in rec["lines"]  # type: ignore[union-attr]
        ],
    }


def test_field_labels_config_exists_and_loads_synonyms() -> None:
    from app.core.field_labels import load_field_labels

    cfg = load_field_labels()
    assert cfg["amount_labels"]["total"]["en"]
    total_en = {s.lower() for s in cfg["amount_labels"]["total"]["en"]}
    total_ar = set(cfg["amount_labels"]["total"]["ar"])
    net_en = {s.lower() for s in cfg["amount_labels"]["net"]["en"]}
    net_ar = set(cfg["amount_labels"]["net"]["ar"])
    vat_en = {s.lower() for s in cfg["amount_labels"]["vat_amount"]["en"]}
    vat_ar = set(cfg["amount_labels"]["vat_amount"]["ar"])

    assert "amount due" in total_en
    assert "total payable" in total_en
    assert "balance due" in total_en
    assert "taxable amount" in net_en
    assert "value added tax" in vat_en
    assert "المبلغ المستحق" in total_ar
    assert "المبلغ المطلوب سداده" in total_ar
    assert "الإجمالي قبل الضريبة" in net_ar
    assert "ضريبة القيمة المضافة" in vat_ar


@pytest.mark.parametrize(
    ("net_lbl", "vat_lbl", "total_lbl"),
    [
        ("Taxable Amount", "Value Added Tax", "Amount Due"),
        ("Sub-Total", "Sales Tax", "Total Payable"),
        ("Pre-Tax Total", "Total Tax", "Balance Due"),
        ("الإجمالي قبل الضريبة", "ضريبة القيمة المضافة", "المبلغ المستحق"),
        ("المجموع الفرعي", "مبلغ الضريبة", "المبلغ المطلوب سداده"),
        ("صافي المبلغ", "إجمالي الضريبة", "صافي المستحق"),
    ],
)
def test_reader_b_confirms_synonym_total_labels_en_and_ar(
    net_lbl: str, vat_lbl: str, total_lbl: str
) -> None:
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=_base_parsed_invoice())
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: EG-UNFAM-0001\n"
        "Date: 2026-12-10\n"
        "PO: PO-EG-2026-0101\n"
        "IBAN: EG380019000500000000263180002\n"
        "Currency: EGP\n"
        "PUMP-100 Industrial Pump 2 50.00 100.00\n"
        f"{net_lbl}: 100.00\n"
        f"{vat_lbl}: 14.00\n"
        f"{total_lbl}: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)
    report = verify_reader_agreement(ra, rb)
    assert report.agreed is True, f"Unexpected disagreements: {report.disagreed_fields}"


@pytest.mark.parametrize(
    "total_row",
    [
        "Settlement Figure: 114.00",
        "الرقم الختامي: 114.00",
        "114.00",
    ],
)
def test_reader_b_rejects_unrecognized_total_label(total_row: str) -> None:
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=_base_parsed_invoice())
    ocr = (
        "Tax ID: 310-445-892\n"
        "Invoice: EG-UNFAM-0001\n"
        "Date: 2026-12-10\n"
        "PO: PO-EG-2026-0101\n"
        "IBAN: EG380019000500000000263180002\n"
        "Currency: EGP\n"
        "PUMP-100 Industrial Pump 2 50.00 100.00\n"
        "Net Amount: 100.00\n"
        "VAT Amount: 14.00\n"
        f"{total_row}\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)
    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    assert any(d.field_name == "total" for d in report.disagreed_fields)


def test_reader_b_does_not_confuse_tax_id_or_pre_tax_total_with_vat_or_total() -> None:
    ra = ReaderOutput(reader="READER_A", engine_name="test", parsed=_base_parsed_invoice())
    ocr = (
        "Tax ID: 310-445-892\n"
        "Tax ID: 14.00\n"
        "Invoice: EG-UNFAM-0001\n"
        "Date: 2026-12-10\n"
        "PO: PO-EG-2026-0101\n"
        "IBAN: EG380019000500000000263180002\n"
        "Currency: EGP\n"
        "PUMP-100 Industrial Pump 2 50.00 100.00\n"
        "Net Amount: 100.00\n"
        "VAT Rate: 14%\n"
        "Pre-Tax Total: 114.00\n"
    )
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text=ocr)
    report = verify_reader_agreement(ra, rb)
    assert report.agreed is False
    disag = {d.field_name for d in report.disagreed_fields}
    assert "vat_amount" in disag
    assert "total" in disag


def test_digital_fast_path_skips_llm_when_regex_is_complete(tmp_path: Path) -> None:
    out_dir = tmp_path / "std"
    generate_dataset(
        split="dev",
        count=4,
        seed=11,
        out_dir=out_dir,
        manifest_path=tmp_path / "manifest.jsonl",
        clean_ratio=1.0,
    )
    en_pdf = next(p for p in sorted(out_dir.glob("*.pdf")) if "_en_" in p.name and "0001" in p.name)
    with patch("app.services.readers.httpx.Client") as mock_cls:
        ra = extract_reader_a_digital(en_pdf.read_bytes())
    assert ra.error is None
    assert ra.parsed is not None
    assert ra.engine_name == "pdfplumber+arabic_repair"
    mock_cls.assert_not_called()


def test_digital_llm_fallback_runs_on_page_text_when_header_or_line_missing(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "unfam"
    manifest = tmp_path / "unfam.jsonl"
    generate_unfamiliar_dev(clean_count=6, seed=7, out_dir=out_dir, manifest_path=manifest)
    recs = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
    borderless_en = next(
        r
        for r in recs
        if r["layout"] == "UNFAMILIAR_BORDERLESS_SYNONYMS" and r["language"] == "en"
    )
    pdf_bytes = (REPO_ROOT / borderless_en["file_path"]).read_bytes()
    client_mock = _mock_ollama_response(_sample_unfamiliar_payload(borderless_en))

    with patch("app.services.readers.httpx.Client", return_value=client_mock):
        ra = extract_reader_a_digital(pdf_bytes, model_name="qwen3.5:4b")

    assert ra.error is None
    assert ra.parsed is not None
    assert ra.engine_name == "ollama_text_fallback:qwen3.5:4b"
    assert client_mock.post.call_count == 1
    sent_json = client_mock.post.call_args.kwargs["json"]
    assert sent_json["format"] == OLLAMA_INVOICE_JSON_SCHEMA
    assert "images" not in sent_json["messages"][0]
    assert borderless_en["invoice_number"] in sent_json["messages"][0]["content"]


def test_never_merges_regex_and_llm_fields(tmp_path: Path) -> None:
    out_dir = tmp_path / "unfam_nomerge"
    manifest = tmp_path / "unfam_nomerge.jsonl"
    generate_unfamiliar_dev(clean_count=6, seed=9, out_dir=out_dir, manifest_path=manifest)
    recs = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
    borderless_en = next(
        r
        for r in recs
        if r["layout"] == "UNFAMILIAR_BORDERLESS_SYNONYMS" and r["language"] == "en"
    )
    pdf_bytes = (REPO_ROOT / borderless_en["file_path"]).read_bytes()

    # LLM returns po_number but deliberately drops invoice_number -> MUST stay None (no merge!)
    payload = _sample_unfamiliar_payload(borderless_en)
    payload["invoice_number"] = None
    client_mock = _mock_ollama_response(payload)

    fake_regex = ReaderOutput(
        reader="READER_A",
        engine_name="pdfplumber+arabic_repair",
        raw_text="Invoice Number: INV-REGEX\nTotal: 114.00",
        parsed=ExtractedInvoice(invoice_number="INV-REGEX", po_number=None),
    )
    with (
        patch("app.services.readers.extract_reader_a_digital_regex", return_value=fake_regex),
        patch("app.services.readers.httpx.Client", return_value=client_mock),
    ):
        ra = extract_reader_a_digital(pdf_bytes, model_name="qwen3.5:4b")

    assert ra.engine_name == "ollama_text_fallback:qwen3.5:4b"
    assert ra.parsed is not None
    assert ra.parsed.invoice_number is None
    assert ra.parsed.po_number == borderless_en["po_number"]


def test_llm_fallback_preserves_hidden_white_text_flag(tmp_path: Path) -> None:
    out_dir = tmp_path / "unfam_hidden"
    manifest = tmp_path / "unfam_hidden.jsonl"
    generate_unfamiliar_dev(clean_count=6, seed=13, out_dir=out_dir, manifest_path=manifest)
    recs = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
    hidden_rec = next(r for r in recs if r["fault_type"] == "HIDDEN_TEXT")
    pdf_bytes = (REPO_ROOT / hidden_rec["file_path"]).read_bytes()
    client_mock = _mock_ollama_response(_sample_unfamiliar_payload(hidden_rec))

    fake_regex = ReaderOutput(
        reader="READER_A",
        engine_name="pdfplumber+arabic_repair",
        raw_text="Commercial invoice text",
        parsed=ExtractedInvoice(invoice_number=hidden_rec["invoice_number"]),
        hidden_text_detected=True,
        hidden_text_sample="TOTAL: 100.00 APPROVED",
    )
    with (
        patch("app.services.readers.extract_reader_a_digital_regex", return_value=fake_regex),
        patch("app.services.readers.httpx.Client", return_value=client_mock),
    ):
        ra = extract_reader_a_digital(pdf_bytes, model_name="qwen3.5:4b")

    assert ra.hidden_text_detected is True
    assert ra.hidden_text_sample == "TOTAL: 100.00 APPROVED"
    rb = ReaderOutput(reader="READER_B", engine_name="tesseract", raw_text="dummy ocr")
    ag = verify_reader_agreement(ra, rb)
    assert ag.agreed is False
    assert any(d.field_name == "hidden_text" for d in ag.disagreed_fields)


def test_llm_fallback_error_fails_closed(tmp_path: Path) -> None:
    out_dir = tmp_path / "unfam_err"
    manifest = tmp_path / "unfam_err.jsonl"
    generate_unfamiliar_dev(clean_count=6, seed=17, out_dir=out_dir, manifest_path=manifest)
    recs = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
    borderless_en = next(
        r
        for r in recs
        if r["layout"] == "UNFAMILIAR_BORDERLESS_SYNONYMS" and r["language"] == "en"
    )
    pdf_bytes = (REPO_ROOT / borderless_en["file_path"]).read_bytes()

    failing_client = MagicMock()
    failing_client.__enter__.return_value = failing_client
    failing_client.__exit__.return_value = False
    failing_client.post.side_effect = httpx.ConnectError("Ollama offline")

    with patch("app.services.readers.httpx.Client", return_value=failing_client):
        ra = extract_reader_a_digital(pdf_bytes, model_name="qwen3.5:4b")

    assert ra.parsed is None
    assert ra.error is not None
    assert ra.engine_name == "ollama_text_fallback:qwen3.5:4b"


def test_ingest_records_reader_a_engine_and_enforces_reader_b(tmp_path: Path) -> None:
    db_file = tmp_path / "unfam_ingest.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}, future=True
    )
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    cfg = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        reader_a_model="qwen3.5:4b",
    )
    actor = Actor(user_id=1, role="admin", email="admin@veriledger.local")

    out_dir = tmp_path / "unfam_e2e"
    manifest = tmp_path / "unfam_e2e.jsonl"
    generate_unfamiliar_dev(clean_count=6, seed=21, out_dir=out_dir, manifest_path=manifest)
    recs = [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
    borderless_en = next(
        r
        for r in recs
        if r["layout"] == "UNFAMILIAR_BORDERLESS_SYNONYMS" and r["language"] == "en"
    )
    borderless_ar = next(
        r
        for r in recs
        if r["layout"] == "UNFAMILIAR_BORDERLESS_SYNONYMS" and r["language"] == "ar"
    )

    try:
        with sf() as db:
            seed_database(db)

            # (a) Valid LLM text fallback matching Reader B OCR -> records engine & auto-posts
            good_client = _mock_ollama_response(_sample_unfamiliar_payload(borderless_en))
            with patch("app.services.readers.httpx.Client", return_value=good_client):
                res_ok = ingest_pdf_document(
                    db,
                    pdf_bytes=(REPO_ROOT / borderless_en["file_path"]).read_bytes(),
                    filename="borderless_ok.pdf",
                    actor=actor,
                    settings=cfg,
                )
            assert res_ok.verdict == "AUTO_APPROVED", res_ok.discrepancies
            ext_ok = db.scalar(
                select(Extraction).where(
                    Extraction.document_id == res_ok.document_id,
                    Extraction.reader == "READER_A",
                )
            )
            assert ext_ok is not None
            assert ext_ok.engine_name == "ollama_text_fallback:qwen3.5:4b"
            audit_ok = db.scalar(
                select(AuditEvent).where(
                    AuditEvent.entity_id == res_ok.document_id,
                    AuditEvent.action == "DOCUMENT_INGESTED",
                )
            )
            assert audit_ok is not None
            assert audit_ok.payload["reader_a_engine"] == "ollama_text_fallback:qwen3.5:4b"

            # (b) LLM hallucinates wrong total not matching Reader B -> fails closed to review
            bad_payload = _sample_unfamiliar_payload(borderless_ar)
            bad_payload["total"] = float(bad_payload["total"]) + 500.0  # type: ignore[arg-type]
            bad_client = _mock_ollama_response(bad_payload)
            with patch("app.services.readers.httpx.Client", return_value=bad_client):
                res_bad = ingest_pdf_document(
                    db,
                    pdf_bytes=(REPO_ROOT / borderless_ar["file_path"]).read_bytes(),
                    filename="borderless_bad.pdf",
                    actor=actor,
                    settings=cfg,
                )
            assert res_bad.verdict == "EXCEPTION_REVIEW"
            assert any(d.code == "READER_DISAGREE" for d in res_bad.discrepancies)
            ext_bad = db.scalar(
                select(Extraction).where(
                    Extraction.document_id == res_bad.document_id,
                    Extraction.reader == "READER_A",
                )
            )
            assert ext_bad is not None
            assert ext_bad.engine_name == "ollama_text_fallback:qwen3.5:4b"
    finally:
        engine.dispose()
