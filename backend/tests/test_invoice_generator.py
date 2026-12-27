"""Tests for the synthetic invoice generator (layouts, bilingual, scans, faults)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pdfplumber

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "evals"))

from generate_invoices import DEV_LAYOUTS, TEST_LAYOUTS, generate_dataset  # noqa: E402


def test_dev_and_test_layouts_are_disjoint() -> None:
    assert set(DEV_LAYOUTS).isdisjoint(set(TEST_LAYOUTS))


def test_generate_small_mixed_batch(tmp_path: Path) -> None:
    out_dir = tmp_path / "dev_sample"
    manifest = tmp_path / "manifest.jsonl"
    summary = generate_dataset(
        split="dev",
        count=12,
        seed=7,
        out_dir=out_dir,
        manifest_path=manifest,
    )
    assert summary["total"] == 12
    assert summary["arabic"] == 6
    assert summary["english"] == 6
    assert summary["scanned"] >= 3
    assert set(summary["layouts"]).issubset(set(DEV_LAYOUTS))

    lines = manifest.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 12
    records = [json.loads(line) for line in lines]

    # Verify at least one scanned PDF truly has no embedded text layer
    scanned_recs = [r for r in records if r["input_type"] == "SCANNED_PDF"]
    assert scanned_recs
    fp = Path(scanned_recs[0]["file_path"])
    scan_pdf = fp if fp.is_absolute() else REPO_ROOT / fp
    with pdfplumber.open(scan_pdf) as pdf:
        assert (pdf.pages[0].extract_text() or "").strip() == ""
