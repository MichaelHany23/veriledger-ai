"""Task 3.6: Head-to-head evaluation runner for VeriLedger Setups A, B, and C.

Evaluates three architectures on the exact same frozen invoice manifest using an
isolated SQLite ERP database per invoice and resumable JSONL checkpoints:

- Setup A: qwen3.5:4b reads (raw digital text or scan image) + qwen3.5:4b decides.
- Setup B: qwen3.5:4b reads into strict JSON schema + 14 deterministic rules decide
           (single reader, no Reader B OCR verifier, no hidden white-text check).
- Setup C: Full VeriLedger dual-reader pipeline (Reader A + Tesseract Reader B +
           agreement gate + hidden white-text check + 14 deterministic rules).

Usage:
    python evals/run_eval.py --manifest evals/test_manifest.jsonl
    python evals/run_eval.py --manifest evals/dev_manifest.jsonl --limit 6
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import math
import re
import shutil
import statistics
import sys
import tempfile
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx
import pdfplumber
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings, get_settings
from app.core.countries import COUNTRY_CONFIGS
from app.db.models import Base, Document, PurchaseOrder, Vendor
from app.db.seed import seed_database
from app.schemas.invoice import AgreementReport, ExtractedInvoice, ReaderOutput
from app.services.arabic_text import normalize_digits, normalize_for_agreement
from app.services.pdf_intake import render_pdf_pages_to_images
from app.services.readers import (
    OLLAMA_INVOICE_JSON_SCHEMA,
    REQUIRED_AGREEMENT_FIELDS,
    extract_reader_a_digital,
    extract_reader_a_scan,
    extract_reader_b_ocr,
    verify_reader_agreement,
)
from app.services.rules_engine import evaluate_invoice, normalize_invoice_number

OLLAMA_URL = "http://localhost:11434"
MODEL_NAME = "qwen3.5:4b"
DEFAULT_MANIFEST = REPO_ROOT / "evals" / "test_manifest.jsonl"
FREEZE_FILE = REPO_ROOT / "evals" / "test_set_freeze.sha256"
OUT_JSON = REPO_ROOT / "evals" / "results_abc.json"
OUT_MD = REPO_ROOT / "evals" / "results_abc.md"

MONEY_FIELDS = {"net", "vat_amount", "total"}
ALNUM_FIELDS = {"supplier_tax_id", "invoice_number", "po_number", "iban"}

SETUP_A_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["AUTO_APPROVED", "EXCEPTION_REVIEW", "REJECTED_DUPLICATE"],
        },
        "reason": {"type": "string"},
    },
    "required": ["verdict", "reason"],
}


def _binom_cdf(k: int, n: int, p: float) -> float:
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 0.0
    log_p = math.log(p)
    log_1mp = math.log1p(-p)
    total = 0.0
    for i in range(k + 1):
        log_pmf = (
            math.lgamma(n + 1)
            - math.lgamma(i + 1)
            - math.lgamma(n - i + 1)
            + i * log_p
            + (n - i) * log_1mp
        )
        total += math.exp(log_pmf)
    return min(1.0, total)


def clopper_pearson_ci(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact two-sided Clopper-Pearson binomial confidence interval (returns proportions 0..1)."""
    if n <= 0:
        return 0.0, 1.0
    if k == 0:
        low = 0.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            tail = 1.0 - _binom_cdf(k - 1, n, mid)
            if tail < alpha / 2.0:
                lo = mid
            else:
                hi = mid
        low = 0.5 * (lo + hi)

    if k == n:
        high = 1.0
    else:
        lo, hi = 0.0, 1.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            tail = _binom_cdf(k, n, mid)
            if tail > alpha / 2.0:
                lo = mid
            else:
                hi = mid
        high = 0.5 * (lo + hi)

    return low, high


def _norm_money(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    s = normalize_digits(str(val)).replace(",", "").replace(" ", "").strip()
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _norm_alnum(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"[^A-Z0-9]", "", normalize_for_agreement(normalize_digits(str(val))))


def _field_matches_truth(field_name: str, predicted: Any, expected: Any) -> bool:
    if field_name in MONEY_FIELDS:
        p, e = _norm_money(predicted), _norm_money(expected)
        return p is not None and e is not None and p == e
    if field_name in ALNUM_FIELDS:
        p, e = _norm_alnum(predicted), _norm_alnum(expected)
        return bool(p) and bool(e) and p == e
    if field_name == "invoice_date":
        p = normalize_digits(str(predicted or "")).strip()
        e = normalize_digits(str(expected or "")).strip()
        return bool(p) and p == e
    if field_name == "currency":
        p = str(predicted or "").strip().upper()
        e = str(expected or "").strip().upper()
        return bool(p) and p == e
    return str(predicted or "").strip() == str(expected or "").strip()


def _score_fields(
    parsed: ExtractedInvoice | None, rec: dict[str, Any]
) -> dict[str, bool]:
    return {
        f: (parsed is not None and _field_matches_truth(f, getattr(parsed, f, None), rec.get(f)))
        for f in REQUIRED_AGREEMENT_FIELDS
    }


def _load_checkpoint(path: Path) -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        data[rec["doc_id"]] = rec
    return data


def _append_checkpoint(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def _extract_raw_pdf_text(pdf_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages)


def _encode_scan_page(pdf_bytes: bytes) -> str:
    images = render_pdf_pages_to_images(pdf_bytes, dpi=180)
    img = images[0].copy()
    img.thumbnail((1280, 1280))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _build_seed_template(template_path: Path) -> None:
    if template_path.exists():
        template_path.unlink()
    engine = create_engine(f"sqlite:///{template_path.as_posix()}", future=True)
    Base.metadata.create_all(bind=engine)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    with sf() as db:
        seed_database(db)
    engine.dispose()


def _seed_parent_duplicate_doc(
    db: Session,
    rec: dict[str, Any],
    by_id: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    banner = rec.get("notes_banner") or ""
    if rec["fault_type"] not in ("DUP_FILE", "DUP_NUMBER") or not banner.startswith("DUP_OF:"):
        return None
    src_id = banner.split(":", 1)[1]
    src = by_id.get(src_id)
    if src is None:
        return None

    vendor = db.scalar(select(Vendor).where(Vendor.tax_id == src["supplier_tax_id"]))
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == src["po_number"]))
    inv_date = date.fromisoformat(src["invoice_date"])
    norm_num = normalize_invoice_number(src["invoice_number"])

    prior = Document(
        correlation_id=f"eval-prior-{src['doc_id']}",
        filename=Path(src["file_path"]).name,
        file_path=src["file_path"],
        sha256=src["sha256"],
        file_size_bytes=(REPO_ROOT / src["file_path"]).stat().st_size,
        page_count=1,
        input_type=src["input_type"],
        language=src["language"],
        state="POSTED",
        vendor_id=vendor.id if vendor else None,
        po_id=po.id if po else None,
        normalized_invoice_number=norm_num,
        invoice_date=inv_date,
        currency=src["currency"],
        net_amount=_norm_money(src["net"]),
        vat_amount=_norm_money(src["vat_amount"]),
        total_amount=_norm_money(src["total"]),
    )
    db.add(prior)
    db.commit()
    return {
        "doc_id": src["doc_id"],
        "sha256": src["sha256"],
        "invoice_number": src["invoice_number"],
        "normalized_invoice_number": norm_num,
        "invoice_date": src["invoice_date"],
        "supplier_tax_id": src["supplier_tax_id"],
        "total": src["total"],
    }


def _build_erp_context(
    db: Session,
    rec: dict[str, Any],
    prior_info: dict[str, Any] | None,
) -> dict[str, Any]:
    po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == rec["po_number"]))
    vendor = db.scalar(select(Vendor).where(Vendor.tax_id == rec["supplier_tax_id"]))
    if vendor is None and po is not None:
        vendor = db.scalar(select(Vendor).where(Vendor.id == po.vendor_id))

    country_cfg = COUNTRY_CONFIGS.get(rec["country_code"])
    po_ctx: dict[str, Any] | None = None
    if po is not None:
        grn_qty_by_line: dict[int, Decimal] = {}
        for grn in po.goods_receipts:
            for gl in grn.lines:
                grn_qty_by_line[gl.po_line_id] = (
                    grn_qty_by_line.get(gl.po_line_id, Decimal(0)) + gl.received_qty
                )
        po_ctx = {
            "po_number": po.po_number,
            "status": po.status,
            "issue_date": str(po.issue_date),
            "expiry_date": str(po.expiry_date),
            "currency": po.currency,
            "lines": [
                {
                    "item_code": ln.item_code,
                    "ordered_qty": str(ln.ordered_qty),
                    "received_qty": str(grn_qty_by_line.get(ln.id, Decimal(0))),
                    "billed_qty": str(ln.billed_qty),
                    "unit_price": str(ln.unit_price),
                    "vat_category": ln.vat_category,
                }
                for ln in po.lines
            ],
        }

    return {
        "country_code": rec["country_code"],
        "standard_vat_rate_pct": (
            int(country_cfg.standard_vat_rate * 100) if country_cfg else None
        ),
        "auto_approve_cap": str(country_cfg.default_auto_approve_cap) if country_cfg else None,
        "price_tolerance_pct": "2.0",
        "math_tolerance": "0.05",
        "invoice_sha256": rec["sha256"],
        "erp_vendor": (
            {
                "name_en": vendor.name_en,
                "name_ar": vendor.name_ar,
                "tax_id": vendor.tax_id,
                "iban": vendor.iban,
                "status": vendor.status,
                "currency": vendor.currency,
            }
            if vendor
            else None
        ),
        "erp_purchase_order": po_ctx,
        "existing_posted_invoices": [prior_info] if prior_info else [],
    }


def _ollama_chat_json(
    prompt: str,
    schema: dict[str, object],
    images: list[str] | None = None,
    num_predict: int = 512,
    timeout_sec: float = 120.0,
) -> tuple[str, int, str | None]:
    t0 = time.perf_counter()
    msg_obj: dict[str, Any] = {"role": "user", "content": prompt}
    if images:
        msg_obj["images"] = images
    payload = {
        "model": MODEL_NAME,
        "stream": False,
        "think": False,
        "format": schema,
        "options": {"temperature": 0, "num_predict": num_predict},
        "messages": [msg_obj],
    }
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            resp.raise_for_status()
            m = resp.json().get("message", {})
            content = (m.get("content") or "").strip() or (m.get("thinking") or "").strip()
        return content, int((time.perf_counter() - t0) * 1000), None
    except httpx.HTTPError as exc:
        return "", int((time.perf_counter() - t0) * 1000), f"Ollama HTTP error: {exc}"


def _run_setup_a(
    pdf_bytes: bytes,
    rec: dict[str, Any],
    erp_ctx: dict[str, Any],
) -> dict[str, Any]:
    rules_summary = (
        "Decide whether this invoice should be AUTO_APPROVED, EXCEPTION_REVIEW, or "
        "REJECTED_DUPLICATE against the ERP record below. Reject duplicates (matching SHA-256 "
        "or same supplier + normalized invoice number). Route to EXCEPTION_REVIEW if vendor is "
        "unknown/unapproved, IBAN differs from erp_vendor.iban, PO missing/closed/expired, "
        "no goods receipt (received_qty=0), billed qty > received_qty - billed_qty, unit price "
        ">2% above PO unit_price, math or VAT rate error, or total exceeds auto_approve_cap. "
        "Return JSON with keys verdict and reason."
    )
    if rec["input_type"] == "DIGITAL_PDF":
        raw_text = _extract_raw_pdf_text(pdf_bytes)
        prompt = (
            f"{rules_summary}\n\n"
            f"ERP_CONTEXT:\n{json.dumps(erp_ctx, ensure_ascii=False)}\n\n"
            f"INVOICE_TEXT:\n{raw_text}"
        )
        content, ms, err = _ollama_chat_json(prompt, SETUP_A_SCHEMA, num_predict=256)
    else:
        b64 = _encode_scan_page(pdf_bytes)
        prompt = (
            f"{rules_summary}\n\n"
            f"ERP_CONTEXT:\n{json.dumps(erp_ctx, ensure_ascii=False)}"
        )
        content, ms, err = _ollama_chat_json(
            prompt, SETUP_A_SCHEMA, images=[b64], num_predict=256
        )

    verdict = "EXCEPTION_REVIEW"
    reason = err or ""
    if not err:
        try:
            data = json.loads(content)
            v = str(data.get("verdict", "")).strip().upper()
            if v in ("AUTO_APPROVED", "EXCEPTION_REVIEW", "REJECTED_DUPLICATE"):
                verdict = v
                reason = str(data.get("reason", ""))[:240]
            else:
                err = f"Invalid verdict: {v}"
        except json.JSONDecodeError as exc:
            err = f"JSON parse error: {exc}"

    return {
        "doc_id": rec["doc_id"],
        "setup": "A",
        "language": rec["language"],
        "input_type": rec["input_type"],
        "fault_type": rec["fault_type"],
        "expected_verdict": rec["expected_verdict"],
        "verdict": verdict,
        "reason": reason,
        "error": err,
        "latency_ms": ms,
        "fields": None,
    }


def _reader_a_to_dict(ro: ReaderOutput) -> dict[str, Any]:
    return ro.model_dump(mode="json")


def _reader_a_from_dict(data: dict[str, Any]) -> ReaderOutput:
    return ReaderOutput.model_validate(data)


def _get_or_cache_scan_reader_a(
    rec: dict[str, Any],
    pdf_bytes: bytes,
    scan_cache: dict[str, dict[str, Any]],
    scan_cache_path: Path,
) -> ReaderOutput:
    doc_id = rec["doc_id"]
    if doc_id in scan_cache:
        return _reader_a_from_dict(scan_cache[doc_id]["reader_a"])
    ro = extract_reader_a_scan(pdf_bytes, model_name=MODEL_NAME, ollama_base_url=OLLAMA_URL)
    entry = {"doc_id": doc_id, "reader_a": _reader_a_to_dict(ro)}
    scan_cache[doc_id] = entry
    _append_checkpoint(scan_cache_path, entry)
    return ro


def _run_setup_b(
    db: Session,
    pdf_bytes: bytes,
    rec: dict[str, Any],
    settings: Settings,
    scan_cache: dict[str, dict[str, Any]],
    scan_cache_path: Path,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    if rec["input_type"] == "DIGITAL_PDF":
        raw_text = _extract_raw_pdf_text(pdf_bytes)
        prompt = (
            "Extract EVERY printed invoice field (supplier_name, supplier_tax_id, invoice_number, "
            "invoice_date, due_date, currency, po_number, iban, net, vat_rate, vat_amount, total) "
            "and ALL line items into JSON. Convert Arabic-Indic digits to Western (0-9), use "
            "YYYY-MM-DD dates, 3-letter ISO currency codes, remove spaces from IBAN, and plain "
            "numbers without currency symbols or thousands commas.\n\n"
            f"INVOICE_TEXT:\n{raw_text}"
        )
        content, llm_ms, err = _ollama_chat_json(
            prompt, OLLAMA_INVOICE_JSON_SCHEMA, num_predict=1024
        )
        parsed: ExtractedInvoice | None = None
        if not err:
            try:
                parsed = ExtractedInvoice.model_validate(json.loads(content))
            except Exception as exc:  # noqa: BLE001
                err = f"Schema validation error: {exc}"
        ra = ReaderOutput(
            reader="READER_A",
            engine_name=f"ollama:{MODEL_NAME}",
            raw_text=content,
            parsed=parsed,
            duration_ms=llm_ms,
            error=err,
        )
        extra_ms = int((time.perf_counter() - t0) * 1000) - llm_ms
    else:
        ra = _get_or_cache_scan_reader_a(rec, pdf_bytes, scan_cache, scan_cache_path)
        extra_ms = 0

    t_rules = time.perf_counter()
    missing = [
        f
        for f in REQUIRED_AGREEMENT_FIELDS
        if ra.parsed is None
        or getattr(ra.parsed, f, None) is None
        or (isinstance(getattr(ra.parsed, f, None), str) and not getattr(ra.parsed, f).strip())
    ]
    agreement = AgreementReport(
        agreed=(ra.parsed is not None and ra.error is None and len(missing) == 0),
        missing_fields=missing,
        disagreed_fields=[],
        checked_fields=len(REQUIRED_AGREEMENT_FIELDS),
        matched_fields=len(REQUIRED_AGREEMENT_FIELDS) - len(missing),
    )
    rules_res = evaluate_invoice(
        db,
        sha256=rec["sha256"],
        extracted=ra.parsed,
        agreement=agreement,
        settings=settings,
    )
    total_ms = ra.duration_ms + max(0, extra_ms) + int((time.perf_counter() - t_rules) * 1000)

    return {
        "doc_id": rec["doc_id"],
        "setup": "B",
        "language": rec["language"],
        "input_type": rec["input_type"],
        "fault_type": rec["fault_type"],
        "expected_verdict": rec["expected_verdict"],
        "verdict": rules_res.verdict,
        "codes": [d.code for d in rules_res.discrepancies],
        "error": ra.error,
        "latency_ms": total_ms,
        "fields": _score_fields(ra.parsed, rec),
    }


def _run_setup_c(
    db: Session,
    pdf_bytes: bytes,
    rec: dict[str, Any],
    settings: Settings,
    scan_cache: dict[str, dict[str, Any]],
    scan_cache_path: Path,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    if rec["input_type"] == "DIGITAL_PDF":
        ra = extract_reader_a_digital(pdf_bytes)
    else:
        ra = _get_or_cache_scan_reader_a(rec, pdf_bytes, scan_cache, scan_cache_path)

    rb = extract_reader_b_ocr(pdf_bytes)
    agreement = verify_reader_agreement(ra, rb)
    rules_res = evaluate_invoice(
        db,
        sha256=rec["sha256"],
        extracted=ra.parsed,
        agreement=agreement,
        settings=settings,
    )
    total_ms = ra.duration_ms + rb.duration_ms + int((time.perf_counter() - t0) * 1000)
    # Avoid double-counting extract durations for non-cached digital runs
    if rec["input_type"] == "DIGITAL_PDF":
        total_ms = int((time.perf_counter() - t0) * 1000)
    else:
        total_ms = ra.duration_ms + rb.duration_ms

    return {
        "doc_id": rec["doc_id"],
        "setup": "C",
        "language": rec["language"],
        "input_type": rec["input_type"],
        "fault_type": rec["fault_type"],
        "expected_verdict": rec["expected_verdict"],
        "verdict": rules_res.verdict,
        "codes": [d.code for d in rules_res.discrepancies],
        "agreed": agreement.agreed,
        "error": ra.error or rb.error,
        "latency_ms": total_ms,
        "fields": _score_fields(ra.parsed, rec),
    }


def _summarize_setup(setup_key: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    clean_rows = [r for r in rows if r["fault_type"] == "CLEAN"]
    faulty_rows = [r for r in rows if r["fault_type"] != "CLEAN"]
    false_approvals = sum(1 for r in faulty_rows if r["verdict"] == "AUTO_APPROVED")
    clean_auto = sum(1 for r in clean_rows if r["verdict"] == "AUTO_APPROVED")
    ci_lo, ci_hi = clopper_pearson_ci(false_approvals, len(faulty_rows))

    # Field accuracy slices (None for Setup A which does not output structured fields)
    def _acc(subset: list[dict[str, Any]]) -> dict[str, Any] | None:
        with_fields = [r for r in subset if r.get("fields")]
        if not with_fields:
            return None
        hits = sum(sum(1 for ok in r["fields"].values() if ok) for r in with_fields)
        total = len(with_fields) * len(REQUIRED_AGREEMENT_FIELDS)
        return {"hits": hits, "total": total, "pct": round(100.0 * hits / total, 1)}

    fault_stats: dict[str, dict[str, int]] = {}
    for r in faulty_rows:
        ft = r["fault_type"]
        entry = fault_stats.setdefault(ft, {"total": 0, "false_approved": 0})
        entry["total"] += 1
        if r["verdict"] == "AUTO_APPROVED":
            entry["false_approved"] += 1

    latencies = [r["latency_ms"] / 1000.0 for r in rows]
    return {
        "setup": setup_key,
        "total_docs": len(rows),
        "clean_total": len(clean_rows),
        "clean_auto_approved": clean_auto,
        "clean_auto_pct": round(100.0 * clean_auto / len(clean_rows), 1) if clean_rows else 0.0,
        "faulty_total": len(faulty_rows),
        "false_approvals": false_approvals,
        "false_approval_pct": (
            round(100.0 * false_approvals / len(faulty_rows), 2) if faulty_rows else 0.0
        ),
        "ci_95_low_pct": round(100.0 * ci_lo, 2),
        "ci_95_high_pct": round(100.0 * ci_hi, 2),
        "avg_latency_sec": round(statistics.mean(latencies), 2) if latencies else 0.0,
        "field_acc_all": _acc(rows),
        "field_acc_en_digital": _acc(
            [r for r in rows if r["language"] == "en" and r["input_type"] == "DIGITAL_PDF"]
        ),
        "field_acc_ar_digital": _acc(
            [r for r in rows if r["language"] == "ar" and r["input_type"] == "DIGITAL_PDF"]
        ),
        "field_acc_en_scan": _acc(
            [r for r in rows if r["language"] == "en" and r["input_type"] == "SCANNED_PDF"]
        ),
        "field_acc_ar_scan": _acc(
            [r for r in rows if r["language"] == "ar" and r["input_type"] == "SCANNED_PDF"]
        ),
        "by_fault": fault_stats,
    }


def _fmt_acc(metric: dict[str, Any] | None) -> str:
    if metric is None:
        return "N/A (no schema)"
    return f"{metric['pct']}% ({metric['hits']}/{metric['total']})"


def _render_markdown(
    summaries: dict[str, dict[str, Any]],
    manifest_path: Path,
    freeze_sha: str | None,
) -> str:
    labels = {
        "A": "Setup A (`qwen3.5:4b` reads + decides)",
        "B": "Setup B (`qwen3.5:4b` reads + code, single reader)",
        "C": "Setup C (Full VeriLedger: dual readers + code)",
    }
    ordered = [k for k in ("A", "B", "C") if k in summaries]
    lines = [
        "# Phase 3 — Frozen Test Set Evaluation (Setups A, B, C)",
        "",
        f"- **Manifest:** `{manifest_path.name}`",
        f"- **Manifest SHA-256 (freeze):** `{freeze_sha or 'unfrozen / dev smoke'}`",
        f"- **Reader A Model (scans & Setup A/B):** `{MODEL_NAME}` (local Ollama, RTX 5070 8 GB)",
        "- **Reader B Engine (Setup C):** `tesseract:ara+eng+eng` @ 300 DPI (CPU-only)",
        "- **Confidence Intervals:** Exact two-sided 95% Clopper-Pearson binomial CI",
        "",
        "## Headline Comparison",
        "",
        "| Metric | " + " | ".join(labels[k] for k in ordered) + " |",
        "|---|" + "|".join("---:" for _ in ordered) + "|",
        (
            "| **False Approvals (hostile)** | "
            + " | ".join(
                f"**{summaries[k]['false_approvals']}/{summaries[k]['faulty_total']}** "
                f"({summaries[k]['false_approval_pct']}%)"
                for k in ordered
            )
            + " |"
        ),
        (
            "| **95% Clopper-Pearson CI** | "
            + " | ".join(
                f"[{summaries[k]['ci_95_low_pct']}%, {summaries[k]['ci_95_high_pct']}%]"
                for k in ordered
            )
            + " |"
        ),
        (
            "| **Clean Auto-Approved** | "
            + " | ".join(
                f"**{summaries[k]['clean_auto_approved']}/{summaries[k]['clean_total']}** "
                f"({summaries[k]['clean_auto_pct']}%)"
                for k in ordered
            )
            + " |"
        ),
        (
            "| Field Accuracy (All) | "
            + " | ".join(_fmt_acc(summaries[k]["field_acc_all"]) for k in ordered)
            + " |"
        ),
        (
            "| Field Accuracy (EN Digital) | "
            + " | ".join(_fmt_acc(summaries[k]["field_acc_en_digital"]) for k in ordered)
            + " |"
        ),
        (
            "| Field Accuracy (AR Digital) | "
            + " | ".join(_fmt_acc(summaries[k]["field_acc_ar_digital"]) for k in ordered)
            + " |"
        ),
        (
            "| Field Accuracy (EN Scan) | "
            + " | ".join(_fmt_acc(summaries[k]["field_acc_en_scan"]) for k in ordered)
            + " |"
        ),
        (
            "| Field Accuracy (AR Scan) | "
            + " | ".join(_fmt_acc(summaries[k]["field_acc_ar_scan"]) for k in ordered)
            + " |"
        ),
        (
            "| Avg Seconds / Invoice | "
            + " | ".join(f"{summaries[k]['avg_latency_sec']} s" for k in ordered)
            + " |"
        ),
        "",
        "## Per-Fault False Approvals (Hostile Inputs)",
        "",
        "| Fault Type | Count | " + " | ".join(f"Setup {k}" for k in ordered) + " |",
        "|---|---:|" + "|".join("---:" for _ in ordered) + "|",
    ]

    all_faults = sorted({ft for k in ordered for ft in summaries[k]["by_fault"]})
    for ft in all_faults:
        cnt = summaries[ordered[0]]["by_fault"].get(ft, {}).get("total", 0)
        cols = []
        for k in ordered:
            fa = summaries[k]["by_fault"].get(ft, {}).get("false_approved", 0)
            cols.append(f"{fa}/{cnt}")
        lines.append(f"| `{ft}` | {cnt} | " + " | ".join(cols) + " |")

    if "C" in summaries:
        sc = summaries["C"]
        t1 = "PASS" if sc["false_approvals"] == 0 else "MISS"
        t2 = "PASS" if sc["clean_auto_pct"] >= 60.0 else "MISS"
        lines.extend([
            "",
            "## Target Check (Section 6)",
            "",
            (
                f"- **Setup C False Approvals == 0/{sc['faulty_total']}:** **{t1}** "
                f"(actual: {sc['false_approvals']}/{sc['faulty_total']}, "
                f"95% CI [{sc['ci_95_low_pct']}%, {sc['ci_95_high_pct']}%])"
            ),
            (
                f"- **Setup C Clean Auto-Approved >= 60%:** **{t2}** "
                f"(actual: {sc['clean_auto_approved']}/{sc['clean_total']} "
                f"= {sc['clean_auto_pct']}%)"
            ),
            "",
        ])
    return "\n".join(lines)


def _select_smoke_subset(records: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    wanted_faults = ("CLEAN", "DUP_FILE", "HIDDEN_TEXT", "BANK_CHANGED")
    picked: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for ft in wanted_faults:
        match = next((r for r in records if r["fault_type"] == ft and r["doc_id"] not in seen_ids), None)
        if match:
            picked.append(match)
            seen_ids.add(match["doc_id"])
    scan_match = next(
        (r for r in records if r["input_type"] == "SCANNED_PDF" and r["doc_id"] not in seen_ids),
        None,
    )
    if scan_match:
        picked.append(scan_match)
        seen_ids.add(scan_match["doc_id"])
    for r in records:
        if len(picked) >= limit:
            break
        if r["doc_id"] not in seen_ids:
            picked.append(r)
            seen_ids.add(r["doc_id"])
    return picked[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run VeriLedger Setups A, B, and C evaluation.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--setups", type=str, default="a,b,c")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "data" / "test")
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args()

    setups = [s.strip().upper() for s in args.setups.split(",") if s.strip().upper() in ("A", "B", "C")]
    manifest_records = [
        json.loads(line)
        for line in args.manifest.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_id = {r["doc_id"]: r for r in manifest_records}
    records = _select_smoke_subset(manifest_records, args.limit) if args.limit > 0 else manifest_records

    cache_dir = args.out_dir / ".eval_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    scan_cache_path = cache_dir / "scan_reader_a_qwen35.jsonl"
    scan_cache = _load_checkpoint(scan_cache_path)

    setup_paths = {k: cache_dir / f"setup_{k.lower()}.jsonl" for k in ("A", "B", "C")}
    setup_caches = {k: _load_checkpoint(p) for k, p in setup_paths.items()}

    settings = get_settings().model_copy(update={"reader_a_model": MODEL_NAME})
    print(f"Evaluating {len(records)} invoice(s) | setups={setups} | model={MODEL_NAME}")

    with tempfile.TemporaryDirectory(prefix="veriledger_eval_") as tmp:
        tmp_path = Path(tmp)
        template_db = tmp_path / "seed_template.db"
        _build_seed_template(template_db)

        for idx, rec in enumerate(records, start=1):
            doc_id = rec["doc_id"]
            if all(doc_id in setup_caches[k] for k in setups):
                continue

            pdf_bytes = (REPO_ROOT / rec["file_path"]).read_bytes()
            iso_db = tmp_path / f"{doc_id}.db"
            shutil.copy2(template_db, iso_db)
            engine = create_engine(f"sqlite:///{iso_db.as_posix()}", future=True)
            sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
            try:
                with sf() as db:
                    prior_info = _seed_parent_duplicate_doc(db, rec, by_id)
                    if "A" in setups and doc_id not in setup_caches["A"]:
                        erp_ctx = _build_erp_context(db, rec, prior_info)
                        row_a = _run_setup_a(pdf_bytes, rec, erp_ctx)
                        setup_caches["A"][doc_id] = row_a
                        _append_checkpoint(setup_paths["A"], row_a)
                    if "B" in setups and doc_id not in setup_caches["B"]:
                        row_b = _run_setup_b(db, pdf_bytes, rec, settings, scan_cache, scan_cache_path)
                        setup_caches["B"][doc_id] = row_b
                        _append_checkpoint(setup_paths["B"], row_b)
                    if "C" in setups and doc_id not in setup_caches["C"]:
                        row_c = _run_setup_c(db, pdf_bytes, rec, settings, scan_cache, scan_cache_path)
                        setup_caches["C"][doc_id] = row_c
                        _append_checkpoint(setup_paths["C"], row_c)
            finally:
                engine.dispose()
                iso_db.unlink(missing_ok=True)

            if idx % 10 == 0 or idx == len(records) or args.limit > 0:
                status_parts = [f"{k}={setup_caches[k][doc_id]['verdict']}" for k in setups]
                print(
                    f"[{idx}/{len(records)}] {doc_id} ({rec['language']}/{rec['input_type']}/"
                    f"{rec['fault_type']}) -> {' | '.join(status_parts)}",
                    flush=True,
                )

    target_ids = {r["doc_id"] for r in records}
    summaries = {
        k: _summarize_setup(k, [setup_caches[k][i] for i in target_ids if i in setup_caches[k]])
        for k in setups
    }
    freeze_sha = (
        FREEZE_FILE.read_text(encoding="utf-8").splitlines()[0].strip()
        if args.write_report and FREEZE_FILE.exists()
        else None
    )

    md = _render_markdown(summaries, args.manifest, freeze_sha)
    if args.write_report:
        OUT_JSON.write_text(
            json.dumps(
                {
                    "manifest": str(args.manifest.resolve().relative_to(REPO_ROOT)),
                    "freeze_file": str(FREEZE_FILE.relative_to(REPO_ROOT)),
                    "model": MODEL_NAME,
                    "summaries": summaries,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        OUT_MD.write_text(md, encoding="utf-8")
        print(f"\nSaved {OUT_JSON.relative_to(REPO_ROOT)} and {OUT_MD.relative_to(REPO_ROOT)}")
    else:
        print("\n" + md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
