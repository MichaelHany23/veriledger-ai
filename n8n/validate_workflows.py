"""Validate exported n8n workflow JSON files for syntax and leaked secrets."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
    re.compile(r"-----BEGIN (?:RSA |EC )?PRIVATE KEY-----"),
]


def validate_directory(workflows_dir: Path) -> int:
    if not workflows_dir.exists():
        print(f"No workflows directory at {workflows_dir}; skipping.")
        return 0

    files = sorted(workflows_dir.glob("*.json"))
    errors = 0
    for path in files:
        raw = path.read_text(encoding="utf-8")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            print(f"[FAIL] {path.name}: invalid JSON ({exc})")
            errors += 1
            continue

        if not isinstance(data, dict) or "nodes" not in data:
            print(f"[FAIL] {path.name}: missing top-level 'nodes' key")
            errors += 1

        for pattern in SECRET_PATTERNS:
            if pattern.search(raw):
                print(f"[FAIL] {path.name}: potential secret matched {pattern.pattern}")
                errors += 1

    if errors == 0:
        print(f"[OK] Validated {len(files)} n8n workflow file(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    target = Path(__file__).parent / "workflows"
    sys.exit(validate_directory(target))
