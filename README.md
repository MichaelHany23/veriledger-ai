# VeriLedger (قَيد)

[![CI](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)

**AI reads the invoice, deterministic code decides whether it may be paid, and the false-approval rate is measured on hostile inputs.**

> **Recruiters & Engineering Managers:** Read the full [**Forward Deployed Engineer Case Study (`docs/FDE_CASE_STUDY.md`)**](docs/FDE_CASE_STUDY.md) for the business problem framing, system architecture diagram, threat model, FDE competency matrix, measured hardware/OCR trade-offs, and a 3-minute live evaluation playbook.

## Results (Hostile Test Set — 300 Invoices: 100 Clean, 200 Faulty)

Evaluated on the strictly held-out, SHA-256 frozen test set ([`evals/test_set_freeze.sha256`](evals/test_set_freeze.sha256), layouts `TEST_EXECUTIVE_SPLIT` & `TEST_MINIMAL_STRIPE`, 150 Arabic / 150 English). Full breakdown & per-fault matrix: [`evals/results_abc.md`](evals/results_abc.md).

| Setup | Reads | Decides | False Approvals (/200) | 95% CI (Clopper-Pearson) | Clean Auto-Approved (/100) | Field Accuracy (All) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | **65/200** (32.5%) | [26.06%, 39.47%] | 84/100 (84.0%) | N/A | 4.94 s |
| B | `qwen3.5:4b` (single reader) | Code | **10/200** (5.0%) | [2.42%, 9.0%] | 53/100 (53.0%) | 89.3% | 7.62 s |
| **C** | **Two readers (A + Tesseract B)** | **Code** | **0/200 (0.0%)** ✅ | **[0.0%, 1.83%]** | **70/100 (70.0%)** ✅ | **96.8%** | **4.55 s** |
| D | Two readers (fine-tuned Arabic Reader A) | Code | _Phase 5 eval_ | _Phase 5 eval_ | _Phase 5 eval_ | _Phase 5 eval_ | _Phase 5 eval_ |

> **Why Setup B failed where Setup C succeeded:** Deterministic code eliminated all 13/14 rule violations (`BANK_CHANGED`, `MATH`, `CAP`, `QTY_OVER`, `PRICE_OVER`, `DUP_*`, `PROMPT_INJECTION`), dropping false approvals from 65 → 10. Without Reader B's rendered-page verification and hidden-text check, Setup B still approved **5/13 `HIDDEN_TEXT`** and **5/13 `DEGRADED_SCAN`** invoices. Setup C caught **all 200/200** hostile inputs while auto-approving **70%** of clean invoices (`100.0%` EN & AR digital field accuracy; `97.2%` EN scan; `84.7%` AR scan — the exact target for Phase 5 Arabic QLoRA fine-tuning).

### Completed Feasibility & Model Benchmarks (Local RTX 5070 Laptop 8 GB)
- **Reader A 4B Vision Shootout ([`evals/phase3_reader_a_shootout.md`](evals/phase3_reader_a_shootout.md)):** **`qwen3.5:4b`** won on 9-field exact accuracy (**93.3%** vs **92.2%**), line items (**10/10** vs **8/10**), and IBAN accuracy (**9/10** vs **6/10**) on 10 balanced dev scans (`qwen3-vl:4b` was 3.4× faster at `7.30s` and `-821 MiB` VRAM).
- **Reader B OCR Selection ([`evals/spike2_ocr_results.md`](evals/spike2_ocr_results.md)):** Tesseract (`ara+eng`) achieved **88.9%** overall recall (**97.8%** English, **91.7%** scans) at **1.12s/page** and **0 MiB GPU VRAM delta**, outperforming local `qwen3.5:4b` vision (**76.7%** overall, **58.3%** scans, **9.70s/page**, **+4.1 GB VRAM**).
- **On-Device QLoRA Proof ([`evals/spike3_4_qlora_results.md`](evals/spike3_4_qlora_results.md)):** `Qwen/Qwen3-VL-2B-Instruct` 4-bit NF4 + LoRA (`r=8`) trained cleanly in **4,100 MiB** peak VRAM (`+3.5 GB` headroom) and reloaded for inference in **1,680 MiB**.
- **Automated Verification (`CI`):** **47** unit/E2E API tests + **3** real PostgreSQL 16 trigger/concurrency race tests + frontend TypeScript/Vite build + automated secret & n8n JSON validation.

## Demo Video

_2-minute demo video link will be added once the end-to-end build is complete._

## Architecture

- **PostgreSQL 16**: Source of truth across 13 tables (`users`, `vendors`, `purchase_orders`, `po_lines`, `goods_receipts`, `grn_lines`, `documents`, `extractions`, `discrepancies`, `decisions`, `journal_entries`, `journal_lines`, `audit_events`) with `FOR UPDATE` PO-line row locks, partial unique duplicate/posting indexes, and `BEFORE UPDATE OR DELETE` immutability triggers.
- **FastAPI (Python 3.12)**: PDF security gate, dual-reader extraction (Arabic visual-to-logical bidi repair + hidden-text inspection + 300 DPI dual-pass Tesseract + local Ollama vision JSON schema), 14 deterministic `Decimal` rules & 3-way matching, balanced double-entry AP posting (`GR/IR`, `PPV`, `Input VAT`, `AP`), JWT/RBAC (`reviewer`, `admin`), and SSRF-guarded n8n callbacks.
- **React + TypeScript + Vite + Tailwind**: Bilingual (English / Arabic RTL) operator console for upload, side-by-side PDF review, ledger inspection, and audit history.
- **n8n (pinned `1.88.0`)**: Intake, human-in-the-loop Wait/Resume review loop with 24h reminders, error handling, and channel integrations (Gmail, Drive, Slack, WhatsApp).
- **Ollama (host)**: Fully local vision inference loaded one model at a time within 8 GB VRAM.

## Quickstart

```bash
cp .env.example .env
docker compose up --build
```

- Console: `http://localhost:5173`
- API docs (Swagger): `http://localhost:8000/docs`
- n8n: `http://localhost:5678`
- Seeded demo accounts: `admin@veriledger.local` (`Admin123!`) and `reviewer@veriledger.local` (`Reviewer123!`)

## Known Limitations

- Synthetic data is cleaner and less varied than real invoices.
- Two readers can make the same mistake.
- A forged invoice that matches a real PO and receipt in every detail can still pass.
- This is a mock ERP, not a certified accounting system.
