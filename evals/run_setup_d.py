"""Phase 5 — Task 5.3: Evaluate Setup D (QLoRA Fine-Tuned Qwen3-VL-2B on Arabic Scans)
and generate the complete Setups A, B, C, D report + 3-way Arabic Scan ablation.

Usage:
    .venv\\Scripts\\python.exe evals\\run_setup_d.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import statistics
import sys
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
for p in (str(REPO_ROOT), str(BACKEND_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import get_settings
from app.schemas.invoice import ExtractedInvoice, ExtractedLine, ReaderOutput
from app.services.arabic_text import normalize_digits
from app.services.readers import (
    REQUIRED_AGREEMENT_FIELDS,
    extract_reader_b_ocr,
    verify_reader_agreement,
)
from app.services.rules_engine import evaluate_invoice

from evals.run_eval import (
    FREEZE_FILE,
    _build_seed_template,
    _load_checkpoint,
    _score_fields,
    _seed_parent_duplicate_doc,
    _summarize_setup,
)

MANIFEST_PATH = REPO_ROOT / "evals" / "test_manifest.jsonl"
RESULTS_ABC_JSON = REPO_ROOT / "evals" / "results_abc.json"
TRAIN_METRICS_JSON = REPO_ROOT / "evals" / "phase5_qlora_train_metrics.json"
SETUP_C_CACHE = REPO_ROOT / "data" / "test" / ".eval_cache" / "setup_c.jsonl"
BASE2B_CACHE = REPO_ROOT / "data" / "test" / ".eval_cache" / "setup_d_base2b_ar_scans.jsonl"
FT2B_CACHE = REPO_ROOT / "data" / "test" / ".eval_cache" / "setup_d_ft2b_ar_scans.jsonl"
OUT_JSON = REPO_ROOT / "evals" / "results_abcd.json"
OUT_MD = REPO_ROOT / "evals" / "results_abcd.md"


def _to_decimal(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    s = normalize_digits(str(val)).replace(",", "").replace(" ", "").replace("%", "").strip()
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _coerce_extracted_invoice(raw: dict[str, Any] | None) -> ExtractedInvoice | None:
    if not isinstance(raw, dict):
        return None
    lines_out: list[ExtractedLine] = []
    raw_lines = raw.get("lines")
    if isinstance(raw_lines, list):
        for item in raw_lines:
            if not isinstance(item, dict):
                continue
            qty_raw = item.get("qty") if item.get("qty") is not None else item.get("quantity")
            lines_out.append(
                ExtractedLine(
                    item_code=str(item.get("sku") or item.get("item_code") or "") or None,
                    description=str(item.get("description") or "") or None,
                    quantity=_to_decimal(qty_raw),
                    unit_price=_to_decimal(item.get("unit_price")),
                    line_total=_to_decimal(item.get("line_total")),
                )
            )

    def _str_or_none(key: str) -> str | None:
        v = raw.get(key)
        if v is None:
            return None
        s = normalize_digits(str(v)).strip()
        return s if s else None

    vat_rate_raw = _to_decimal(raw.get("vat_rate"))
    if vat_rate_raw is not None and vat_rate_raw > Decimal(1):
        vat_rate_raw = vat_rate_raw / Decimal(100)

    return ExtractedInvoice(
        supplier_name=(
            str(raw.get("supplier_name")).strip() if raw.get("supplier_name") else None
        ),
        supplier_tax_id=_str_or_none("supplier_tax_id"),
        invoice_number=_str_or_none("invoice_number"),
        invoice_date=_str_or_none("invoice_date"),
        due_date=_str_or_none("due_date"),
        currency=(_str_or_none("currency") or "").upper() or None,
        po_number=_str_or_none("po_number"),
        iban=_str_or_none("iban"),
        net=_to_decimal(raw.get("net")),
        vat_rate=vat_rate_raw,
        vat_amount=_to_decimal(raw.get("vat_amount")),
        total=_to_decimal(raw.get("total")),
        lines=lines_out,
    )


def _load_2b_predictions(path: Path) -> dict[str, dict[str, Any]]:
    preds: dict[str, dict[str, Any]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        preds[row["id"]] = row
    return preds


def _eval_ar_scan_model(
    label: str,
    model_name: str,
    preds: dict[str, dict[str, Any]],
    ar_scans: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    template_db: Path,
    tmp_dir: Path,
    rb_cache: dict[str, ReaderOutput],
) -> list[dict[str, Any]]:
    settings = get_settings()
    rows: list[dict[str, Any]] = []

    for rec in ar_scans:
        doc_id = rec["doc_id"]
        pred = preds[doc_id]
        parsed = _coerce_extracted_invoice(pred.get("parsed"))
        ra = ReaderOutput(
            reader="A",
            engine_name=model_name,
            raw_text=pred.get("raw_text") or "",
            parsed=parsed,
            duration_ms=round(float(pred.get("latency_sec", 0.0)) * 1000),
            error=None if parsed is not None else "json_parse_failed",
        )
        if doc_id not in rb_cache:
            pdf_bytes = (REPO_ROOT / rec["file_path"]).read_bytes()
            rb_cache[doc_id] = extract_reader_b_ocr(pdf_bytes)
        rb = rb_cache[doc_id]
        agreement = verify_reader_agreement(ra, rb)

        db_copy = tmp_dir / f"{label}_{doc_id}.db"
        shutil.copy2(template_db, db_copy)
        engine = create_engine(f"sqlite:///{db_copy.as_posix()}", future=True)
        sf = sessionmaker(bind=engine, autoflush=False, autocommit=False)
        with sf() as db:
            _seed_parent_duplicate_doc(db, rec, by_id)
            db.commit()
            rules_res = evaluate_invoice(
                db,
                sha256=rec["sha256"],
                extracted=ra.parsed,
                agreement=agreement,
                settings=settings,
            )
        engine.dispose()
        db_copy.unlink(missing_ok=True)

        rows.append(
            {
                "doc_id": doc_id,
                "setup": label,
                "language": rec["language"],
                "input_type": rec["input_type"],
                "fault_type": rec["fault_type"],
                "use_arabic_digits": bool(rec.get("use_arabic_digits", False)),
                "expected_verdict": rec["expected_verdict"],
                "verdict": rules_res.verdict,
                "codes": [d.code for d in rules_res.discrepancies],
                "agreed": agreement.agreed,
                "parse_ok": bool(pred.get("parse_ok", False)),
                "error": ra.error or rb.error,
                "latency_ms": ra.duration_ms + rb.duration_ms,
                "reader_a_sec": float(pred.get("latency_sec", 0.0)),
                "peak_vram_mib": float(pred.get("peak_vram_mib", 0.0)),
                "fields": _score_fields(ra.parsed, rec),
            }
        )
    return rows


def _ar_scan_summary(
    name: str,
    rows: list[dict[str, Any]],
    ar_digit_ids: set[str],
) -> dict[str, Any]:
    clean = [r for r in rows if r["fault_type"] == "CLEAN"]
    faulty = [r for r in rows if r["fault_type"] != "CLEAN"]
    ar_dig = [r for r in rows if r["doc_id"] in ar_digit_ids]

    def _acc(subset: list[dict[str, Any]]) -> dict[str, Any]:
        hits = sum(sum(1 for ok in r["fields"].values() if ok) for r in subset)
        total = len(subset) * len(REQUIRED_AGREEMENT_FIELDS)
        return {"hits": hits, "total": total, "pct": round(100.0 * hits / total, 1) if total else 0.0}

    per_field = {
        f: {
            "hits": sum(1 for r in rows if r["fields"].get(f)),
            "total": len(rows),
            "pct": round(100.0 * sum(1 for r in rows if r["fields"].get(f)) / len(rows), 1),
        }
        for f in REQUIRED_AGREEMENT_FIELDS
    }

    return {
        "name": name,
        "count": len(rows),
        "parse_ok": sum(1 for r in rows if r.get("parse_ok", True)),
        "field_acc_all": _acc(rows),
        "field_acc_arabic_digits": _acc(ar_dig),
        "clean_auto_approved": sum(1 for r in clean if r["verdict"] == "AUTO_APPROVED"),
        "clean_total": len(clean),
        "false_approvals": sum(1 for r in faulty if r["verdict"] == "AUTO_APPROVED"),
        "faulty_total": len(faulty),
        "avg_total_latency_sec": round(statistics.mean(r["latency_ms"] / 1000.0 for r in rows), 2),
        "peak_vram_mib": round(max((r.get("peak_vram_mib", 0.0) for r in rows), default=0.0), 1),
        "per_field": per_field,
    }


def _verify_freeze(manifest_path: Path, freeze_file: Path) -> str:
    expected_hash = freeze_file.read_text(encoding="utf-8").strip().split()[0]
    actual_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    assert actual_hash == expected_hash, (
        f"Frozen test manifest hash mismatch! expected={expected_hash}, actual={actual_hash}"
    )
    return actual_hash


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Setup D and generate A-D report.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--freeze-file", type=Path, default=FREEZE_FILE)
    parser.add_argument("--results-abc", type=Path, default=RESULTS_ABC_JSON)
    parser.add_argument("--cache-dir", type=Path, default=REPO_ROOT / "data" / "test" / ".eval_cache")
    parser.add_argument("--out-json", type=Path, default=OUT_JSON)
    parser.add_argument("--out-md", type=Path, default=OUT_MD)
    args = parser.parse_args()

    manifest_path = args.manifest if args.manifest.is_absolute() else REPO_ROOT / args.manifest
    freeze_file = (
        args.freeze_file if args.freeze_file.is_absolute() else REPO_ROOT / args.freeze_file
    )
    results_abc_path = (
        args.results_abc if args.results_abc.is_absolute() else REPO_ROOT / args.results_abc
    )
    cache_dir = args.cache_dir if args.cache_dir.is_absolute() else REPO_ROOT / args.cache_dir
    out_json = args.out_json if args.out_json.is_absolute() else REPO_ROOT / args.out_json
    out_md = args.out_md if args.out_md.is_absolute() else REPO_ROOT / args.out_md

    freeze_sha = _verify_freeze(manifest_path, freeze_file)
    records = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_id = {r["doc_id"]: r for r in records}
    ar_scans = [
        r for r in records if r["language"].lower() == "ar" and r["input_type"] == "SCANNED_PDF"
    ]
    ar_digit_ids = {r["doc_id"] for r in ar_scans if r.get("use_arabic_digits")}

    abc_report = json.loads(results_abc_path.read_text(encoding="utf-8"))
    setup_c_rows = _load_checkpoint(cache_dir / "setup_c.jsonl")
    base2b_preds = _load_2b_predictions(cache_dir / "setup_d_base2b_ar_scans.jsonl")
    ft2b_preds = _load_2b_predictions(cache_dir / "setup_d_ft2b_ar_scans.jsonl")
    train_metrics = (
        json.loads(TRAIN_METRICS_JSON.read_text(encoding="utf-8"))
        if TRAIN_METRICS_JSON.exists()
        else {}
    )

    with tempfile.TemporaryDirectory(prefix="veriledger_setup_d_") as tmp:
        tmp_dir = Path(tmp)
        template_db = tmp_dir / "seed_template.db"
        _build_seed_template(template_db)
        rb_cache: dict[str, ReaderOutput] = {}

        base2b_ar_rows = _eval_ar_scan_model(
            "BASE_2B",
            "qwen3-vl-2b-base",
            base2b_preds,
            ar_scans,
            by_id,
            template_db,
            tmp_dir,
            rb_cache,
        )
        ft2b_ar_rows = _eval_ar_scan_model(
            "D",
            "qwen3-vl-2b-arabic-qlora",
            ft2b_preds,
            ar_scans,
            by_id,
            template_db,
            tmp_dir,
            rb_cache,
        )

    c_ar_rows = [setup_c_rows[r["doc_id"]] for r in ar_scans]
    ft2b_by_id = {r["doc_id"]: r for r in ft2b_ar_rows}
    setup_d_all_rows = [
        ft2b_by_id[r["doc_id"]] if r["doc_id"] in ft2b_by_id else setup_c_rows[r["doc_id"]]
        for r in records
    ]

    summary_d = _summarize_setup("D", setup_d_all_rows)
    ablation = {
        "base_2b": _ar_scan_summary("Un-tuned Qwen3-VL-2B (4-bit)", base2b_ar_rows, ar_digit_ids),
        "ft_2b": _ar_scan_summary("Fine-Tuned Qwen3-VL-2B (QLoRA)", ft2b_ar_rows, ar_digit_ids),
        "qwen35_4b": _ar_scan_summary("Qwen3.5-4B (Setup C)", c_ar_rows, ar_digit_ids),
    }

    ft_acc = ablation["ft_2b"]["field_acc_all"]["pct"]
    c_acc = ablation["qwen35_4b"]["field_acc_all"]["pct"]
    base_acc = ablation["base_2b"]["field_acc_all"]["pct"]
    d_false = summary_d["false_approvals"]

    adopt_ft_2b = (ft_acc > c_acc) and (d_false == 0)
    stop_rule_decision = (
        "ADOPT_FINETUNED_2B_FOR_AR_SCANS"
        if adopt_ft_2b
        else "KEEP_4B_DEFAULT_REPORT_HONESTLY"
    )
    stop_rule_reason = (
        f"Fine-tuned 2B beat 4B on frozen Arabic scans ({ft_acc}% vs {c_acc}%, "
        f"+{round(ft_acc - base_acc, 1)} pts over un-tuned 2B {base_acc}%) with "
        f"{d_false}/200 false approvals."
        if adopt_ft_2b
        else f"Fine-tuned 2B ({ft_acc}%, +{round(ft_acc - base_acc, 1)} pts over un-tuned 2B "
        f"{base_acc}%) did not beat 4B ({c_acc}%) on frozen Arabic scans (or had false approvals: "
        f"{d_false}/200). Per the Section 7 Stop Rule, keep Qwen3.5-4B as the production default "
        f"and report this result honestly."
    )

    report = {
        "freeze_sha256": freeze_sha,
        "setups": {
            "A": abc_report["summaries"]["A"],
            "B": abc_report["summaries"]["B"],
            "C": abc_report["summaries"]["C"],
            "D": summary_d,
        },
        "arabic_scan_ablation_53": ablation,
        "qlora_training": train_metrics,
        "stop_rule": {
            "decision": stop_rule_decision,
            "adopt_ft_2b": adopt_ft_2b,
            "reason": stop_rule_reason,
        },
    }
    out_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    # Render Markdown report
    sA, sB, sC, sD = (
        report["setups"]["A"],
        report["setups"]["B"],
        report["setups"]["C"],
        report["setups"]["D"],
    )
    aBase, aFt, a4B = ablation["base_2b"], ablation["ft_2b"], ablation["qwen35_4b"]
    n_ar = len(ar_scans)
    n_ar_dig = len(ar_digit_ids)
    n_ar_clean = a4B["clean_total"]
    n_ar_faulty = a4B["faulty_total"]
    manifest_rel = manifest_path.relative_to(REPO_ROOT).as_posix()

    md_lines = [
        "# VeriLedger (قَيد) — Complete Evaluation Results (Setups A, B, C, D)",
        "",
        f"- **Frozen Test Manifest:** `{manifest_rel}` ({len(records)} invoices: {sC['clean_total']} clean, {sC['faulty_total']} faulty; {n_ar} Arabic scans)",
        f"- **Manifest SHA-256 Verified:** `{freeze_sha}`",
        f"- **Section 7 Stop Rule Decision:** **`{stop_rule_decision}`** — {stop_rule_reason}",
        "",
        "## 1. End-to-End 300-Invoice Comparison (Setups A, B, C, D)",
        "",
        f"| Setup | Architecture | False Approvals / {sC['faulty_total']} (95% CI) | Clean Auto-Approved / {sC['clean_total']} | 9-Field Acc (All) | AR Scan Acc ({n_ar}) | Avg Latency |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
        f"| **A** | `qwen3.5:4b` reads + decides | `{sA['false_approvals']}/{sA['faulty_total']}` ({sA['false_approval_pct']}%, [{sA['ci_95_low_pct']}%, {sA['ci_95_high_pct']}%]) | `{sA['clean_auto_approved']}/{sA['clean_total']}` ({sA['clean_auto_pct']}%) | — | — | {sA['avg_latency_sec']}s |",
        f"| **B** | Same Reader A + 14 rules (no Reader B verifier) | `{sB['false_approvals']}/{sB['faulty_total']}` ({sB['false_approval_pct']}%, [{sB['ci_95_low_pct']}%, {sB['ci_95_high_pct']}%]) | `{sB['clean_auto_approved']}/{sB['clean_total']}` ({sB['clean_auto_pct']}%) | {sB['field_acc_all']['pct']}% | {sB['field_acc_ar_scan']['pct']}% | {sB['avg_latency_sec']}s |",
        f"| **C** | **Full VeriLedger** (Reader A + Tesseract Reader B + 14 rules) | **`{sC['false_approvals']}/{sC['faulty_total']}`** ({sC['false_approval_pct']}%, [{sC['ci_95_low_pct']}%, {sC['ci_95_high_pct']}%]) | **`{sC['clean_auto_approved']}/{sC['clean_total']}`** ({sC['clean_auto_pct']}%) | **{sC['field_acc_all']['pct']}%** | {sC['field_acc_ar_scan']['pct']}% | {sC['avg_latency_sec']}s |",
        f"| **D** | **Full VeriLedger + QLoRA 2B** (AR scans via FT 2B) | **`{sD['false_approvals']}/{sD['faulty_total']}`** ({sD['false_approval_pct']}%, [{sD['ci_95_low_pct']}%, {sD['ci_95_high_pct']}%]) | **`{sD['clean_auto_approved']}/{sD['clean_total']}`** ({sD['clean_auto_pct']}%) | **{sD['field_acc_all']['pct']}%** | **{sD['field_acc_ar_scan']['pct']}%** | {sD['avg_latency_sec']}s |",
        "",
        f"## 2. Three-Way Arabic Scan Ablation ({n_ar} Frozen Arabic Scans, Held-Out `TEST_*` Layouts)",
        "",
        f"| Reader A Model | Valid JSON | 9-Field Acc ({n_ar} AR Scans) | Arabic-Indic Digits Acc ({n_ar_dig}) | Clean Auto-Approved ({n_ar_clean}) | False Approvals ({n_ar_faulty}) | Avg Latency |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        f"| **Un-tuned `Qwen3-VL-2B` (4-bit)** | {aBase['parse_ok']}/{n_ar} | {aBase['field_acc_all']['pct']}% ({aBase['field_acc_all']['hits']}/{aBase['field_acc_all']['total']}) | {aBase['field_acc_arabic_digits']['pct']}% | {aBase['clean_auto_approved']}/{n_ar_clean} | {aBase['false_approvals']}/{n_ar_faulty} | {aBase['avg_total_latency_sec']}s |",
        f"| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | {aFt['parse_ok']}/{n_ar} | **{aFt['field_acc_all']['pct']}%** ({aFt['field_acc_all']['hits']}/{aFt['field_acc_all']['total']}) | **{aFt['field_acc_arabic_digits']['pct']}%** | {aFt['clean_auto_approved']}/{n_ar_clean} | {aFt['false_approvals']}/{n_ar_faulty} | {aFt['avg_total_latency_sec']}s |",
        f"| **`Qwen3.5-4B` (Setup C)** | {n_ar}/{n_ar} | {a4B['field_acc_all']['pct']}% ({a4B['field_acc_all']['hits']}/{a4B['field_acc_all']['total']}) | {a4B['field_acc_arabic_digits']['pct']}% | {a4B['clean_auto_approved']}/{n_ar_clean} | {a4B['false_approvals']}/{n_ar_faulty} | {a4B['avg_total_latency_sec']}s |",
        "",
        f"### Per-Field Accuracy on the {n_ar} Frozen Arabic Scans",
        "",
        "| Field | Un-tuned 2B | Fine-Tuned 2B (QLoRA) | Qwen3.5-4B (Setup C) |",
        "| :--- | :---: | :---: | :---: |",
    ]
    for f in REQUIRED_AGREEMENT_FIELDS:
        md_lines.append(
            f"| `{f}` | {aBase['per_field'][f]['pct']}% | "
            f"{aFt['per_field'][f]['pct']}% | {a4B['per_field'][f]['pct']}% |"
        )

    if train_metrics:
        md_lines.extend(
            [
                "",
                "## 3. Local QLoRA Training Summary (RTX 5070 8 GB, WSL2)",
                "",
                f"- **Base Model:** `{train_metrics.get('model_id')}` (4-bit NF4, `bfloat16`, prompt-masked `labels=-100`)",
                f"- **Training Data:** {train_metrics.get('train_samples')} train / {train_metrics.get('val_samples')} val synthetic Arabic scans (strictly `DEV_*` layouts: `{', '.join(train_metrics.get('train_layouts', []))}`)",
                f"- **LoRA Config:** `r={train_metrics.get('lora_r')}`, `alpha={train_metrics.get('lora_alpha')}`, `epochs={train_metrics.get('epochs')}`, `grad_accum={train_metrics.get('grad_accum')}`, `lr={train_metrics.get('lr')}`",
                f"- **Validation Loss:** `{train_metrics.get('val_loss_before')}` → **`{train_metrics.get('val_loss_after')}`**",
                f"- **Peak VRAM Reserved:** `{train_metrics.get('peak_reserved_mib')} MiB` / `{train_metrics.get('total_vram_mib')} MiB`",
                f"- **Training Time:** `{train_metrics.get('train_minutes')} min`",
            ]
        )

    out_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "setup_d_false_approvals": f"{sD['false_approvals']}/{sD['faulty_total']}",
                "setup_d_clean_auto": f"{sD['clean_auto_approved']}/{sD['clean_total']}",
                "ar_scan_acc_base_2b": aBase["field_acc_all"]["pct"],
                "ar_scan_acc_ft_2b": aFt["field_acc_all"]["pct"],
                "ar_scan_acc_4b": a4B["field_acc_all"]["pct"],
                "stop_rule": stop_rule_decision,
                "out_md": out_md.relative_to(REPO_ROOT).as_posix(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
