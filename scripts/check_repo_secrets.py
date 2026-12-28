"""CI security guardrail: scan tracked files for leaked secrets or forbidden artifacts."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS = [
    ("OpenAI / API key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("Slack token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("GitHub PAT", re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}")),
    ("Google API key", re.compile(r"AIza[0-9A-Za-z_-]{30,}")),
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    (
        "Private key block",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ),
]

FORBIDDEN_PATHS = (
    re.compile(r"(^|/)\.env$"),
    re.compile(r"\.pem$"),
    re.compile(r"\.key$"),
    re.compile(r"\.traineddata$"),
    re.compile(r"\.safetensors$"),
)

# Skip scanning the scanner itself and n8n validator where regexes live
SKIP_CONTENT_FILES = {
    "scripts/check_repo_secrets.py",
    "n8n/validate_workflows.py",
}


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    tracked = subprocess.check_output(
        ["git", "ls-files"], cwd=repo_root, text=True
    ).splitlines()

    errors: list[str] = []
    for rel in tracked:
        norm = rel.replace("\\", "/")
        for pat in FORBIDDEN_PATHS:
            if pat.search(norm):
                errors.append(f"Forbidden file tracked in git: {norm}")

        if norm in SKIP_CONTENT_FILES:
            continue

        path = repo_root / rel
        if not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue

        for label, pat in SECRET_PATTERNS:
            if pat.search(content):
                errors.append(f"Potential {label} found in {norm}")

    if errors:
        for err in errors:
            print(f"[FAIL] {err}")
        return 1

    print(
        f"[OK] Scanned {len(tracked)} tracked file(s): no leaked secrets or forbidden artifacts."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
