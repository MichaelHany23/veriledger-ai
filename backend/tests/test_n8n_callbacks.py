"""Unit and API tests for the FastAPI <-> n8n Wait-node callback loop & SSRF guardrails."""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.models import Base
from app.db.seed import seed_database
from app.db.session import get_db
from app.main import app
from app.services.n8n_callback import ResumeURLError, validate_resume_url

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import generate_dataset  # noqa: E402


@pytest.fixture()
def n8n_api_env(tmp_path: Path) -> Generator[tuple[TestClient, Settings, Path], None, None]:
    db_file = tmp_path / "n8n_cb.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with sf() as db:
        seed_database(db)

    test_settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        upload_dir=str(tmp_path / "uploads"),
        jwt_secret_key="test_jwt_secret_key_for_n8n_cb_32chars",
        n8n_service_key="test_n8n_service_key_for_cb_32chars",
        n8n_allowed_resume_hosts="n8n,localhost,127.0.0.1",
    )

    def _override_db() -> Generator[Session, None, None]:
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    pdf_dir = tmp_path / "pdfs"
    generate_dataset(
        split="dev",
        count=30,
        seed=42,
        out_dir=pdf_dir,
        manifest_path=tmp_path / "manifest.jsonl",
        clean_ratio=0.34,
    )

    with TestClient(app) as client:
        yield client, test_settings, pdf_dir

    app.dependency_overrides.clear()
    engine.dispose()


def _pick_digital_fault(pdf_dir: Path, fault_type: str) -> Path:
    recs = [
        json.loads(line)
        for line in (pdf_dir.parent / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    rec = next(
        r for r in recs if r["fault_type"] == fault_type and r["input_type"] == "DIGITAL_PDF"
    )
    return Path(rec["file_path"])


def test_ssrf_resume_url_validation() -> None:
    cfg = Settings(n8n_allowed_resume_hosts="n8n,localhost,127.0.0.1")
    assert validate_resume_url("http://n8n:5678/webhook-waiting/42", cfg).startswith("http://n8n")
    assert validate_resume_url("http://localhost:5678/webhook-waiting/99", cfg)

    for bad_url in (
        "",
        "file:///etc/passwd",
        "http://169.254.169.254/latest/meta-data/",
        "https://evil.example.com/steal",
        "ftp://n8n:5678/hook",
    ):
        with pytest.raises(ResumeURLError):
            validate_resume_url(bad_url, cfg)


def test_resume_host_override_rewrites_localhost_safely(
    n8n_api_env: tuple[TestClient, Settings, Path],
) -> None:
    """When running in Docker, localhost resume URLs rewrite to host.docker.internal if allowed."""
    client, settings, pdf_dir = n8n_api_env
    override_settings = settings.model_copy(
        update={
            "n8n_allowed_resume_hosts": "n8n,localhost,127.0.0.1,host.docker.internal",
            "n8n_resume_host_override": "host.docker.internal",
        }
    )
    app.dependency_overrides[get_settings] = lambda: override_settings

    rev_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@veriledger.local", "password": "Reviewer123!"},
    ).json()["access_token"]
    rev_h = {"Authorization": f"Bearer {rev_tok}"}
    svc_h = {"X-Service-Key": override_settings.n8n_service_key}

    bank_pdf = _pick_digital_fault(pdf_dir, "BANK_CHANGED")
    r = client.post(
        "/api/v1/documents/ingest",
        headers=svc_h,
        files={"file": (bank_pdf.name, bank_pdf.read_bytes(), "application/pdf")},
    )
    assert r.status_code == 200
    doc_id = r.json()["document_id"]

    reg = client.post(
        f"/api/v1/documents/{doc_id}/resume-url",
        headers=svc_h,
        json={"resume_url": "http://localhost:5678/webhook-waiting/exec-777?signature=abc"},
    )
    assert reg.status_code == 200

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    with patch("app.services.n8n_callback.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_resp

        dec = client.post(
            f"/api/v1/exceptions/{doc_id}/decide",
            headers=rev_h,
            json={"decision": "REJECTED", "reason_code": "BANK_MISMATCH"},
        )
        assert dec.status_code == 200
        assert dec.json()["n8n_resumed"] is True
        called_url = mock_client.post.call_args.args[0]
        assert called_url == "http://host.docker.internal:5678/webhook-waiting/exec-777?signature=abc"

    # Disallowed override host still fails closed (SSRF guardrail preserved)
    blocked_settings = settings.model_copy(
        update={
            "n8n_allowed_resume_hosts": "n8n,localhost,127.0.0.1",
            "n8n_resume_host_override": "evil.example.com",
        }
    )
    app.dependency_overrides[get_settings] = lambda: blocked_settings
    price_pdf = _pick_digital_fault(pdf_dir, "PRICE_OVER")
    r2 = client.post(
        "/api/v1/documents/ingest",
        headers=svc_h,
        files={"file": (price_pdf.name, price_pdf.read_bytes(), "application/pdf")},
    )
    doc_id_2 = r2.json()["document_id"]
    client.post(
        f"/api/v1/documents/{doc_id_2}/resume-url",
        headers=svc_h,
        json={"resume_url": "http://localhost:5678/webhook-waiting/exec-888"},
    )
    with patch("app.services.n8n_callback.httpx.Client") as mock_client_cls:
        dec2 = client.post(
            f"/api/v1/exceptions/{doc_id_2}/decide",
            headers=rev_h,
            json={"decision": "REJECTED", "reason_code": "PRICE_OVERCHARGE"},
        )
        assert dec2.status_code == 200
        assert dec2.json()["n8n_resumed"] is False
        mock_client_cls.assert_not_called()


def test_resume_url_callback_fires_on_human_decision_and_survives_n8n_outage(
    n8n_api_env: tuple[TestClient, Settings, Path],
) -> None:
    client, settings, pdf_dir = n8n_api_env
    rev_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "reviewer@veriledger.local", "password": "Reviewer123!"},
    ).json()["access_token"]
    rev_h = {"Authorization": f"Bearer {rev_tok}"}
    svc_h = {"X-Service-Key": settings.n8n_service_key}

    price_pdf = _pick_digital_fault(pdf_dir, "PRICE_OVER")
    bank_pdf = _pick_digital_fault(pdf_dir, "BANK_CHANGED")

    # 1. Ingest PRICE_OVER -> EXCEPTION_REVIEW
    r1 = client.post(
        "/api/v1/documents/ingest",
        headers=svc_h,
        files={"file": (price_pdf.name, price_pdf.read_bytes(), "application/pdf")},
    )
    assert r1.status_code == 200
    doc_id_1 = r1.json()["document_id"]

    # Auth guard: reviewer JWT cannot call service-key-only resume-url endpoint
    assert (
        client.post(
            f"/api/v1/documents/{doc_id_1}/resume-url",
            headers=rev_h,
            json={"resume_url": "http://n8n:5678/webhook-waiting/1"},
        ).status_code
        == 401
    )

    # SSRF guard: evil host rejected with 400
    assert (
        client.post(
            f"/api/v1/documents/{doc_id_1}/resume-url",
            headers=svc_h,
            json={"resume_url": "https://evil.example.com/exfil"},
        ).status_code
        == 400
    )

    # Register valid n8n Wait resume URL
    reg = client.post(
        f"/api/v1/documents/{doc_id_1}/resume-url",
        headers=svc_h,
        json={"resume_url": "http://n8n:5678/webhook-waiting/exec-101"},
    )
    assert reg.status_code == 200
    assert reg.json()["n8n_resume_url"] == "http://n8n:5678/webhook-waiting/exec-101"

    # Approve via logged-in reviewer -> FastAPI posts decision to n8n resume URL
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.raise_for_status.return_value = None
    with patch("app.services.n8n_callback.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.return_value = mock_resp

        dec = client.post(
            f"/api/v1/exceptions/{doc_id_1}/decide",
            headers=rev_h,
            json={
                "decision": "APPROVED",
                "reason_code": "APPROVED_SURCHARGE",
                "reason_text": "Verified approved surcharge with procurement",
            },
        )
        assert dec.status_code == 200
        body = dec.json()
        assert body["state"] == "POSTED"
        assert body["n8n_resumed"] is True
        mock_client.post.assert_called_once()
        call_url = mock_client.post.call_args.args[0]
        call_payload = mock_client.post.call_args.kwargs["json"]
        assert call_url == "http://n8n:5678/webhook-waiting/exec-101"
        assert call_payload["decision"] == "APPROVED"
        assert call_payload["state"] == "POSTED"
        assert call_payload["journal_entry_number"] == body["journal_entry_number"]

    # 2. Resilience: when n8n is down, rejection STILL commits cleanly & logs N8N_RESUME_FAILED
    r2 = client.post(
        "/api/v1/documents/ingest",
        headers=svc_h,
        files={"file": (bank_pdf.name, bank_pdf.read_bytes(), "application/pdf")},
    )
    doc_id_2 = r2.json()["document_id"]
    client.post(
        f"/api/v1/documents/{doc_id_2}/resume-url",
        headers=svc_h,
        json={"resume_url": "http://n8n:5678/webhook-waiting/exec-202"},
    )
    with patch("app.services.n8n_callback.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.post.side_effect = httpx.ConnectError("n8n unreachable")

        dec2 = client.post(
            f"/api/v1/exceptions/{doc_id_2}/decide",
            headers=rev_h,
            json={"decision": "REJECTED", "reason_code": "BANK_MISMATCH"},
        )
        assert dec2.status_code == 200
        assert dec2.json()["state"] == "REJECTED"
        assert dec2.json()["n8n_resumed"] is False

    audit = client.get(f"/api/v1/audit?entity_id={doc_id_2}", headers=rev_h).json()
    assert any(a["action"] == "N8N_RESUME_FAILED" for a in audit)

    # 3. Error workflow callback: mark_failed works on non-posted doc, blocked on POSTED doc
    assert (
        client.post(
            f"/api/v1/documents/{doc_id_1}/mark-failed",
            headers=svc_h,
            json={"error_message": "cannot fail posted doc"},
        ).status_code
        == 409
    )
    mf = client.post(
        f"/api/v1/documents/{doc_id_2}/mark-failed",
        headers=svc_h,
        json={"correlation_id": "err-corr-99", "error_message": "Downstream webhook timeout"},
    )
    assert mf.status_code == 200
    assert mf.json()["state"] == "FAILED"
