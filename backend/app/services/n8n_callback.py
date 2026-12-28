"""SSRF-safe n8n Wait-node resume callback helper."""

from __future__ import annotations

from urllib.parse import urlparse, urlunparse

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import Document
from app.services.posting import record_audit_event


class ResumeURLError(ValueError):
    """Raised when an n8n resume URL fails scheme or host allow-list validation."""


def validate_resume_url(url: str, settings: Settings | None = None) -> str:
    """Validate that an n8n resume URL uses http(s) and targets an allowed n8n host."""
    cfg = settings or get_settings()
    cleaned = (url or "").strip()
    if not cleaned:
        raise ResumeURLError("Resume URL cannot be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ResumeURLError(f"Unsupported resume URL scheme '{parsed.scheme}'.")
    if not parsed.hostname:
        raise ResumeURLError("Resume URL must include a hostname.")

    allowed = {h.strip().lower() for h in cfg.n8n_allowed_resume_hosts.split(",") if h.strip()}
    if parsed.hostname.lower() not in allowed:
        raise ResumeURLError(
            f"Resume URL host '{parsed.hostname}' is not in allowed hosts {sorted(allowed)}."
        )
    return cleaned


def notify_n8n_decision(
    db: Session,
    *,
    doc: Document,
    decision: str,
    reason_code: str | None,
    reason_text: str | None,
    decided_by_email: str,
    journal_entry_number: str | None,
    settings: Settings | None = None,
) -> bool:
    """POST the committed human decision back to n8n's Wait-node resume URL.

    Never raises: if n8n is unreachable, logs N8N_RESUME_FAILED in audit_events and returns False
    so the human decision and AP ledger posting remain safely committed.
    """
    if not doc.n8n_resume_url:
        return False

    cfg = settings or get_settings()
    try:
        target_url = validate_resume_url(doc.n8n_resume_url, settings=cfg)
        if cfg.n8n_resume_host_override:
            parsed = urlparse(target_url)
            if (parsed.hostname or "").lower() in ("localhost", "127.0.0.1"):
                override_host = cfg.n8n_resume_host_override.strip()
                netloc = f"{override_host}:{parsed.port}" if parsed.port else override_host
                rewritten = urlunparse(parsed._replace(netloc=netloc))
                target_url = validate_resume_url(rewritten, settings=cfg)
    except ResumeURLError as exc:
        record_audit_event(
            db,
            correlation_id=doc.correlation_id,
            entity_type="document",
            entity_id=doc.id,
            action="N8N_RESUME_FAILED",
            actor_role="system",
            payload={"error": str(exc)},
        )
        db.commit()
        return False

    payload = {
        "document_id": doc.id,
        "correlation_id": doc.correlation_id,
        "decision": decision,
        "state": doc.state,
        "reason_code": reason_code,
        "reason_text": reason_text,
        "decided_by": decided_by_email,
        "journal_entry_number": journal_entry_number,
    }
    try:
        with httpx.Client(timeout=cfg.n8n_callback_timeout_sec) as client:
            resp = client.post(
                target_url,
                json=payload,
                headers={"X-Service-Key": cfg.n8n_service_key},
            )
            resp.raise_for_status()
        record_audit_event(
            db,
            correlation_id=doc.correlation_id,
            entity_type="document",
            entity_id=doc.id,
            action="N8N_WORKFLOW_RESUMED",
            actor_role="system",
            payload={"resume_url": target_url, "status_code": resp.status_code},
        )
        db.commit()
        return True
    except httpx.HTTPError as exc:
        record_audit_event(
            db,
            correlation_id=doc.correlation_id,
            entity_type="document",
            entity_id=doc.id,
            action="N8N_RESUME_FAILED",
            actor_role="system",
            payload={"resume_url": target_url, "error": str(exc)},
        )
        db.commit()
        return False
