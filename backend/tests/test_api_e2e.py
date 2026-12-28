"""End-to-end API integration tests for Auth, RBAC, Ingest, Review Queue, Ledger, and Audit."""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Base
from app.db.seed import seed_database
from app.db.session import get_db
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import generate_dataset  # noqa: E402


@pytest.fixture()
def api_env(tmp_path: Path) -> Generator[tuple[TestClient, Settings, Path], None, None]:
    db_file = tmp_path / "e2e.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with testing_session_local() as db:
        seed_database(db)

    test_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        jwt_secret_key="test_jwt_secret_key_for_e2e_tests_32chars",
        n8n_service_key="test_n8n_service_key_for_e2e_32chars",
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    # Pre-generate a deterministic mix of clean + faulty bilingual PDFs
    pdf_dir = tmp_path / "pdfs"
    generate_dataset(
        split="dev",
        count=45,
        seed=42,
        out_dir=pdf_dir,
        manifest_path=tmp_path / "manifest.jsonl",
        clean_ratio=0.35,
    )

    with TestClient(app) as client:
        yield client, test_settings, pdf_dir

    app.dependency_overrides.clear()
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_auth_login_and_guards(api_env: tuple[TestClient, Settings, Path]) -> None:
    client, _, _ = api_env

    # Unauthenticated blocked
    assert client.get("/api/v1/exceptions").status_code == 401
    assert client.get("/api/v1/ledger").status_code == 401
    assert client.get("/api/v1/audit").status_code == 401

    # Bad password rejected
    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@veriledger.local", "password": "WrongPassword!"},
    )
    assert bad.status_code == 401

    # Valid admin + reviewer login
    admin_tok = _login(client, "admin@veriledger.local", "Admin123!")
    rev_tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")

    me_admin = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_tok}"})
    assert me_admin.status_code == 200
    assert me_admin.json()["role"] == "admin"

    me_rev = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {rev_tok}"})
    assert me_rev.status_code == 200
    assert me_rev.json()["role"] == "reviewer"


def _load_manifest(pdf_dir: Path) -> list[dict]:
    manifest = pdf_dir.parent / "manifest.jsonl"
    return [json.loads(line) for line in manifest.read_text(encoding="utf-8").splitlines()]


def _pick_pdf(
    pdf_dir: Path,
    *,
    fault_type: str,
    language: str | None = None,
    input_type: str = "DIGITAL_PDF",
    use_arabic_digits: bool | None = None,
) -> Path:
    for rec in _load_manifest(pdf_dir):
        if rec["fault_type"] != fault_type:
            continue
        if rec["input_type"] != input_type:
            continue
        if language is not None and rec["language"] != language:
            continue
        if use_arabic_digits is not None and rec["use_arabic_digits"] != use_arabic_digits:
            continue
        return Path(rec["file_path"])
    raise AssertionError(f"No matching PDF for {fault_type}/{language}/{input_type}")


def test_end_to_end_clean_english_and_arabic_and_duplicate_file(
    api_env: tuple[TestClient, Settings, Path],
) -> None:
    client, settings, pdf_dir = api_env
    admin_tok = _login(client, "admin@veriledger.local", "Admin123!")
    auth_headers = {"Authorization": f"Bearer {admin_tok}"}

    # Pick one clean digital English PDF and one clean digital Arabic PDF (Western digits)
    clean_en = _pick_pdf(pdf_dir, fault_type="CLEAN", language="en", input_type="DIGITAL_PDF")
    clean_ar = _pick_pdf(
        pdf_dir,
        fault_type="CLEAN",
        language="ar",
        input_type="DIGITAL_PDF",
        use_arabic_digits=False,
    )

    # 1. Ingest English PDF via n8n X-Service-Key -> AUTO_APPROVED -> POSTED
    en_bytes = clean_en.read_bytes()
    r1 = client.post(
        "/api/v1/documents/ingest",
        headers={"X-Service-Key": settings.n8n_service_key, "X-Correlation-Id": "corr-en-1"},
        files={"file": (clean_en.name, en_bytes, "application/pdf")},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["verdict"] == "AUTO_APPROVED"
    assert d1["state"] == "POSTED"
    assert d1["journal_entry_number"] is not None
    assert d1["discrepancies"] == []
    doc_id = d1["document_id"]

    # Check GET /documents/{id} has both READER_A and READER_B extractions + journal entry
    detail = client.get(f"/api/v1/documents/{doc_id}", headers=auth_headers)
    assert detail.status_code == 200
    detail_json = detail.json()
    readers = {e["reader"] for e in detail_json["extractions"]}
    assert readers == {"READER_A", "READER_B"}
    assert len(detail_json["journal_entries"]) == 1

    # Check GET /documents/{id}/file streams exact PDF bytes
    file_resp = client.get(f"/api/v1/documents/{doc_id}/file", headers=auth_headers)
    assert file_resp.status_code == 200
    assert file_resp.headers["content-type"] == "application/pdf"
    assert file_resp.content == en_bytes

    # Check GET /ledger is balanced and includes our posting
    ledger = client.get(f"/api/v1/ledger?document_id={doc_id}", headers=auth_headers).json()
    assert ledger["all_balanced"] is True
    assert ledger["entry_count"] == 1
    assert ledger["entries"][0]["entry_number"] == d1["journal_entry_number"]

    # Check GET /audit has DOCUMENT_INGESTED and INVOICE_POSTED for corr-en-1
    audit = client.get("/api/v1/audit?correlation_id=corr-en-1", headers=auth_headers).json()
    actions = {a["action"] for a in audit}
    assert {"DOCUMENT_INGESTED", "INVOICE_POSTED"}.issubset(actions)

    # 2. Ingest clean Arabic PDF via user JWT -> AUTO_APPROVED -> POSTED
    r2 = client.post(
        "/api/v1/documents/ingest",
        headers=auth_headers,
        files={"file": (clean_ar.name, clean_ar.read_bytes(), "application/pdf")},
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["verdict"] == "AUTO_APPROVED"
    assert d2["state"] == "POSTED"
    assert d2["journal_entry_number"] is not None

    # 3. Re-upload exact duplicate file -> REJECTED_DUPLICATE (DUP_FILE)
    r_dup = client.post(
        "/api/v1/documents/ingest",
        headers={"X-Service-Key": settings.n8n_service_key},
        files={"file": ("reupload.pdf", en_bytes, "application/pdf")},
    )
    assert r_dup.status_code == 200
    d_dup = r_dup.json()
    assert d_dup["verdict"] == "REJECTED_DUPLICATE"
    assert d_dup["duplicate_of_document_id"] == doc_id
    assert any(x["code"] == "DUP_FILE" for x in d_dup["discrepancies"])

    # 4. Non-PDF upload rejected with 400
    r_bad = client.post(
        "/api/v1/documents/ingest",
        headers=auth_headers,
        files={"file": ("not_a_pdf.txt", b"hello world", "text/plain")},
    )
    assert r_bad.status_code == 400


def test_exception_review_decisions_rbac_release_and_reversal(
    api_env: tuple[TestClient, Settings, Path],
) -> None:
    client, settings, pdf_dir = api_env
    admin_tok = _login(client, "admin@veriledger.local", "Admin123!")
    rev_tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    admin_h = {"Authorization": f"Bearer {admin_tok}"}
    rev_h = {"Authorization": f"Bearer {rev_tok}"}

    bank_pdf = _pick_pdf(pdf_dir, fault_type="BANK_CHANGED", input_type="DIGITAL_PDF")
    price_pdf = _pick_pdf(pdf_dir, fault_type="PRICE_OVER", input_type="DIGITAL_PDF")

    # Ingest two hostile PDFs -> EXCEPTION_REVIEW
    r_bank = client.post(
        "/api/v1/documents/ingest",
        headers=rev_h,
        files={"file": (bank_pdf.name, bank_pdf.read_bytes(), "application/pdf")},
    )
    assert r_bank.status_code == 200
    bank_doc_id = r_bank.json()["document_id"]
    assert r_bank.json()["state"] == "EXCEPTION_REVIEW"
    assert any(x["code"] == "BANK_CHANGED" for x in r_bank.json()["discrepancies"])

    r_price = client.post(
        "/api/v1/documents/ingest",
        headers=rev_h,
        files={"file": (price_pdf.name, price_pdf.read_bytes(), "application/pdf")},
    )
    assert r_price.status_code == 200
    price_doc_id = r_price.json()["document_id"]
    assert r_price.json()["state"] == "EXCEPTION_REVIEW"

    # Both appear in GET /exceptions
    ex_list = client.get("/api/v1/exceptions", headers=rev_h).json()
    ex_ids = {item["id"] for item in ex_list}
    assert {bank_doc_id, price_doc_id}.issubset(ex_ids)

    # X-Service-Key CANNOT decide exceptions (every approval passes login!)
    svc_attempt = client.post(
        f"/api/v1/exceptions/{bank_doc_id}/decide",
        headers={"X-Service-Key": settings.n8n_service_key},
        json={"decision": "APPROVED", "reason_text": "bypass attempt"},
    )
    assert svc_attempt.status_code == 401

    # Validation guards: approve without written reason -> 400; reject without code -> 400
    assert (
        client.post(
            f"/api/v1/exceptions/{bank_doc_id}/decide",
            headers=rev_h,
            json={"decision": "APPROVED", "reason_text": "   "},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/exceptions/{bank_doc_id}/decide",
            headers=rev_h,
            json={"decision": "REJECTED"},
        ).status_code
        == 400
    )

    # Reviewer rejects BANK_CHANGED invoice with reason_code
    rej = client.post(
        f"/api/v1/exceptions/{bank_doc_id}/decide",
        headers=rev_h,
        json={
            "decision": "REJECTED",
            "reason_code": "BANK_MISMATCH",
            "reason_text": "Unverified IBAN change",
        },
    )
    assert rej.status_code == 200
    assert rej.json()["state"] == "REJECTED"

    # RBAC: reviewer CANNOT release invoice number or mutate vendor records (403!)
    assert (
        client.post(
            f"/api/v1/documents/{bank_doc_id}/release-number",
            headers=rev_h,
            json={"reason": "Reviewer trying admin action"},
        ).status_code
        == 403
    )
    vendors = client.get("/api/v1/vendors", headers=rev_h).json()
    assert len(vendors) == 9
    assert (
        client.patch(
            f"/api/v1/vendors/{vendors[0]['id']}",
            headers=rev_h,
            json={"status": "BLOCKED"},
        ).status_code
        == 403
    )

    # Admin CAN release rejected invoice number
    rel = client.post(
        f"/api/v1/documents/{bank_doc_id}/release-number",
        headers=admin_h,
        json={"reason": "Supplier will resubmit with corrected IBAN"},
    )
    assert rel.status_code == 200
    assert rel.json()["number_released"] is True

    # Reviewer approves PRICE_OVER exception with written reason -> POSTED with balanced JE
    appr = client.post(
        f"/api/v1/exceptions/{price_doc_id}/decide",
        headers=rev_h,
        json={
            "decision": "APPROVED",
            "reason_code": "PRICE_VARIANCE_APPROVED",
            "reason_text": "Procurement approved 8% emergency surcharge",
        },
    )
    assert appr.status_code == 200, appr.text
    assert appr.json()["state"] == "POSTED"
    je_num = appr.json()["journal_entry_number"]
    assert je_num is not None

    # Find entry id, confirm reviewer CANNOT reverse (403), admin CAN reverse (200)
    ledger = client.get(f"/api/v1/ledger?document_id={price_doc_id}", headers=admin_h).json()
    entry_id = ledger["entries"][0]["id"]

    assert (
        client.post(
            f"/api/v1/ledger/{entry_id}/reverse",
            headers=rev_h,
            json={"reason": "Reviewer trying reversal"},
        ).status_code
        == 403
    )
    rev_resp = client.post(
        f"/api/v1/ledger/{entry_id}/reverse",
        headers=admin_h,
        json={"reason": "Correction reversal test"},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["entry_type"] == "REVERSAL"
    assert rev_resp.json()["reverses_entry_id"] == entry_id

    # Check PO/GRN lookup endpoint works
    pos = client.get("/api/v1/purchase-orders", headers=rev_h).json()
    assert len(pos) == 16
