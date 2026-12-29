# VeriLedger (قَيد)

[![CI](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/MichaelHany23/veriledger-ai/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-emerald.svg)](LICENSE)

**AI reads the invoice, deterministic code decides whether it may be paid, and the false-approval rate is measured on hostile inputs.**

> **Recruiters & Engineering Managers:** Read the full [**Forward Deployed Engineer Case Study (`docs/FDE_CASE_STUDY.md`)**](docs/FDE_CASE_STUDY.md) for the business problem framing, system architecture diagram, threat model, FDE competency matrix, measured hardware/OCR trade-offs, and a 3-minute live evaluation playbook.

## Results (Hostile Test Set — 300 Invoices: 100 Clean, 200 Faulty)

Evaluated on the strictly held-out, SHA-256 frozen test set ([`evals/test_set_freeze.sha256`](evals/test_set_freeze.sha256), layouts `TEST_EXECUTIVE_SPLIT` & `TEST_MINIMAL_STRIPE`, 150 Arabic / 150 English, 53 Arabic scans). Full A–D breakdown & 3-way Arabic scan ablation: [`evals/results_abcd.md`](evals/results_abcd.md) (Setups A–C per-fault matrix: [`evals/results_abc.md`](evals/results_abc.md)).

| Setup | Reads | Decides | False Approvals (/200) | 95% CI (Clopper-Pearson) | Clean Auto-Approved (/100) | Field Accuracy (All / AR Scan) | Sec / Invoice |
|---|---|---|---:|---:|---:|---:|---:|
| A | `qwen3.5:4b` | `qwen3.5:4b` | **65/200** (32.5%) | [26.06%, 39.47%] | 84/100 (84.0%) | N/A | 4.94 s |
| B | `qwen3.5:4b` (single reader) | Code | **10/200** (5.0%) | [2.42%, 9.0%] | 53/100 (53.0%) | 89.3% / 84.7% | 7.62 s |
| **C (Default)** | **Two readers (`qwen3.5:4b` + Tesseract B)** | **Code** | **0/200 (0.0%)** ✅ | **[0.0%, 1.83%]** | **70/100 (70.0%)** ✅ | **96.8%** / 84.7% | **4.55 s** |
| D (QLoRA 2B) | Two readers (FT `Qwen3-VL-2B` on AR scans + Tesseract B) | Code | **3/200** (1.5%) | [0.31%, 4.32%] | **71/100** (71.0%) | **97.5% / 88.7%** | 5.55 s |

> **Why Setup C remains the production default (Honest Stop Rule):**
> - **Dual-reader proof (A → B → C):** Deterministic code dropped false approvals from `65/200` → `10/200`, and Reader B's rendered-page verification + hidden-text check eliminated the remaining `5/13 HIDDEN_TEXT` and `5/13 DEGRADED_SCAN` leaks to reach **`0/200` (`0.0%`)** false approvals with **`70%`** zero-touch automation.
> - **Local Arabic QLoRA result (Setup D):** Fine-tuning `Qwen/Qwen3-VL-2B-Instruct` in 4-bit NF4 for 22.1 minutes on a single 8 GB RTX 5070 (`5,540 MiB` peak VRAM, `1,900` synthetic `DEV_*` Arabic scans, `val_loss: 0.5547 → 0.0135`) lifted 9-field accuracy on the 53 unseen `TEST_*` Arabic scans from **`70.4%` → `88.7%` (`+18.3 pts`)** and Arabic-Indic digits from **`53.5%` → `77.1%` (`+23.6 pts`)**—beating `Qwen3.5-4B` (`84.7%`) at `1.7 GB` vs `6.7 GB` VRAM.
> - **Stop Rule (`KEEP_4B_DEFAULT_REPORT_HONESTLY`):** Despite winning on extraction accuracy (`88.7%` vs `84.7%`), Setup D introduced **`3/200` (`1.5%`)** false approvals (`2/14 QTY_OVER`, `1/13 DEGRADED_SCAN`). Per our pre-committed safety rule, **`Qwen3.5-4B` (Setup C, `0/200` false approvals)** stays the production default and this trade-off is reported honestly.

### Completed Feasibility & Model Benchmarks (Local RTX 5070 Laptop 8 GB)
- **Reader A 4B Vision Shootout ([`evals/phase3_reader_a_shootout.md`](evals/phase3_reader_a_shootout.md)):** **`qwen3.5:4b`** won on 9-field exact accuracy (**93.3%** vs **92.2%**), line items (**10/10** vs **8/10**), and IBAN accuracy (**9/10** vs **6/10**) on 10 balanced dev scans (`qwen3-vl:4b` was 3.4× faster at `7.30s` and `-821 MiB` VRAM).
- **Reader B OCR Selection ([`evals/spike2_ocr_results.md`](evals/spike2_ocr_results.md)):** Tesseract (`ara+eng`) achieved **88.9%** overall recall (**97.8%** English, **91.7%** scans) at **1.12s/page** and **0 MiB GPU VRAM delta**, outperforming local `qwen3.5:4b` vision (**76.7%** overall, **58.3%** scans, **9.70s/page**, **+4.1 GB VRAM**).
- **On-Device QLoRA Training & Ablation ([`evals/results_abcd.md`](evals/results_abcd.md)):** Full 1-epoch 4-bit NF4 QLoRA fine-tune (`r=8`, `3.21M` trainable params = `0.15%`, prompt-masked loss) of `Qwen/Qwen3-VL-2B-Instruct` on 1,900 synthetic Arabic scans completed in **22.1 minutes** at **5,540 MiB** peak VRAM (`val_loss: 0.5547 → 0.0135`), lifting unseen `TEST_*` Arabic scan accuracy from **70.4% → 88.7%** (beating `Qwen3.5-4B`'s **84.7%** at **1,742 MiB** inference VRAM).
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
