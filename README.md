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

## Evaluation Results (Frozen 300-Invoice Hostile Test Set v3 — Fair Ablation)

Evaluated **once** (no tuning, no code changes, no re-runs) on the SHA-256 frozen held-out test set v3 ([`evals/test_v3_freeze.sha256`](evals/test_v3_freeze.sha256), seed `202603`: **100 clean, 200 hostile faulty** across **19** attack/error classes, **150 Arabic / 150 English**, **195 digital / 105 scanned** with **54 Arabic scans**, **61 Arabic-Indic digit invoices / 19 clean**, and 4 strictly held-out layouts at 75 each including unseen **`TEST_AUDIT_BORDER`**). **Setup B and Setup C use the exact same Reader A on every input type**, isolating Reader B as the sole variable between B and C.

> **Disclosure:** Reader B OCR settings (`tesseract:dual-psm-yrow:350dpi` — 350 DPI 4-pass dual-PSM with overlap-deduplicated Y-band row merging) were chosen on the **`dev`** set (`0/100` false approvals, `31/50 = 62.0%` clean auto-approved), not on `test_v3`. The digital parser (`extract_reader_a_digital`) depends on **known field labels**. Target criteria require **both** `0/200` false approvals **and** `>= 60%` clean auto-approved; **no green tick is shown unless both targets pass**.

- Full v3 Setups A–D & 3-way Arabic Scan QLoRA ablation: [`evals/results_v3_abcd.md`](evals/results_v3_abcd.md)
- Full v3 19-fault breakdown (Setups A–C): [`evals/results_v3_abc.md`](evals/results_v3_abc.md)

| Setup | Reads | Decides | False Approvals (/200, 95% CI) | Clean Auto-Approved (/100) | Both Targets? | Field Accuracy (All / AR Scan) | Sec / Invoice |
|---|---|---|---:|---:|---|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | **71/200** (35.5%, [28.88%, 42.56%]) | **82/100** (82.0%) | MISS (false approvals) | N/A | 4.81 s |
| B | Same Reader A (no Reader B verifier) | Code | **16/200** (8.0%, [4.64%, 12.67%]) | **83/100** (83.0%) | MISS (false approvals) | 95.8% / 81.1% | 2.60 s |
| **C** | **Two readers (Reader A + strict Tesseract B)** | **Code** | **0/200** (0.0%, [0.0%, 1.83%]) — PASS | **50/100** (50.0%) — **MISS** (<60%) | **MISS (clean <60%)** | 95.8% / 81.1% | 6.79 s |
| **D (QLoRA 2B)** | **Two readers (FT `Qwen3-VL-2B` on AR scans + strict Tesseract B)** | **Code** | **0/200** (0.0%, [0.0%, 1.83%]) — PASS | **53/100** (53.0%) — **MISS** (<60%) | **MISS (clean <60%)** | **97.0% / 87.7%** | 7.96 s |

### Slice Breakdown on Frozen `test_v3` (Digital vs Scan × Western vs Arabic-Indic Digits)

Both **false approvals (FA)** and **clean auto-approved (Clean)** are shown together for every slice:

| Slice (Faulty / Clean) | Setup A (FA \| Clean) | Setup B (FA \| Clean) | Setup C (FA \| Clean) | Setup D (FA \| Clean) |
|---|---:|---:|---:|---:|
| **Digital — Western (EN)** (`65` / `34`) | `13/65` \| `34/34` | `5/65` \| `34/34` | **`0/65`** \| `22/34` | **`0/65`** \| `22/34` |
| **Digital — Western (AR)** (`36` / `20`) | `12/36` \| `8/20` | `3/36` \| `20/20` | **`0/36`** \| **`19/20`** | **`0/36`** \| **`19/20`** |
| **Digital — Arabic-Indic (AR)** (`27` / `13`) | `3/27` \| `9/13` | `2/27` \| `13/13` | **`0/27`** \| `0/13` | **`0/27`** \| `0/13` |
| **Scan — Western (EN)** (`35` / `16`) | `24/35` \| `15/16` | `3/35` \| `11/16` | **`0/35`** \| `5/16` | **`0/35`** \| `5/16` |
| **Scan — Western (AR)** (`22` / `11`) | `16/22` \| `10/11` | `3/22` \| `5/11` | **`0/22`** \| `4/11` | **`0/22`** \| **`7/11`** |
| **Scan — Arabic-Indic (AR)** (`15` / `6`) | `3/15` \| `6/6` | `0/15` \| `0/6` | **`0/15`** \| `0/6` | **`0/15`** \| `0/6` |
| **Total** (`200` / `100`) | `71/200` \| `82/100` | `16/200` \| `83/100` | **`0/200`** \| `50/100` | **`0/200`** \| `53/100` |

### Three-Way Arabic Scan Ablation on Frozen `test_v3` (54 Arabic Scans Across 4 Held-Out Layouts)

| Reader A Model | Valid JSON | 9-Field Acc (54 AR Scans) | Arabic-Indic Digits (21) | Clean Auto-Approved (17) | False Approvals (37) | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|
| Un-tuned `Qwen3-VL-2B` (4-bit) | 51/54 | 64.8% (315/486) | 43.4% | 0/17 | 0/37 | 17.96 s |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | **54/54** | **87.7% (+22.9 pts)** (426/486) | **76.7% (+33.3 pts)** | **7/17** | **0/37** | 18.76 s |
| `Qwen3.5-4B` (Setup C) | 54/54 | 81.1% (394/486) | 65.6% | 4/17 | 0/37 | 12.28 s |

> **Honest Analysis of `test_v3` Numbers (Zero Tuning Against `test_v3`):**
> - **Fair B vs C result:** Using the exact same Reader A, Setup B caught all 4 safety-gate fault classes (`0/10` each on `BLANK_LINE_VALUES`, `REPEATED_PO_LINES`, `TRUNCATED_ID`, `LEADING_DIGIT_AMOUNT`) while still leaking **`16/200` (`8.0%`)** hostile invoices (`10/10 HIDDEN_TEXT`, `5/10 DEGRADED_SCAN`, `1/10 CAP`). Adding strict Reader B (Setups C & D) yielded **`0/200` (`0.0%`, 95% CI `[0.0%, 1.83%]`)** false approvals.
> - **Why Clean Auto-Approved MISSED `>= 60%` (`50/100` Setup C, `53/100` Setup D):**
>   1. **Arabic-Indic digits (`19/100` clean):** Tesseract (`ara+eng`/`eng`) scored **`0/13`** on Arabic-Indic digital invoices and **`0/6`** on Arabic-Indic scans, matching the limitation measured on `dev`. Every Arabic-Indic invoice failed closed to human review.
>   2. **Layout sensitivity on English digital PDFs (`12/34` sent to review):** `Digital — Western (AR)` hit **`19/20 (95.0%)`**, while `Digital — Western (EN)` hit **`22/34 (64.7%)`**. Across held-out layouts, Setup C / D auto-approved `21/25` on `TEST_LEDGER_GRID`, `12/25` / `13/25` on `TEST_MINIMAL_STRIPE`, `11/25` / `13/25` on unseen `TEST_AUDIT_BORDER`, and only **`6/25`** on `TEST_EXECUTIVE_SPLIT`.
>   3. **Scanned Western invoices (`18/27` C / `15/27` D sent to review):** `11/27` (Setup C) and `7/27` (Setup D) already failed in Reader A (typically a dropped repeated digit in a 15-digit tax ID or IBAN), while the rest hit single-digit Tesseract OCR disagreements under exact row-level verification. Fine-tuned `Qwen3-VL-2B` (Setup D) lifted Western Arabic scan auto-approval from `4/11` to `7/11` and overall Arabic scan accuracy from `81.1%` to **`87.7%`**.

### Safety-Gate Audit & Fixes (`fix/safety-gate`)

An adversarial code review found six fail-open holes in the v1 safety gate, plus follow-up identifier and labeled-amount gaps. All were reproduced first via failing regression tests ([`backend/tests/test_safety_gate.py`](backend/tests/test_safety_gate.py)) and fixed strictly fail-closed:

1. **Incomplete or non-positive invoice lines (`rules_engine.py`):** Every line now requires `quantity`, `unit_price`, and `line_total` (`FIELD_MISSING` if absent), `quantity > 0` and `unit_price > 0` (`MATH`), and `net` must be verified against a complete line sum.
2. **Repeated PO lines & positional fallback (`rules_engine.py`):** Quantities are summed per matched `po_line.id`, and `_match_invoice_lines_to_po` resolves explicit `item_code` matches in Pass 1 before allowing positional fallback on unclaimed slots only.
3. **Substring & unanchored amount matching (`readers.py`):** Reader B parses standalone numeric tokens into exact `Decimal` values (preserving Arabic-Indic digits and thousands commas), requires exact numeric equality, and anchors `net`, `vat_amount`, and `total` strictly to the OCR row carrying their own EN/AR label.
4. **Truncated identifiers & dates (`readers.py`):** Identifiers (`invoice_number`, `po_number`, `supplier_tax_id`, `iban`) treat `-`, `/`, `_`, `.`, and spaces as internal separators with strict whole-token start/end boundaries (e.g. `INV_7` confirms `INV_7`, while `INV-7_2` or `INV-7.2` never confirms `INV-7`). Dates require whole-token boundaries.
5. **Line-item Reader B verification & dual-PSM Y-band OCR (`readers.py`):** Reader B verifies every line's exact `(quantity, unit_price, line_total)` multiset on the same OCR row using 350 DPI 4-pass dual-PSM Tesseract (`ara+eng`/`eng` × `--psm 6`/`--psm 3`) with horizontal overlap-deduplicated Y-band row merging (chosen on `dev`).
6. **Manual-approval posting guard (`posting.py`):** `post_approved_invoice` raises `PostingError` on any incomplete or non-positive line instead of coercing `None` to `0`.

### Previous Results — v2 (Inconclusive)

> **Inconclusive:** On frozen `test_v2` ([`evals/test_v2_freeze.sha256`](evals/test_v2_freeze.sha256), [`evals/results_v2_abc.md`](evals/results_v2_abc.md), [`evals/results_v2_abcd.md`](evals/results_v2_abcd.md)), Setups C and D auto-approved **`0/100` clean invoices** because the identifier regex omitted `_` (`EG-TEST_V2-0001`), alongside Arabic-Indic OCR and scan line-row failures. Because `0/100` clean invoices passed, `test_v2`'s `0/200` false-approval counts are **inconclusive** and cannot support safety claims. Files remain untouched for provenance.

| Setup (v2 Inconclusive) | False Approvals (/200, 95% CI) | Clean Auto-Approved (/100) | Status |
|---|---:|---:|---|
| A | 65/200 (32.5%, [26.06%, 39.47%]) | 84/100 (84.0%) | Baseline |
| B | 18/200 (9.0%, [5.42%, 13.85%]) | 84/100 (84.0%) | Baseline |
| C | 0/200 (0.0%, [0.0%, 1.83%]) | 0/100 (0.0%) | **Inconclusive** |
| D (QLoRA 2B) | 0/200 (0.0%, [0.0%, 1.83%]) | 0/100 (0.0%) | **Inconclusive** |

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
- `backend-unit-and-e2e`: **74** unit/E2E FastAPI, OCR, and fail-closed safety-gate tests + `ruff` lint.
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
- **Arabic-Indic OCR limitation:** Tesseract (`ara+eng` / `eng`) failed exact verification on `0/13` Arabic-Indic digital and `0/6` Arabic-Indic scanned clean invoices in `test_v3` (and `0/7` in `dev`). These fail closed to human review rather than using fuzzy matching or digit guessing.
- **Layout & scan OCR sensitivity:** Even with Western digits, exact row-level OCR verification routed `12/34` EN digital invoices (primarily `TEST_EXECUTIVE_SPLIT`, where only `6/25` auto-approved vs `21/25` on `TEST_LEDGER_GRID`) and `15–18/27` Western scans to human review.
- **OCR settings tuned on `dev`:** The `350 DPI` dual-PSM Y-band configuration was chosen on `dev` (`31/50 = 62.0%` clean auto-approved); on unseen `test_v3` it achieved `50/100 (50.0%)` (Setup C) and `53/100 (53.0%)` (Setup D), missing the `>= 60%` clean target.
- Synthetic training and test invoices are cleaner and less varied than real-world multi-page vendor scans.
- Two independent readers can still make the same mistake on an edge-case character.
- A forged invoice that matches a real PO, Goods Receipt, vendor tax ID, and IBAN in every detail can still pass automated controls.
- VeriLedger is a mock ERP and reference architecture, not a certified accounting system.
