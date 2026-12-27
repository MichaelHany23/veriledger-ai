# VeriLedger (قَيد)

**AI reads the invoice, deterministic code decides whether it may be paid, and the false-approval rate is measured on hostile inputs.**

## Results (Hostile Test Set — 300 Invoices: 100 Clean, 200 Faulty)

| Setup | Reads | Decides | False Approvals (/200) | 95% CI | Clean Auto-Approved (/100) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|
| A | Model | Model | _pending_ | _pending_ | _pending_ | _pending_ |
| B | Model | Code | _pending_ | _pending_ | _pending_ | _pending_ |
| C | Two readers | Code | _pending_ | _pending_ | _pending_ | _pending_ |
| D | Two readers (fine-tuned Arabic Reader A) | Code | _pending_ | _pending_ | _pending_ | _pending_ |

## Demo Video

_2-minute demo video link will be added once the end-to-end build is complete._

## Architecture

- **PostgreSQL 16**: Source of truth for vendors, POs, GRNs, documents, extractions, discrepancies, decisions, balanced double-entry journal postings, and append-only audit log.
- **FastAPI (Python 3.12)**: Dual-reader extraction, deterministic `Decimal` validation & 3-way matching, fail-closed verdicts, double-entry posting, and role-based auth (`reviewer`, `admin`).
- **React + TypeScript + Vite + Tailwind**: Bilingual (English / Arabic RTL) operator console for upload, side-by-side PDF review, ledger inspection, and audit history.
- **n8n (pinned `1.88.0`)**: Intake, human-in-the-loop review waits, error handling, and channel integrations (Gmail, Drive, Slack, WhatsApp).
- **Ollama (host)**: Fully local vision/OCR inference (`qwen3-vl:4b`, loaded one model at a time within 8 GB VRAM).

## Quickstart

```bash
cp .env.example .env
docker compose up --build
```

- Console: `http://localhost:5173`
- API docs: `http://localhost:8000/docs`
- n8n: `http://localhost:5678`

## Known Limitations

- Synthetic data is cleaner and less varied than real invoices.
- Two readers can make the same mistake.
- A forged invoice that matches a real PO and receipt in every detail can still pass.
- This is a mock ERP, not a certified accounting system.
