"""TDD tests for Feature 2: reviewer corrections, audit trail, duplicate recheck, and export.

All tests enforce fail-closed behavior:
- Saving a correction reruns all 14 rules and NEVER auto-approves.
- Duplicates stay rejected; correcting into a duplicate rejects as REJECTED_DUPLICATE.
- Original extracted values remain untouched in extractions (READER_A).
- Audit log records who changed what (old -> new) for headers and lines.
- Sensitive edits (iban, supplier_tax_id, total) are highlighted and original bank
  mismatch warnings remain visible.
- X-Service-Key is strictly blocked from correction and export endpoints.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import AuditEvent, Base, Document, Extraction, JournalEntry
from app.db.seed import seed_database
from app.db.session import get_db
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import generate_dataset  # noqa: E402


@pytest.fixture()
def corr_env(
    tmp_path: Path,
) -> Generator[
    tuple[TestClient, Settings, sessionmaker[Session], list[dict[str, object]]],
    None,
    None,
]:
    db_file = tmp_path / "corr.db"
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
        jwt_secret_key="test_jwt_secret_key_for_corrections_32chars",
        n8n_service_key="test_n8n_service_key_for_corrections_32ch",
    )

    def _override_get_db() -> Generator[Session, None, None]:
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    pdf_dir = tmp_path / "pdfs"
    manifest_path = tmp_path / "manifest.jsonl"
    generate_dataset(
        split="dev",
        count=80,
        seed=77,
        out_dir=pdf_dir,
        manifest_path=manifest_path,
        clean_ratio=0.30,
    )
    recs = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    with TestClient(app) as client:
        yield client, test_settings, testing_session_local, recs

    app.dependency_overrides.clear()
    engine.dispose()


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _ingest_rec(
    client: TestClient,
    token: str,
    rec: dict[str, object],
    filename: str | None = None,
) -> dict[str, object]:
    pdf_path = Path(str(rec["file_path"]))
    if not pdf_path.is_absolute():
        pdf_path = REPO_ROOT / pdf_path
    resp = client.post(
        "/api/v1/documents/ingest",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename or pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _find_rec(
    recs: list[dict[str, object]],
    *,
    fault_type: str,
    input_type: str = "DIGITAL_PDF",
    language: str = "en",
    arabic_digits: bool = False,
) -> dict[str, object]:
    for r in recs:
        if (
            r["fault_type"] == fault_type
            and r["input_type"] == input_type
            and r["language"] == language
            and bool(r.get("use_arabic_digits")) == arabic_digits
        ):
            return r
    raise AssertionError(
        f"No record for fault={fault_type}, input={input_type}, "
        f"lang={language}, arDig={arabic_digits}"
    )


def _extraction_payload(parsed_json: dict[str, object]) -> dict[str, object]:
    return {
        "supplier_name": parsed_json.get("supplier_name"),
        "supplier_tax_id": parsed_json.get("supplier_tax_id"),
        "invoice_number": parsed_json.get("invoice_number"),
        "invoice_date": parsed_json.get("invoice_date"),
        "due_date": parsed_json.get("due_date"),
        "currency": parsed_json.get("currency"),
        "po_number": parsed_json.get("po_number"),
        "iban": parsed_json.get("iban"),
        "net": parsed_json.get("net"),
        "vat_rate": parsed_json.get("vat_rate"),
        "vat_amount": parsed_json.get("vat_amount"),
        "total": parsed_json.get("total"),
        "lines": parsed_json.get("lines") or [],
    }


def test_correction_saves_reruns_rules_and_never_auto_approves(corr_env) -> None:
    client, _, sf, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    ing = _ingest_rec(client, tok, math_rec)
    doc_id = ing["document_id"]
    assert ing["verdict"] == "EXCEPTION_REVIEW"

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    corrected = _extraction_payload(orig)
    correct_total = Decimal(str(orig["net"])) + Decimal(str(orig["vat_amount"]))
    corrected["total"] = f"{correct_total:.2f}"

    resp = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=corrected,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "EXCEPTION_REVIEW"
    assert body["rerun_verdict"] == "AUTO_APPROVED" or body["rerun_verdict"] == "EXCEPTION_REVIEW"
    # Even if every rule passes, corrected invoice MUST stay EXCEPTION_REVIEW until human decides
    assert body["state"] != "AUTO_APPROVED"
    assert body["state"] != "POSTED"

    # Zero MATH discrepancies remain after fixing total
    assert not any(d["code"] == "MATH" for d in body["discrepancies"])

    with sf() as db:
        doc = db.get(Document, doc_id)
        assert doc is not None and doc.state == "EXCEPTION_REVIEW"
        jes = db.scalars(select(JournalEntry).where(JournalEntry.document_id == doc_id)).all()
        assert jes == []


def test_corrected_invoice_posts_only_after_human_approval_with_reason(corr_env) -> None:
    client, _, sf, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    corrected = _extraction_payload(orig)
    correct_total = Decimal(str(orig["net"])) + Decimal(str(orig["vat_amount"]))
    corrected["total"] = f"{correct_total:.2f}"

    save_resp = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=corrected,
    )
    assert save_resp.status_code == 200, save_resp.text

    # Approving without a written reason must fail 400 (using a second user due to 4-eyes rule)
    admin_tok = _login(client, "admin@veriledger.local", "Admin123!")
    bad_approve = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"decision": "APPROVED", "reason_text": "   "},
    )
    assert bad_approve.status_code == 400

    # Approving with a written reason by a second user posts balanced JE using corrected total
    good_approve = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "decision": "APPROVED",
            "reason_code": "MANUAL_OVERRIDE",
            "reason_text": "Verified corrected total against signed PDF.",
        },
    )
    assert good_approve.status_code == 200, good_approve.text
    assert good_approve.json()["state"] == "POSTED"
    assert good_approve.json()["journal_entry_number"]

    with sf() as db:
        je = db.scalar(select(JournalEntry).where(JournalEntry.document_id == doc_id))
        assert je is not None
        total_dr = sum(ln.debit for ln in je.lines)
        total_cr = sum(ln.credit for ln in je.lines)
        assert total_dr == total_cr
        ap_credit = sum(ln.credit for ln in je.lines if ln.account_code == "2000")
        assert ap_credit == correct_total


def test_original_extraction_preserved_and_audit_logs_who_old_new(corr_env) -> None:
    client, _, sf, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    orig_total_before = orig["total"]
    orig_desc_before = orig["lines"][0]["description"]

    corrected = _extraction_payload(orig)
    new_total = f"{Decimal(str(orig['net'])) + Decimal(str(orig['vat_amount'])):.2f}"
    corrected["total"] = new_total
    corrected["lines"][0]["description"] = "Corrected Line Description"

    resp = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=corrected,
    )
    assert resp.status_code == 200, resp.text

    with sf() as db:
        ext_a = db.scalar(
            select(Extraction).where(
                Extraction.document_id == doc_id, Extraction.reader == "READER_A"
            )
        )
        assert ext_a is not None
        # Original READER_A JSON must be untouched
        assert ext_a.parsed_json["total"] == orig_total_before
        assert ext_a.parsed_json["lines"][0]["description"] == orig_desc_before

        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity_id == str(doc_id),
                AuditEvent.action == "EXTRACTION_CORRECTED",
            )
        )
        assert audit is not None
        assert audit.actor_user_id is not None
        assert audit.actor_role == "reviewer"
        assert audit.payload["actor_email"] == "reviewer@veriledger.local"
        changes = {c["field"]: (c["old"], c["new"]) for c in audit.payload["changes"]}
        assert "total" in changes
        assert Decimal(str(changes["total"][0])) == Decimal(str(orig_total_before))
        assert Decimal(str(changes["total"][1])) == Decimal(new_total)
        assert "lines[0].description" in changes
        assert changes["lines[0].description"][1] == "Corrected Line Description"


def test_duplicates_stay_rejected_and_recheck_catches_corrected_duplicate(corr_env) -> None:
    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")

    # Ingest a clean invoice so it is posted in the DB
    clean_rec = _find_rec(recs, fault_type="CLEAN", input_type="DIGITAL_PDF", language="en")
    clean_ing = _ingest_rec(client, tok, clean_rec)
    assert clean_ing["verdict"] == "AUTO_APPROVED"
    clean_detail = client.get(
        f"/api/v1/documents/{clean_ing['document_id']}",
        headers={"Authorization": f"Bearer {tok}"},
    ).json()
    clean_orig = next(
        e["parsed_json"] for e in clean_detail["extractions"] if e["reader"] == "READER_A"
    )

    # Ingest a DUP_NUMBER invoice -> REJECTED_DUPLICATE cannot be corrected
    dup_rec = _find_rec(recs, fault_type="DUP_NUMBER", input_type="DIGITAL_PDF", language="en")
    dup_ing = _ingest_rec(client, tok, dup_rec)
    if dup_ing["verdict"] == "REJECTED_DUPLICATE" and dup_ing["document_id"] is not None:
        dup_resp = client.post(
            f"/api/v1/exceptions/{dup_ing['document_id']}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=_extraction_payload(clean_orig),
        )
        assert dup_resp.status_code == 409

    # Ingest an EXCEPTION_REVIEW invoice and edit its invoice_number to match the clean posted one
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    math_ing = _ingest_rec(client, tok, math_rec)
    doc_id = math_ing["document_id"]
    math_detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    math_orig = next(
        e["parsed_json"] for e in math_detail["extractions"] if e["reader"] == "READER_A"
    )
    edited = _extraction_payload(math_orig)
    edited["supplier_tax_id"] = clean_orig["supplier_tax_id"]
    edited["invoice_number"] = f"{clean_orig['invoice_number']}"

    resp = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=edited,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["state"] == "REJECTED_DUPLICATE"
    assert any(d["code"] == "DUP_NUMBER" for d in body["discrepancies"])

    # Once REJECTED_DUPLICATE, neither /correct nor /decide may proceed
    assert (
        client.post(
            f"/api/v1/exceptions/{doc_id}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=edited,
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/v1/exceptions/{doc_id}/decide",
            headers={"Authorization": f"Bearer {tok}"},
            json={"decision": "APPROVED", "reason_text": "Attempt override"},
        ).status_code
        == 409
    )


def test_sensitive_fields_highlighted_and_original_bank_mismatch_persists(corr_env) -> None:
    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    bank_rec = _find_rec(recs, fault_type="BANK_CHANGED", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, bank_rec)["document_id"]

    vendors = client.get("/api/v1/vendors", headers={"Authorization": f"Bearer {tok}"}).json()
    real_vendor = next(v for v in vendors if v["tax_id"] == bank_rec["supplier_tax_id"])

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    orig_iban = orig["iban"]

    corrected = _extraction_payload(orig)
    corrected["iban"] = real_vendor["iban"]
    corrected["supplier_tax_id"] = "310-999-001"
    corrected["total"] = f"{Decimal(str(orig['total'])) + Decimal('10.00'):.2f}"

    resp = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=corrected,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body["sensitive_fields_changed"]) == {"iban", "supplier_tax_id", "total"}
    assert body["original_bank_mismatch"] is not None
    assert body["original_bank_mismatch"]["actual_value"] == orig_iban
    assert body["original_bank_mismatch"]["expected_value"] == real_vendor["iban"]
    assert any(d["code"] == "BANK_CHANGED" for d in body["discrepancies"])

    refreshed = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    assert set(refreshed["sensitive_fields_changed"]) == {"iban", "supplier_tax_id", "total"}
    assert refreshed["original_bank_mismatch"] is not None
    assert any(d["code"] == "BANK_CHANGED" for d in refreshed["discrepancies"])


def test_service_key_blocked_from_correction_and_export_endpoints(corr_env) -> None:
    client, settings, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]
    payload = {"supplier_name": "Test", "lines": []}

    # X-Service-Key alone -> blocked
    r1 = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"X-Service-Key": settings.n8n_service_key},
        json=payload,
    )
    assert r1.status_code in (401, 403)
    r2 = client.get(
        "/api/v1/corrections/export",
        headers={"X-Service-Key": settings.n8n_service_key},
    )
    assert r2.status_code in (401, 403)

    # X-Service-Key alongside valid Bearer JWT -> still strictly 403
    r3 = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={
            "Authorization": f"Bearer {tok}",
            "X-Service-Key": settings.n8n_service_key,
        },
        json=payload,
    )
    assert r3.status_code == 403
    r4 = client.get(
        "/api/v1/corrections/export",
        headers={
            "Authorization": f"Bearer {tok}",
            "X-Service-Key": settings.n8n_service_key,
        },
    )
    assert r4.status_code == 403


def test_line_item_correction_reruns_qty_over_and_blocks_incomplete_posting(corr_env) -> None:
    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")

    # (a) Bump qty massively -> triggers QTY_OVER on rerun
    over_qty = _extraction_payload(orig)
    over_qty["lines"][0]["quantity"] = "999"
    unit_p = Decimal(str(over_qty["lines"][0]["unit_price"]))
    over_qty["lines"][0]["line_total"] = f"{Decimal('999') * unit_p:.2f}"
    r_qty = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=over_qty,
    )
    assert r_qty.status_code == 200, r_qty.text
    assert any(d["code"] == "QTY_OVER" for d in r_qty.json()["discrepancies"])

    # (b) Clear line quantity to None -> triggers FIELD_MISSING and manual approve returns 400
    incomplete = _extraction_payload(orig)
    incomplete["lines"][0]["quantity"] = None
    r_inc = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=incomplete,
    )
    assert r_inc.status_code == 200, r_inc.text
    assert any(d["code"] == "FIELD_MISSING" for d in r_inc.json()["discrepancies"])

    bad_post = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {tok}"},
        json={"decision": "APPROVED", "reason_text": "Try posting incomplete line"},
    )
    assert bad_post.status_code == 400


def test_export_corrections_jsonl_and_json_labelled_data(corr_env) -> None:
    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    corrected = _extraction_payload(orig)
    corrected["total"] = f"{Decimal(str(orig['net'])) + Decimal(str(orig['vat_amount'])):.2f}"

    assert (
        client.post(
            f"/api/v1/exceptions/{doc_id}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=corrected,
        ).status_code
        == 200
    )

    exp_jsonl = client.get(
        "/api/v1/corrections/export?format=jsonl",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert exp_jsonl.status_code == 200
    assert "application/x-ndjson" in exp_jsonl.headers["content-type"]
    lines = [json.loads(line) for line in exp_jsonl.text.splitlines() if line.strip()]
    assert len(lines) == 1
    row = lines[0]
    required_keys = {
        "document_id",
        "correction_id",
        "filename",
        "sha256",
        "input_type",
        "language",
        "document_state",
        "reader_a_engine",
        "original_extraction",
        "corrected_extraction",
        "field_changes",
        "sensitive_fields_changed",
        "had_original_bank_mismatch",
        "corrected_by_user_id",
        "corrected_by_email",
        "corrected_at",
    }
    assert required_keys.issubset(row.keys())
    assert row["document_id"] == doc_id
    assert row["corrected_by_email"] == "reviewer@veriledger.local"
    assert "total" in row["sensitive_fields_changed"]

    exp_json = client.get(
        "/api/v1/corrections/export?format=json",
        headers={"Authorization": f"Bearer {tok}"},
    )
    assert exp_json.status_code == 200
    arr = exp_json.json()
    assert isinstance(arr, list) and len(arr) == 1
    assert arr[0]["correction_id"] == row["correction_id"]


def test_c1_zero_lines_blocked_on_correct_and_posting(corr_env) -> None:
    from app.schemas.invoice import ExtractedInvoice
    from app.services.posting import PostingError, post_approved_invoice

    client, _, sf, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")
    no_lines = _extraction_payload(orig)
    no_lines["lines"] = []

    r = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=no_lines,
    )
    assert r.status_code == 400

    # Defense in depth: post_approved_invoice itself must reject empty lines
    with sf() as db:
        doc = db.get(Document, doc_id)
        assert doc is not None
        doc.state = "APPROVED"
        empty_inv = ExtractedInvoice.model_validate(no_lines)
        with pytest.raises(PostingError, match="no line items"):
            post_approved_invoice(
                db,
                document=doc,
                extracted=empty_inv,
                matched_lines=[],
                correlation_id=doc.correlation_id,
                actor_user_id=1,
                actor_role="reviewer",
            )


def test_h1_reviewer_introduced_bank_mismatch_not_labeled_original(corr_env) -> None:
    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]

    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")

    # Correction 1: reviewer introduces a mismatched IBAN (original IBAN was valid)
    c1 = _extraction_payload(orig)
    c1["iban"] = "EG000000000000000000000001"
    r1 = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=c1,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["had_original_bank_mismatch"] is False
    assert r1.json()["original_bank_mismatch"] is None

    # Correction 2: reviewer edits total -> must STILL NOT mislabel c1's IBAN as original mismatch
    c2 = dict(c1)
    c2["total"] = f"{Decimal(str(orig['net'])) + Decimal(str(orig['vat_amount'])):.2f}"
    r2 = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {tok}"},
        json=c2,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["had_original_bank_mismatch"] is False
    assert r2.json()["original_bank_mismatch"] is None

    exp = client.get(
        "/api/v1/corrections/export?format=json",
        headers={"Authorization": f"Bearer {tok}"},
    ).json()
    assert len(exp) == 1
    assert exp[0]["had_original_bank_mismatch"] is False


def test_m1_nan_and_infinity_rejected_with_422_and_fail_closed_in_parser(corr_env) -> None:
    from app.schemas.invoice import _parse_decimal

    assert _parse_decimal("NaN") is None
    assert _parse_decimal("Infinity") is None
    assert _parse_decimal("-Infinity") is None

    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]
    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")

    for field, bad_val in (("total", "NaN"), ("net", "Infinity"), ("vat_amount", "-Infinity")):
        payload = _extraction_payload(orig)
        payload[field] = bad_val
        r = client.post(
            f"/api/v1/exceptions/{doc_id}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=payload,
        )
        assert r.status_code == 422, f"{field}={bad_val} returned {r.status_code}: {r.text}"

    for attr, bad_val in (("quantity", "NaN"), ("unit_price", "Infinity"), ("line_total", "NaN")):
        payload = _extraction_payload(orig)
        payload["lines"] = [dict(ln) for ln in payload["lines"]]  # type: ignore[union-attr]
        payload["lines"][0][attr] = bad_val  # type: ignore[index]
        r = client.post(
            f"/api/v1/exceptions/{doc_id}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=payload,
        )
        assert r.status_code == 422, f"line.{attr}={bad_val} returned {r.status_code}: {r.text}"


def test_m2_duplicate_on_correction_notifies_n8n(corr_env) -> None:
    from unittest.mock import patch

    client, _, _, recs = corr_env
    tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")

    clean_rec = _find_rec(recs, fault_type="CLEAN", input_type="DIGITAL_PDF", language="en")
    clean_ing = _ingest_rec(client, tok, clean_rec)
    clean_detail = client.get(
        f"/api/v1/documents/{clean_ing['document_id']}",
        headers={"Authorization": f"Bearer {tok}"},
    ).json()
    clean_orig = next(
        e["parsed_json"] for e in clean_detail["extractions"] if e["reader"] == "READER_A"
    )

    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, tok, math_rec)["document_id"]
    math_detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {tok}"}
    ).json()
    math_orig = next(
        e["parsed_json"] for e in math_detail["extractions"] if e["reader"] == "READER_A"
    )
    edited = _extraction_payload(math_orig)
    edited["supplier_tax_id"] = clean_orig["supplier_tax_id"]
    edited["invoice_number"] = clean_orig["invoice_number"]

    with patch("app.api.routes.notify_n8n_decision", return_value=True) as mock_notify:
        r = client.post(
            f"/api/v1/exceptions/{doc_id}/correct",
            headers={"Authorization": f"Bearer {tok}"},
            json=edited,
        )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "REJECTED_DUPLICATE"
    mock_notify.assert_called_once()
    assert mock_notify.call_args.kwargs["decision"] == "REJECTED_DUPLICATE"


def test_h2_four_eyes_blocks_same_user_approval_after_sensitive_edit(corr_env) -> None:
    client, _, _, recs = corr_env
    rev_tok = _login(client, "reviewer@veriledger.local", "Reviewer123!")
    admin_tok = _login(client, "admin@veriledger.local", "Admin123!")

    math_rec = _find_rec(recs, fault_type="MATH", input_type="DIGITAL_PDF", language="en")
    doc_id = _ingest_rec(client, rev_tok, math_rec)["document_id"]
    detail = client.get(
        f"/api/v1/documents/{doc_id}", headers={"Authorization": f"Bearer {rev_tok}"}
    ).json()
    orig = next(e["parsed_json"] for e in detail["extractions"] if e["reader"] == "READER_A")

    # Reviewer edits a sensitive field (total)
    edited = _extraction_payload(orig)
    edited["total"] = f"{Decimal(str(orig['net'])) + Decimal(str(orig['vat_amount'])):.2f}"
    r_edit = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json=edited,
    )
    assert r_edit.status_code == 200, r_edit.text

    # Same user attempting to approve their own sensitive edit must be blocked (403)
    self_approve = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"decision": "APPROVED", "reason_text": "Self-approving my own sensitive edit"},
    )
    assert self_approve.status_code == 403

    # Even if a second user later makes a non-sensitive edit, the original sensitive editor
    # still cannot approve their own sensitive change
    follow_up = dict(edited)
    follow_up["supplier_name"] = "Updated Supplier Display Name"
    r_follow = client.post(
        f"/api/v1/exceptions/{doc_id}/correct",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json=follow_up,
    )
    assert r_follow.status_code == 200, r_follow.text

    still_blocked = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {rev_tok}"},
        json={"decision": "APPROVED", "reason_text": "Try bypassing 4-eyes via second edit"},
    )
    assert still_blocked.status_code == 403

    # The second user (who did NOT edit any sensitive field) CAN approve with a written reason
    second_user_approve = client.post(
        f"/api/v1/exceptions/{doc_id}/decide",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"decision": "APPROVED", "reason_text": "Independent 4-eyes verification complete."},
    )
    assert second_user_approve.status_code == 200, second_user_approve.text
    assert second_user_approve.json()["state"] == "POSTED"
