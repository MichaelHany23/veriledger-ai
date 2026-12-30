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

## Evaluation Results (Frozen 300-Invoice Hostile Test Set v2 — Fair Ablation)

Evaluated on the newly generated, SHA-256 frozen held-out test set v2 ([`evals/test_v2_freeze.sha256`](evals/test_v2_freeze.sha256), seed `7777`: **100 clean, 200 hostile faulty** across **19** attack/error classes — adding `BLANK_LINE_VALUES`, `REPEATED_PO_LINES`, `TRUNCATED_ID`, and `LEADING_DIGIT_AMOUNT` — **150 Arabic / 150 English**, **53 Arabic scans**, and 3 strictly held-out layouts including new **`TEST_LEDGER_GRID`**). **Setup B and Setup C now use the exact same Reader A on every input type**, isolating Reader B as the sole variable between B and C.

- Full v2 Setups A–D & 3-way Arabic Scan QLoRA ablation: [`evals/results_v2_abcd.md`](evals/results_v2_abcd.md)
- Full v2 19-fault breakdown (Setups A–C): [`evals/results_v2_abc.md`](evals/results_v2_abc.md)

| Setup | Reads | Decides | False Approvals (/200) | 95% CI (Clopper-Pearson) | Clean Auto-Approved (/100) | Field Accuracy (All / AR Scan) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | **65/200** (32.5%) | [26.06%, 39.47%] | 84/100 (84.0%) | N/A | 4.39 s |
| B | Same Reader A (no Reader B verifier) | Code | **18/200** (9.0%) | [5.42%, 13.85%] | 84/100 (84.0%) | 95.4% / 77.6% | 2.34 s |
| **C** | **Two readers (Reader A + strict Tesseract B)** | **Code** | **0/200 (0.0%)** ✅ | **[0.0%, 1.83%]** | **0/100 (0.0%)** ⚠️ | 95.4% / 77.6% | 4.02 s |
| **D (QLoRA 2B)** | **Two readers (FT `Qwen3-VL-2B` on AR scans + strict Tesseract B)** | **Code** | **0/200 (0.0%)** ✅ | **[0.0%, 1.83%]** | **0/100 (0.0%)** ⚠️ | **97.0% / 86.4%** | 5.10 s |

### Three-Way Arabic Scan Ablation on Frozen `test_v2` (53 Arabic Scans, Including Unseen `TEST_LEDGER_GRID`)

| Reader A Model | Valid JSON | 9-Field Acc (53 AR Scans) | Arabic-Indic Digits (22) | Peak VRAM |
|---|---:|---:|---:|---:|
| Un-tuned `Qwen3-VL-2B` (4-bit) | 52/53 | 65.8% | 43.4% | 1,744 MiB |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | **53/53** | **86.4% (+20.6 pts)** | **74.7% (+31.3 pts)** | **1,742 MiB** |
| `Qwen3.5-4B` (Setup C) | 53/53 | 77.6% | 63.6% | 6,718 MiB |

> **Honest Analysis of v2 Numbers (Zero Tuning Against `test_v2`):**
> - **Fair B vs C proof:** Using the exact same Reader A, Setup B caught all 4 new rule-based faults (`0/10` on `BLANK_LINE_VALUES`, `REPEATED_PO_LINES`, `TRUNCATED_ID`, `LEADING_DIGIT_AMOUNT`) while still leaking **`18/200` (`9.0%`)** hostile invoices (`10/10 HIDDEN_TEXT`, `6/10 DEGRADED_SCAN`, `2/10 CAP`). Adding Reader B (Setups C & D) eliminated all 18 leaks to **`0/200` (`0.0%`)**.
> - **Setup D fixed (`3/200` → `0/200`):** Fixing incomplete-line handling and the `qty`/`quantity` mapping in `evals/run_setup_d.py` eliminated all false approvals on Setup D while fine-tuned 2B beat 4B by **`+8.8 pts`** (`86.4%` vs `77.6%`) on the harder 3-layout `test_v2` Arabic scans.
> - **Why Clean Auto-Approved dropped to `0/100` (reported honestly without tuning against `test_v2`):**
>   1. **57/100** clean invoices passed every other header and row-level line check and failed *solely* on `invoice_number`: generating `--split test_v2` produced invoice numbers with an underscore (`EG-TEST_V2-0001`), while the new whole-token identifier regex allowed `[\s\-/]*` internal separators and omitted `_`.
>   2. **17/100** were Arabic-Indic numeral invoices where Tesseract `--psm 3` (`ara+eng`) garbles Arabic-Indic table rows, so strict whole-Decimal + row-level verification fails closed to human review.
>   3. **24/100** were Western-digit scanned invoices where blurred OCR split or misread a line-item table row under the new same-row line verification rule (Gap 5), plus **2/100** Arabic digital OCR mismatches.

### Safety-Gate Audit & Fixes (`fix/safety-gate`)

An adversarial code review found six fail-open holes in the v1 safety gate. All six were reproduced first via failing regression tests ([`backend/tests/test_safety_gate.py`](backend/tests/test_safety_gate.py)) and fixed strictly fail-closed:

1. **Incomplete or non-positive invoice lines (`rules_engine.py`):** Previously skipped `QTY_OVER`, `PRICE_OVER`, `MATH`, and the header `net` check when line values were `null`. Every line now requires `quantity`, `unit_price`, and `line_total` (`FIELD_MISSING` if absent), `quantity > 0` and `unit_price > 0` (`MATH`), and `net` must be verified against a complete line sum.
2. **Repeated PO lines & positional fallback (`rules_engine.py`):** Previously checked each invoice line independently against remaining PO quantity, allowing repeated lines to double-bill. Quantities are now summed per matched `po_line.id`, and `_match_invoice_lines_to_po` resolves all explicit `item_code` matches in Pass 1 before allowing positional fallback on unclaimed slots only.
3. **Substring amount matching (`readers.py`):** Previously accepted `114.00` when the page said `1114.00`. Reader B now parses whole standalone numeric tokens into exact `Decimal` values (preserving Arabic-Indic digits and thousands commas) and requires exact numeric equality.
4. **Truncated identifiers & dates (`readers.py`):** Previously allowed `INV-1` to match `INV-17` or dates to match inside longer digit runs. Identifiers (`invoice_number`, `po_number`, `supplier_tax_id`, `iban`) and dates now require strict whole-token boundaries (allowing internal spaces/hyphens/slashes inside a single identifier, never partial prefixes/suffixes).
5. **Line-item Reader B verification (`readers.py`):** Reader B previously checked only the 9 header fields. It now also verifies every line's `quantity`, `unit_price`, and `line_total` as exact `Decimal` tokens on the same OCR row (with Tesseract switched from `--psm 6` to `--psm 3` so bordered tables are read row-by-row).
6. **Manual-approval posting guard (`posting.py`):** Previously coerced `quantity=None` to `0` when computing GR/IR clearing during manual approval. `post_approved_invoice` now raises `PostingError` on any incomplete or non-positive line.

### Previous Results — v1 (Superseded)

> **Superseded:** Recorded prior to the safety-gate fixes above and prior to making Setup B and Setup C use the same Reader A on digital PDFs (v1 Setup B used Ollama on digital PDFs while Setup C used the digital parser). Frozen v1 files remain untouched in [`evals/test_set_freeze.sha256`](evals/test_set_freeze.sha256), [`evals/results_abc.md`](evals/results_abc.md), and [`evals/results_abcd.md`](evals/results_abcd.md).

| Setup (v1 Superseded) | Reads | Decides | False Approvals (/200) | 95% CI | Clean Auto-Approved (/100) | Field Accuracy (All / AR Scan) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | 65/200 (32.5%) | [26.06%, 39.47%] | 84/100 (84.0%) | N/A | 4.94 s |
| B | `qwen3.5:4b` (LLM on digital) | Code | 10/200 (5.0%) | [2.42%, 9.0%] | 53/100 (53.0%) | 89.3% / 84.7% | 7.62 s |
| C | Two readers (v1 substring/header-only B) | Code | 0/200 (0.0%) | [0.0%, 1.83%] | 70/100 (70.0%) | 96.8% / 84.7% | 4.55 s |
| D | Two readers (QLoRA 2B on AR scans) | Code | 3/200 (1.5%) | [0.31%, 4.32%] | 71/100 (71.0%) | 97.5% / 88.7% | 5.55 s |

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
- `backend-unit-and-e2e`: **65** unit/E2E FastAPI, OCR, and fail-closed safety-gate tests + `ruff` lint.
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

- **Digital parser depends on known field labels:** `extract_reader_a_digital` (`pdfplumber` + regex) matches known English and Arabic field labels (e.g., `Tax ID:`, `رقم الفاتورة:`). Unseen label phrasing from a new supplier template fails closed to `FIELD_MISSING` → human review rather than guessing.
- Synthetic training and test invoices are cleaner and less varied than real-world multi-page vendor scans.
- Two independent readers can still make the same mistake on an edge-case character.
- A forged invoice that matches a real PO, Goods Receipt, vendor tax ID, and IBAN in every detail can still pass automated controls.
- VeriLedger is a mock ERP and reference architecture, not a certified accounting system.
