"""Pre-render the 53 frozen Arabic scanned test PDFs to 896x896 PNGs for WSL2 2B eval.

Usage:
    .venv\\Scripts\\python.exe finetune\\prepare_ar_scan_images.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.pdf_intake import render_pdf_pages_to_images

DEFAULT_MANIFEST = REPO_ROOT / "evals" / "test_manifest.jsonl"
DEFAULT_CACHE_DIR = REPO_ROOT / "data" / "test" / ".eval_cache"


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-render Arabic scanned PDFs to PNGs.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    args = parser.parse_args()

    manifest_path = args.manifest if args.manifest.is_absolute() else REPO_ROOT / args.manifest
    cache_dir = args.cache_dir if args.cache_dir.is_absolute() else REPO_ROOT / args.cache_dir
    out_dir = cache_dir / "ar_scan_pngs"
    out_manifest = cache_dir / "ar_scan_manifest.jsonl"

    out_dir.mkdir(parents=True, exist_ok=True)
    records = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ar_scans = [
        r for r in records if r["language"].lower() == "ar" and r["input_type"] == "SCANNED_PDF"
    ]
    rows: list[dict[str, object]] = []
    for rec in ar_scans:
        pdf_path = REPO_ROOT / rec["file_path"]
        images = render_pdf_pages_to_images(pdf_path.read_bytes(), dpi=180)
        img = images[0].convert("RGB")
        img.thumbnail((896, 896))
        doc_id = rec["doc_id"]
        out_png = out_dir / f"{doc_id}.png"
        img.save(out_png, format="PNG", optimize=True)
        rows.append(
            {
                "id": doc_id,
                "file_path": rec["file_path"],
                "image_path": out_png.relative_to(REPO_ROOT).as_posix(),
                "fault_type": rec["fault_type"],
                "expected_verdict": rec["expected_verdict"],
                "country_code": rec["country_code"],
                "use_arabic_digits": rec.get("use_arabic_digits", False),
            }
        )

    with out_manifest.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(
        json.dumps(
            {
                "ar_scan_count": len(rows),
                "out_dir": out_dir.relative_to(REPO_ROOT).as_posix(),
                "manifest": out_manifest.relative_to(REPO_ROOT).as_posix(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
