"""Task 3.4: Head-to-head Reader A 4B vision model shootout (qwen3.5:4b vs qwen3-vl:4b).

Benchmarks both models on a balanced 10-invoice scanned subset from data/dev/ (5 AR, 5 EN)
against ground-truth dev_manifest.jsonl and the exact same Reader B (Tesseract) baseline.

Usage:
    python evals/bench_reader_a.py
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.arabic_text import normalize_digits, normalize_for_agreement
from app.services.readers import (
    REQUIRED_AGREEMENT_FIELDS,
    extract_reader_a_scan,
    extract_reader_b_ocr,
    verify_reader_agreement,
)

MODELS = ("qwen3.5:4b", "qwen3-vl:4b")
OLLAMA_URL = "http://localhost:11434"
MANIFEST_PATH = REPO_ROOT / "evals" / "dev_manifest.jsonl"
OUT_JSON = REPO_ROOT / "evals" / "phase3_reader_a_shootout.json"
OUT_MD = REPO_ROOT / "evals" / "phase3_reader_a_shootout.md"

TARGET_DOC_IDS: tuple[str, ...] = (
    # English (5)
    "dev_0003_en",
    "dev_0011_en",
    "dev_0021_en",
    "dev_0079_en",
    "dev_0095_en",
    # Arabic (5)
    "dev_0006_ar",
    "dev_0008_ar",
    "dev_0074_ar",
    "dev_0100_ar",
    "dev_0124_ar",
)

MONEY_FIELDS = {"net", "vat_amount", "total"}
ALNUM_FIELDS = {"supplier_tax_id", "invoice_number", "po_number", "iban"}


def _gpu_vram_used_mib() -> int | None:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        first = out.splitlines()[0].strip()
        return int(first)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def _unload_model(model: str) -> None:
    try:
        with httpx.Client(timeout=30.0) as client:
            client.post(
                f"{OLLAMA_URL}/api/chat",
                json={"model": model, "keep_alive": 0, "messages": []},
            )
    except httpx.HTTPError:
        return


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
    s = normalize_for_agreement(normalize_digits(str(val)))
    return re.sub(r"[^A-Z0-9]", "", s)


def _field_matches_truth(field_name: str, predicted: Any, expected: Any) -> bool:
    if field_name in MONEY_FIELDS:
        p = _norm_money(predicted)
        e = _norm_money(expected)
        return p is not None and e is not None and p == e
    if field_name in ALNUM_FIELDS:
        p = _norm_alnum(predicted)
        e = _norm_alnum(expected)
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


def _lines_match_truth(parsed_lines: list[Any], expected_lines: list[dict[str, Any]]) -> bool:
    if len(parsed_lines) != len(expected_lines):
        return False
    pred_totals = sorted(_norm_money(ln.line_total) or Decimal(-1) for ln in parsed_lines)
    exp_totals = sorted(_norm_money(ln.get("line_total")) or Decimal(-2) for ln in expected_lines)
    return pred_totals == exp_totals


def _load_subset() -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for line in MANIFEST_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        by_id[rec["doc_id"]] = rec
    subset: list[dict[str, Any]] = []
    for doc_id in TARGET_DOC_IDS:
        if doc_id not in by_id:
            raise KeyError(f"Missing target doc_id in manifest: {doc_id}")
        subset.append(by_id[doc_id])
    return subset


def _run_model(
    model: str,
    subset: list[dict[str, Any]],
    reader_b_cache: dict[str, Any],
) -> dict[str, Any]:
    print(f"\n=== Benchmarking {model} ===")
    _unload_model(model)
    idle_vram = _gpu_vram_used_mib()
    peak_vram = idle_vram or 0

    # 1 warmup call (excluded from steady-state latency)
    warm_pdf = (REPO_ROOT / subset[0]["file_path"]).read_bytes()
    warm_res = extract_reader_a_scan(warm_pdf, model_name=model, ollama_base_url=OLLAMA_URL)
    cold_load_sec = round(warm_res.duration_ms / 1000.0, 2)
    vram_now = _gpu_vram_used_mib()
    if vram_now is not None:
        peak_vram = max(peak_vram, vram_now)
    print(
        f"  Warmup ({subset[0]['doc_id']}): {cold_load_sec}s | "
        f"error={warm_res.error} | vram={vram_now} MiB"
    )

    per_doc: list[dict[str, Any]] = []
    field_hits: dict[str, int] = {f: 0 for f in REQUIRED_AGREEMENT_FIELDS}
    latencies: list[float] = []
    schema_valid = 0
    line_exact = 0
    agreed_count = 0
    matched_b_total = 0

    en_hits = 0
    en_total = 0
    ar_hits = 0
    ar_total = 0

    for rec in subset:
        doc_id = rec["doc_id"]
        pdf_bytes = (REPO_ROOT / rec["file_path"]).read_bytes()
        ra = extract_reader_a_scan(pdf_bytes, model_name=model, ollama_base_url=OLLAMA_URL)
        sec = round(ra.duration_ms / 1000.0, 2)
        latencies.append(sec)

        vram_sample = _gpu_vram_used_mib()
        if vram_sample is not None:
            peak_vram = max(peak_vram, vram_sample)

        rb = reader_b_cache[doc_id]
        agr = verify_reader_agreement(ra, rb)
        if agr.agreed:
            agreed_count += 1
        matched_b_total += agr.matched_fields

        valid = ra.parsed is not None and ra.error is None
        if valid:
            schema_valid += 1

        doc_hits = 0
        field_results: dict[str, dict[str, Any]] = {}
        for f in REQUIRED_AGREEMENT_FIELDS:
            pred_val = getattr(ra.parsed, f, None) if ra.parsed else None
            exp_val = rec.get(f)
            ok = valid and _field_matches_truth(f, pred_val, exp_val)
            if ok:
                doc_hits += 1
                field_hits[f] += 1
            field_results[f] = {
                "ok": ok,
                "expected": str(exp_val),
                "predicted": None if pred_val is None else str(pred_val),
            }

        if rec["language"] == "en":
            en_hits += doc_hits
            en_total += len(REQUIRED_AGREEMENT_FIELDS)
        else:
            ar_hits += doc_hits
            ar_total += len(REQUIRED_AGREEMENT_FIELDS)

        lines_ok = bool(valid and ra.parsed and _lines_match_truth(ra.parsed.lines, rec["lines"]))
        if lines_ok:
            line_exact += 1

        per_doc.append(
            {
                "doc_id": doc_id,
                "language": rec["language"],
                "country_code": rec["country_code"],
                "layout": rec["layout"],
                "fault_type": rec["fault_type"],
                "use_arabic_digits": rec["use_arabic_digits"],
                "schema_valid": valid,
                "error": ra.error,
                "latency_sec": sec,
                "vram_mib": vram_sample,
                "field_hits": doc_hits,
                "field_total": len(REQUIRED_AGREEMENT_FIELDS),
                "line_exact": lines_ok,
                "reader_b_agreed": agr.agreed,
                "reader_b_matched_fields": agr.matched_fields,
                "reader_b_disagreed": [d.field_name for d in agr.disagreed_fields],
                "fields": field_results,
            }
        )
        print(
            f"  {doc_id} ({rec['language']}/{rec['fault_type']}): "
            f"{doc_hits}/9 fields | lines={'OK' if lines_ok else 'MISS'} | "
            f"RB={agr.matched_fields}/9 {'AGREE' if agr.agreed else 'DIFF'} | "
            f"{sec}s | err={ra.error}"
        )

    _unload_model(model)

    total_fields = len(subset) * len(REQUIRED_AGREEMENT_FIELDS)
    total_hits = sum(field_hits.values())

    return {
        "model": model,
        "idle_vram_mib": idle_vram,
        "peak_vram_mib": peak_vram,
        "vram_delta_mib": (peak_vram - idle_vram) if idle_vram is not None else None,
        "cold_load_sec": cold_load_sec,
        "avg_latency_sec": round(statistics.mean(latencies), 2),
        "median_latency_sec": round(statistics.median(latencies), 2),
        "max_latency_sec": round(max(latencies), 2),
        "schema_valid_count": schema_valid,
        "doc_count": len(subset),
        "field_hits": total_hits,
        "field_total": total_fields,
        "field_accuracy_pct": round(100.0 * total_hits / total_fields, 1),
        "en_field_hits": en_hits,
        "en_field_total": en_total,
        "en_accuracy_pct": round(100.0 * en_hits / en_total, 1),
        "ar_field_hits": ar_hits,
        "ar_field_total": ar_total,
        "ar_accuracy_pct": round(100.0 * ar_hits / ar_total, 1),
        "line_exact_count": line_exact,
        "reader_b_agreed_count": agreed_count,
        "reader_b_avg_matched": round(matched_b_total / len(subset), 2),
        "per_field_hits": field_hits,
        "docs": per_doc,
    }


def _pick_winner(results: list[dict[str, Any]]) -> dict[str, Any]:
    return max(
        results,
        key=lambda r: (
            r["field_accuracy_pct"],
            r["ar_accuracy_pct"],
            r["reader_b_agreed_count"],
            r["schema_valid_count"],
            r["line_exact_count"],
            -r["avg_latency_sec"],
        ),
    )


def _render_markdown(results: list[dict[str, Any]], winner: dict[str, Any]) -> str:
    lines = [
        "# Phase 3 — Task 3.4: Reader A 4B Vision Model Shootout",
        "",
        "Controlled head-to-head benchmark comparing **`qwen3.5:4b`** and **`qwen3-vl:4b`** ",
        "on the same 10 scanned invoices from `data/dev/` (5 Arabic + 5 English) against the same ",
        "CPU-only Reader B (**Tesseract `ara+eng+eng` at 300 DPI**) verifier.",
        "",
        f"**Selected Winner:** **`{winner['model']}`**",
        "",
        "## Summary Comparison",
        "",
        "| Metric | " + " | ".join(f"`{r['model']}`" for r in results) + " |",
        "|---|" + "|".join("---:" for _ in results) + "|",
    ]

    rows = [
        ("Schema Valid (/10)", lambda r: f"{r['schema_valid_count']}/10"),
        ("9-Field Exact Accuracy (All)", lambda r: f"{r['field_accuracy_pct']}% ({r['field_hits']}/{r['field_total']})"),
        ("9-Field Accuracy (English)", lambda r: f"{r['en_accuracy_pct']}% ({r['en_field_hits']}/{r['en_field_total']})"),
        ("9-Field Accuracy (Arabic)", lambda r: f"{r['ar_accuracy_pct']}% ({r['ar_field_hits']}/{r['ar_field_total']})"),
        ("Line-Item Exact (/10)", lambda r: f"{r['line_exact_count']}/10"),
        ("Reader B Full Agreement (/10)", lambda r: f"{r['reader_b_agreed_count']}/10"),
        ("Reader B Avg Matched Fields", lambda r: f"{r['reader_b_avg_matched']}/9"),
        ("Avg Latency (steady-state)", lambda r: f"{r['avg_latency_sec']} s"),
        ("Median Latency", lambda r: f"{r['median_latency_sec']} s"),
        ("Max Latency", lambda r: f"{r['max_latency_sec']} s"),
        ("Cold Load Time (warmup)", lambda r: f"{r['cold_load_sec']} s"),
        ("Peak VRAM (MiB)", lambda r: f"{r['peak_vram_mib']}"),
        ("VRAM Delta vs Idle (MiB)", lambda r: f"+{r['vram_delta_mib']}" if r["vram_delta_mib"] is not None else "N/A"),
    ]
    for label, fn in rows:
        lines.append(f"| {label} | " + " | ".join(fn(r) for r in results) + " |")

    lines.extend(["", "## Per-Field Exact Accuracy (/10)", ""])
    lines.append("| Field | " + " | ".join(f"`{r['model']}`" for r in results) + " |")
    lines.append("|---|" + "|".join("---:" for _ in results) + "|")
    for f in REQUIRED_AGREEMENT_FIELDS:
        lines.append(
            f"| `{f}` | " + " | ".join(f"{r['per_field_hits'][f]}/10" for r in results) + " |"
        )

    lines.extend(["", "## Per-Invoice Breakdown", ""])
    for r in results:
        lines.extend([
            f"### `{r['model']}`",
            "",
            "| Doc ID | Lang | Fault | Schema | Fields | Lines | Reader B | Latency | Missed Fields |",
            "|---|---|---|---|---:|---|---|---|---|",
        ])
        for d in r["docs"]:
            missed = [k for k, v in d["fields"].items() if not v["ok"]]
            missed_str = ", ".join(missed) if missed else ("ERROR" if d["error"] else "—")
            lines.append(
                f"| `{d['doc_id']}` | {d['language'].upper()} | `{d['fault_type']}` | "
                f"{'OK' if d['schema_valid'] else 'FAIL'} | {d['field_hits']}/9 | "
                f"{'OK' if d['line_exact'] else 'MISS'} | "
                f"{d['reader_b_matched_fields']}/9 {'✅' if d['reader_b_agreed'] else '⚠️'} | "
                f"{d['latency_sec']}s | {missed_str} |"
            )
        lines.append("")

    lines.extend([
        "## Selection Rationale",
        "",
        (
            f"`{winner['model']}` is locked as VeriLedger's default `READER_A_MODEL` for Phase 3 "
            "evaluation (Setups A, B, and C) based on the priority hierarchy: "
            "(1) 9-field exact accuracy (with Arabic tie-break), "
            "(2) dual-reader agreement with Tesseract, "
            "(3) strict JSON schema reliability, "
            "(4) line-item accuracy, and "
            "(5) steady-state latency and RTX 5070 8 GB VRAM headroom."
        ),
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    subset = _load_subset()
    print(f"Pre-computing Reader B (Tesseract ara+eng+eng) on {len(subset)} scanned dev PDFs...")
    reader_b_cache = {}
    for rec in subset:
        pdf_bytes = (REPO_ROOT / rec["file_path"]).read_bytes()
        rb = extract_reader_b_ocr(pdf_bytes)
        reader_b_cache[rec["doc_id"]] = rb
        print(f"  Reader B {rec['doc_id']}: {rb.duration_ms}ms | chars={len(rb.raw_text)} | err={rb.error}")

    results = [_run_model(m, subset, reader_b_cache) for m in MODELS]
    winner = _pick_winner(results)

    payload = {
        "benchmark": "phase3_task3_4_reader_a_shootout",
        "ollama_url": OLLAMA_URL,
        "target_doc_ids": list(TARGET_DOC_IDS),
        "winner": winner["model"],
        "models": results,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    OUT_MD.write_text(_render_markdown(results, winner), encoding="utf-8")
    print(f"\n[DONE] Winner: {winner['model']}")
    print(f"Saved: {OUT_JSON.relative_to(REPO_ROOT)} and {OUT_MD.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
