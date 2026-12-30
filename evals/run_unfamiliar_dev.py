"""Evaluate full dual-reader VeriLedger on the unfamiliar-layouts dev set.

Reports false approvals, clean auto-approval rate (by layout and language),
and Reader A engine usage (fast-path regex vs LLM text fallback).

Usage:
    .venv\\Scripts\\python.exe evals\\run_unfamiliar_dev.py --out-json data/dev_unfamiliar/before.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

REPO_ROOT = Path(__file__).resolve().parent.parent
for p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if p not in sys.path:
        sys.path.insert(0, p)

from app.core.config import get_settings
from app.services.readers import (
    extract_reader_a_digital,
    extract_reader_b_ocr,
    verify_reader_agreement,
)
from app.services.rules_engine import evaluate_invoice

from evals.run_eval import _build_seed_template, _seed_parent_duplicate_doc


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--manifest",
        type=Path,
        default=REPO_ROOT / "evals" / "dev_unfamiliar_manifest.jsonl",
    )
    parser.add_argument("--out-json", type=Path, required=True)
    parser.add_argument("--ollama-url", type=str, default="http://127.0.0.1:11434")
    args = parser.parse_args()

    manifest_path = args.manifest if args.manifest.is_absolute() else REPO_ROOT / args.manifest
    out_json = args.out_json if args.out_json.is_absolute() else REPO_ROOT / args.out_json
    out_json.parent.mkdir(parents=True, exist_ok=True)

    records = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    by_id = {r["doc_id"]: r for r in records}
    settings = get_settings()

    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vl_unfam_") as tmp:
        tmp_dir = Path(tmp)
        tpl = tmp_dir / "seed.db"
        _build_seed_template(tpl)

        for idx, rec in enumerate(records, start=1):
            pdf_bytes = (REPO_ROOT / rec["file_path"]).read_bytes()
            ra = extract_reader_a_digital(pdf_bytes, ollama_base_url=args.ollama_url)
            rb = extract_reader_b_ocr(pdf_bytes)
            ag = verify_reader_agreement(ra, rb)

            iso = tmp_dir / f"{rec['doc_id']}.db"
            shutil.copy2(tpl, iso)
            eng = create_engine(f"sqlite:///{iso.as_posix()}", future=True)
            sf = sessionmaker(bind=eng, autoflush=False, autocommit=False)
            with sf() as db:
                _seed_parent_duplicate_doc(db, rec, by_id)
                db.commit()
                res = evaluate_invoice(
                    db,
                    sha256=rec["sha256"],
                    extracted=ra.parsed,
                    agreement=ag,
                    settings=settings,
                )
            eng.dispose()
            iso.unlink(missing_ok=True)

            rows.append(
                {
                    "doc_id": rec["doc_id"],
                    "layout": rec["layout"],
                    "language": rec["language"],
                    "fault_type": rec["fault_type"],
                    "expected_verdict": rec["expected_verdict"],
                    "verdict": res.verdict,
                    "codes": [d.code for d in res.discrepancies],
                    "agreed": ag.agreed,
                    "disagreed": [d.field_name for d in ag.disagreed_fields],
                    "missing": ag.missing_fields,
                    "reader_a_engine": ra.engine_name,
                    "reader_a_error": ra.error,
                }
            )
            if idx % 10 == 0 or idx == len(records):
                print(
                    f"[{idx}/{len(records)}] {rec['doc_id']} ({rec['layout']}/{rec['fault_type']}) "
                    f"engine={ra.engine_name} -> {res.verdict}",
                    flush=True,
                )

    clean = [r for r in rows if r["fault_type"] == "CLEAN"]
    faulty = [r for r in rows if r["fault_type"] != "CLEAN"]
    fa = [r for r in faulty if r["verdict"] == "AUTO_APPROVED"]
    ca = [r for r in clean if r["verdict"] == "AUTO_APPROVED"]

    by_layout = {}
    for lay in sorted({r["layout"] for r in rows}):
        lc = [r for r in clean if r["layout"] == lay]
        lf = [r for r in faulty if r["layout"] == lay]
        by_layout[lay] = {
            "clean_auto": sum(1 for r in lc if r["verdict"] == "AUTO_APPROVED"),
            "clean_total": len(lc),
            "false_approvals": sum(1 for r in lf if r["verdict"] == "AUTO_APPROVED"),
            "faulty_total": len(lf),
            "engines": dict(Counter(r["reader_a_engine"] for r in rows if r["layout"] == lay)),
        }

    by_lang = {}
    for lg in ("en", "ar"):
        lc = [r for r in clean if r["language"] == lg]
        lf = [r for r in faulty if r["language"] == lg]
        by_lang[lg] = {
            "clean_auto": sum(1 for r in lc if r["verdict"] == "AUTO_APPROVED"),
            "clean_total": len(lc),
            "false_approvals": sum(1 for r in lf if r["verdict"] == "AUTO_APPROVED"),
            "faulty_total": len(lf),
        }

    summary = {
        "total": len(rows),
        "clean_auto": len(ca),
        "clean_total": len(clean),
        "clean_auto_pct": round(100.0 * len(ca) / len(clean), 1) if clean else 0.0,
        "false_approvals": len(fa),
        "faulty_total": len(faulty),
        "false_approval_faults": [
            {"doc_id": r["doc_id"], "fault_type": r["fault_type"], "layout": r["layout"]}
            for r in fa
        ],
        "engines": dict(Counter(r["reader_a_engine"] for r in rows)),
        "by_layout": by_layout,
        "by_lang": by_lang,
        "rows": rows,
    }
    out_json.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
