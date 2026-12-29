# VeriLedger (قَيد)

[![CI](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)

**AI reads the invoice, deterministic code decides whether it may be paid, and the false-approval rate is measured on hostile inputs.**

VeriLedger (قَيد) is a local-first, bilingual (**English / Arabic RTL**) Accounts Payable automation and fraud-prevention system engineered for **Egypt (14% VAT + exempt medical lines), Saudi Arabia (15% VAT), and UAE (5% VAT)** finance teams. It runs **100% on-premise on a single 8 GB consumer GPU** with zero cloud API leakage, separating AI extraction from deterministic accounting authority.

> **Recruiters & Engineering Managers:** Read the full [**Forward Deployed Engineer Case Study (`docs/FDE_CASE_STUDY.md`)**](docs/FDE_CASE_STUDY.md) for the business problem framing, system architecture diagram, threat model, FDE competency matrix, hardware/OCR trade-offs, and a 3-minute live evaluation playbook.

---

## Live UI Showcase (Accounting Desk — Bilingual EN / AR RTL)

### 1. Sign-In & Role-Based Accounting Desk
![VeriLedger Accounting Desk Login](docs/screenshots/01_login_3d.png)

### 2. Upload Tray & Recent Invoices
![VeriLedger Paper-Tray Upload](docs/screenshots/00_upload_desk.png)

### 3. To Review (English) — Side-by-Side PDF, Plain-Language Checks & Extracted Fields
![VeriLedger To Review EN](docs/screenshots/02_review_queue_en.png)

### 4. Full Native Arabic RTL Mode — Mirrored Sidebar & Natural Arabic Copy
![VeriLedger To Review Arabic RTL](docs/screenshots/03_review_queue_ar_rtl.png)

### 5. Balanced Double-Entry Ledger (`GR/IR`, `PPV`, `Input VAT`, `AP` — Books Balance)
![VeriLedger Double-Entry Ledger](docs/screenshots/04_ledger.png)

### 6. Immutable Audit History (Protected by PostgreSQL Triggers)
![VeriLedger Audit History](docs/screenshots/05_audit.png)

---

## Evaluation Results (Frozen 300-Invoice Hostile Test Set)

Evaluated on the strictly held-out, SHA-256 frozen test set ([`evals/test_set_freeze.sha256`](evals/test_set_freeze.sha256): **100 clean, 200 hostile faulty** across 15 attack/error classes, **150 Arabic / 150 English**, **53 Arabic scans**, strictly unseen `TEST_EXECUTIVE_SPLIT` & `TEST_MINIMAL_STRIPE` layouts).

- Full Setups A–D & 3-way Arabic Scan QLoRA ablation: [`evals/results_abcd.md`](evals/results_abcd.md)
- Per-fault 15-class breakdown (Setups A–C): [`evals/results_abc.md`](evals/results_abc.md)

| Setup | Reads | Decides | False Approvals (/200) | 95% CI (Clopper-Pearson) | Clean Auto-Approved (/100) | Field Accuracy (All / AR Scan) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | **65/200** (32.5%) | [26.06%, 39.47%] | 84/100 (84.0%) | N/A | 4.94 s |
| B | `qwen3.5:4b` (single reader) | Code | **10/200** (5.0%) | [2.42%, 9.0%] | 53/100 (53.0%) | 89.3% / 84.7% | 7.62 s |
| **C (Default)** | **Two readers (`qwen3.5:4b` + Tesseract B)** | **Code** | **0/200 (0.0%)** ✅ | **[0.0%, 1.83%]** | **70/100 (70.0%)** ✅ | **96.8%** / 84.7% | **4.55 s** |
| D (QLoRA 2B) | Two readers (FT `Qwen3-VL-2B` on AR scans + Tesseract B) | Code | **3/200** (1.5%) | [0.31%, 4.32%] | **71/100** (71.0%) | **97.5% / 88.7%** | 5.55 s |

### Three-Way Arabic Scan Ablation (53 Frozen Arabic Scans, Unseen `TEST_*` Layouts)

| Reader A Model | Valid JSON | 9-Field Acc (53 AR Scans) | Arabic-Indic Digits (16) | Peak VRAM |
|---|---:|---:|---:|---:|
| Un-tuned `Qwen3-VL-2B` (4-bit) | 52/53 | 70.4% | 53.5% | 1,744 MiB |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | **53/53** | **88.7% (+18.3 pts)** | **77.1% (+23.6 pts)** | **1,742 MiB** |
| `Qwen3.5-4B` (Setup C Default) | 53/53 | 84.7% | 68.8% | 6,718 MiB |

> **Honest Safety Stop Rule (`KEEP_4B_DEFAULT_REPORT_HONESTLY`):**
> - **Dual-reader proof (A → B → C):** Deterministic code cut false approvals from `65/200` → `10/200`, and Reader B's rendered-page verification + hidden white-text check eliminated the remaining `5/13 HIDDEN_TEXT` and `5/13 DEGRADED_SCAN` leaks to reach **`0/200` (`0.0%`)** false approvals with **`70%`** zero-touch automation.
> - **Local QLoRA proof (Setup D):** A 22.1-minute 4-bit NF4 QLoRA run on an 8 GB RTX 5070 Laptop (`5,540 MiB` peak VRAM, `1,900` leak-free `DEV_*` Arabic scans, `val_loss: 0.5547 → 0.0135`) made a **2B model beat a 4B model** by `+4.0 pts` on unseen Arabic scans (`88.7%` vs `84.7%`) at 4× lower inference VRAM.
> - **Why Setup C stays default:** Despite winning on extraction accuracy, Setup D introduced **`3/200` (`1.5%`)** false approvals (`2/14 QTY_OVER`, `1/13 DEGRADED_SCAN`). Per our pre-committed safety rule, **`Qwen3.5-4B` (Setup C, `0/200` false approvals)** remains the production default and this trade-off is published honestly.

---

## Complete Engineering Scope Built

### 1. Feasibility Spikes & Hardware Benchmarks (Local RTX 5070 8 GB)
- **Arabic PDF Visual-to-Logical Repair:** Solved reversed RTL extraction, Lam-Alef ligature inversion (`get_display` before `NFKC`), and Arabic-Indic numeral normalization (`٠١٢٣٤٥٦٧٨٩` → `0-9`).
- **Reader B OCR Benchmark ([`evals/spike2_ocr_results.md`](evals/spike2_ocr_results.md)):** Selected CPU-only dual-pass Tesseract (`ara+eng` + `eng` at 300 DPI) — **88.9%** overall recall (**97.8%** EN, **91.7%** scans), **1.12s/page**, **0 MiB VRAM delta** vs local 4B vision (**76.7%** recall, **9.70s/page**, **+4.1 GB VRAM**).
- **Reader A 4B Vision Shootout ([`evals/phase3_reader_a_shootout.md`](evals/phase3_reader_a_shootout.md)):** Benchmarked `qwen3.5:4b` vs `qwen3-vl:4b` on 10 balanced dev scans; locked `qwen3.5:4b` (`93.3%` 9-field, `10/10` line items, `9/10` IBAN).
- **On-Device QLoRA Pipeline ([`finetune/`](finetune/)):** End-to-end leak-free synthetic Arabic scan generator, prompt-masked 4-bit NF4 QLoRA trainer (`PagedAdamW8bit`, `r=8`, `0.15%` trainable params), and resumable frozen-test evaluator.

### 2. Accounting & PostgreSQL 16 Integrity Core ([`backend/`](backend/))
- **13-Table Normalized Schema + Alembic Migrations:** `users`, `vendors`, `purchase_orders`, `po_lines`, `goods_receipts`, `grn_lines`, `documents`, `extractions`, `discrepancies`, `decisions`, `journal_entries`, `journal_lines`, `audit_events`.
- **Database-Level Guardrails:** `SELECT ... FOR UPDATE` row locks on `po_lines` preventing concurrent split-invoice races, partial unique indexes (`uq_documents_active_vendor_inv_num`), and PostgreSQL `BEFORE UPDATE OR DELETE` triggers enforcing append-only `journal_entries`, `journal_lines`, and `audit_events`.
- **Dual-Reader Pipeline + 14 Deterministic `Decimal` Rules:** PDF security gate (`%PDF-`, `<=10 MB`, `<=10 pages`, SHA-256), hidden white-text inspection, 9-field Reader A/B agreement gate, country-specific VAT & approval caps (`EG/SA/AE`), vendor/IBAN hijacking detection (`BANK_CHANGED`), exact/near duplicate detection, and full 3-way PO/GRN matching.
- **Balanced Double-Entry AP Posting:** Posts balanced `GR/IR Clearing`, `Purchase Price Variance (PPV)`, `Input VAT`, and `Accounts Payable` entries (`DR = CR`) with admin-only reversal entries.
- **Security & RBAC:** JWT authentication (`admin` vs `reviewer`), service-key isolation (`X-Service-Key` blocked from `/decide`), and SSRF-allow-listed n8n callback registration/resume.

### 3. Bilingual Operator Console ([`frontend/`](frontend/))
- **React 19 + TypeScript + Vite + Tailwind CSS + Framer Motion + Phosphor Icons** designed as a bright, trustworthy **Accounting Desk** (`Readex Pro` + `IBM Plex Sans Arabic`, tabular numerals, WCAG AA contrast, `prefers-reduced-motion` support).
- Full live **English (LTR) ↔ Arabic (RTL)** toggle with mirrored sidebar and responsive mobile bottom bar across **Upload** (paper-tray drop zone, real-stage processing sheet, rubber-stamp outcomes), **To review** (side-by-side PDF, plain-language checks with guidance, pinned Approve/Reject bar), **Ledger** (ruled sticky-header tables with search/filters across Ledger, Orders & receipts, and Suppliers), **History**, and **Login**.

### 4. Production n8n Workflow Orchestration ([`n8n/workflows/`](n8n/workflows/))
6 validated, exportable n8n workflows (`n8n/validate_workflows.py`):
- **`01_intake.json`:** Webhook PDF intake → FastAPI `/api/v1/ingest` → automatic branching (`POSTED`, `REJECTED_DUPLICATE`, or `EXCEPTION_REVIEW` → Review Loop).
- **`02_review_loop.json`:** Human-in-the-loop review with **Gmail** + **Slack `#ap-reviews`** alert, `Wait` node with SSRF-guarded FastAPI auto-resume URL, 24-hour non-approving reminder, and final decision notification.
- **`03_error_handler.json`:** Shared error workflow alerting on failed executions.
- **`04_gmail_intake_trigger.json`:** Automated Gmail PDF attachment ingestion into `01_intake`.
- **`05_drive_intake_trigger.json`:** Automated Google Drive folder ingestion into `01_intake`.
- **`06_slack_review_alert.json`:** Formatted Slack `#ap-reviews` alert with direct console deep-link (`/?doc=<id>`).

### 5. Automated CI/CD & Production Guardrails ([`.github/workflows/ci.yml`](.github/workflows/ci.yml))
4 GitHub Actions jobs running on every push and pull request:
- `backend-unit-and-e2e`: **47** unit/E2E FastAPI & OCR tests + `ruff` lint.
- `backend-postgres-integration`: **3** live PostgreSQL 16 tests (append-only triggers + concurrent upload & PO-line lock race tests).
- `frontend`: TypeScript strict typecheck + Vite production build.
- `security-and-n8n`: Automated n8n JSON schema/secret validation (`n8n/validate_workflows.py`) + repository-wide secret & forbidden-artifact scanner (`scripts/check_repo_secrets.py`).

---

## Quickstart

```bash
git clone https://github.com/MichaelHany23/veriledger-ai.git
cd veriledger-ai
cp .env.example .env
docker compose up -d --build
```

- **Operator Console:** `http://localhost:5173`
- **API Docs (Swagger):** `http://localhost:8000/docs`
- **n8n Orchestrator:** `http://localhost:5678`
- **Seeded Demo Accounts:**
  - Admin: `admin@veriledger.local` / `Admin123!`
  - Reviewer: `reviewer@veriledger.local` / `Reviewer123!`

---

## Known Limitations

- Synthetic training and test invoices are cleaner and less varied than real-world multi-page vendor scans.
- Two independent readers can still make the same mistake on an edge-case character.
- A forged invoice that matches a real PO, Goods Receipt, vendor tax ID, and IBAN in every detail can still pass automated controls.
- VeriLedger is a mock ERP and reference architecture, not a certified accounting system.
