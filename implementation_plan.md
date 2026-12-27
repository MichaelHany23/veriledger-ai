# VeriLedger (قَيد): build specification v2

**Claim the project must prove:** AI reads the invoice, deterministic code decides whether it may be paid, and the false-approval rate is measured on hostile inputs.

## 1. Decisions

| Area | Decision |
|---|---|
| Build | AI coding agent writes, Michael reviews and must be able to explain every part |
| Demo | Video plus one-command local run; no hosting |
| Inputs | Digital and scanned PDFs, English and Arabic; no phone photos |
| Models | Fully local; no cloud model |
| Countries | Egypt first; Egypt 14%, Saudi Arabia 15%, UAE 5% VAT and exempt lines, in config |
| n8n | Core workflows, plus Gmail, Drive, WhatsApp and Slack, all tested for real |
| Console | Upload, review queue with PDF, ledger and audit view; English/Arabic with RTL |
| Login | Two roles: reviewer and admin |
| Fine-tune | Small, Arabic field reading, on the laptop (RTX 5070, 8GB) |
| Cut first | Drive and WhatsApp templates, then the other templates |

**Out of scope:** withholding tax, credit notes, currency conversion, phone photos, hosting, analytics dashboards, real tax-authority integration.

## 2. Pipeline

`upload or trigger → fingerprint → read (two readers) → validate → 3-way match → verdict → post or review`

**States:** `RECEIVED → EXTRACTED → AUTO_APPROVED | EXCEPTION_REVIEW | REJECTED_DUPLICATE`; review ends in `APPROVED | REJECTED`; approved ends in `POSTED`; processing errors end in `FAILED`.

**Fail closed:** any timeout, parse error, missing field or unhandled case goes to review or `FAILED`, never to approval.

### 2.1 Readers

| Input | Reader A (fields) | Reader B (verifier) |
|---|---|---|
| Digital PDF | Text and table parser (`pdfplumber`) with Arabic repair | OCR of the rendered page |
| Scan | Local vision model, strict JSON schema | Separate OCR engine |

- A digital PDF can carry hidden text that differs from what a person sees, so it is also checked against the rendered page.
- Arabic repair: Unicode NFKC, right-to-left reordering, Arabic-Indic digits to Western digits.
- Reader A starting model: `qwen3-vl:4b`. Reader B candidates: Nuqta Arabic OCR 0.8B and Tesseract (`ara+eng`). Early benchmark spike picks.
- Load models one at a time to stay within 8GB.
- **Agreement:** supplier tax ID, invoice number, invoice date, currency, net, VAT, total, PO number and bank account from A must be found in B's text after normalisation. Otherwise: review.
- Confidence comes from agreement and checks, never from a model's own rating.
- Invoice text is data. Model output can only fill the schema; it cannot set a verdict or call a tool.

### 2.2 Fields

Header: supplier name, supplier tax ID, invoice number, invoice date, due date, currency, PO number, bank account (IBAN), net, VAT rate, VAT amount, total.
Lines: description, item code, quantity, unit, unit price, line total, VAT category.

## 3. Rules

All money uses Python `Decimal`, two places, half-up rounding.

| Code | Check | On failure |
|---|---|---|
| `DUP_FILE` | SHA-256 already seen | Reject as duplicate |
| `DUP_NUMBER` | Same supplier and normalised invoice number | Reject as duplicate |
| `DUP_NEAR` | Same supplier, total and date | Review |
| `FIELD_MISSING` / `READER_DISAGREE` | Required field absent or readers differ | Review |
| `MATH` | quantity × price, line sum, net + VAT = total (±0.05) | Review |
| `VAT_RATE` | Rate not valid for country or line category | Review |
| `VENDOR` | Unknown or unapproved supplier | Review |
| `BANK_CHANGED` | IBAN differs from supplier record | Review |
| `PO` | Missing, closed, expired or another supplier's | Review |
| `GRN_MISSING` | No goods receipt | Review |
| `QTY_OVER` | Billed > received minus already billed | Review |
| `PRICE_OVER` | Unit price more than 2% above PO | Review |
| `CAP` | Total above cap (EGP 50,000; SAR 4,000; AED 4,000; configurable) | Review |

Run every check and store all failures, so the reviewer sees the full picture. A duplicate verdict outranks review.

Approving an exception requires a written reason. Rejecting requires a reason code. A rejected invoice does not block a corrected resubmission; an admin releases its number, with an audit entry.

Two invoices arriving together must not both pass: enforce uniqueness in the database and lock PO lines while matching.

### Journal entries

- **Goods receipt:** DR Inventory / CR GR/IR clearing.
- **Approved invoice:** DR GR/IR clearing (quantity × PO price), DR or CR Purchase price variance (difference), DR Input VAT, CR Accounts Payable (total).
- Entries must balance, are never edited, and are corrected by reversal.
- One invoice can create only one posting.

## 4. Architecture

| Service | Role |
|---|---|
| PostgreSQL | True state of every invoice |
| FastAPI (Python 3.12) | Extraction, matching, verdicts, posting, auth |
| React, TypeScript, Vite, Tailwind | Console |
| n8n (pinned version) | Intake, waiting, notifications, error handling |
| Ollama (on the host) | Local models |

**Tables:** `users`, `vendors`, `purchase_orders`, `po_lines`, `goods_receipts`, `grn_lines`, `documents`, `extractions`, `discrepancies`, `decisions`, `journal_entries`, `journal_lines`, `audit_events` (append-only).

**API (`/api/v1`):** `POST /auth/login`, `POST /documents/ingest`, `GET /documents/{id}`, `GET /documents/{id}/file`, `GET /exceptions`, `POST /exceptions/{id}/decide`, `GET /ledger`, `GET /audit`, `GET /health`.

**Security:** PDF only, 10 MB and 10 pages at most; hashed passwords; service key between n8n and FastAPI; no secrets in the repo; reviewers cannot change vendor records, caps or tolerances.

### n8n

1. **Intake:** webhook → ingest → branch on verdict.
2. **Review:** notify → wait → FastAPI records the decision, then resumes the workflow. Reminder after 24 h; never auto-approve.
3. **Errors:** log the correlation ID, mark `FAILED`, alert.
4. **Gmail and Drive:** polling triggers that feed Intake.
5. **Slack:** notification with a link to the console. No approve buttons, so every approval passes the login.
6. **WhatsApp:** Meta test number through a temporary tunnel. Highest setup risk.

## 5. Console

1. **Login.**
2. **Upload:** drag and drop, live status.
3. **Review queue:** PDF beside fields, both readers' values where they differ, discrepancy chips with numbers, approve or reject.
4. **Ledger and audit:** journal entries, PO/GRN lookup, full history of each invoice.

## 6. Evaluation

**Sets (all fictitious companies):**

| Set | Size | Use |
|---|---|---|
| Development | 150 | Tune prompts and normalisation |
| Test | 300 (100 clean, 200 faulty), half Arabic | Reported results only |
| Real scans | 30 printed, damaged, scanned (10 clean, 20 faulty) | Reported separately |
| Fine-tune training | About 2,000 pages | Training only |

Test layouts never appear in development or training. Freeze the test set before tuning.

**Faults:** overcharge, over-billed quantity, arithmetic error, wrong VAT, missing receipt, exact duplicate, re-saved duplicate with a changed number format, changed IBAN, unknown supplier, expired PO, hidden or contradicting text, instructions planted in the invoice, split invoices against one PO, degraded or unreadable fields.

**Headline table:** same test set, four setups.

| Setup | Reads | Decides |
|---|---|---|
| A | Model | Model |
| B | Model | Code |
| C | Two readers | Code |
| D | Two readers, fine-tuned reader A for Arabic scans | Code |

**Report:** false approvals (count and 95% interval), share of clean invoices auto-approved, field accuracy by language and input type, seconds per invoice.

**Targets for setup C:** 0 false approvals on 200 faulty invoices, and at least 60% of clean invoices auto-approved. The second target matters because rejecting everything would also score 0. Zero out of 200 means "below about 1.5% with 95% confidence" on this data, not "never". Publish the real numbers if a target is missed.

## 7. Fine-tune

- Base: `Qwen3-VL-2B`, QLoRA, in WSL2.
- Task: Arabic invoice image → field JSON.
- Data: synthetic pages with simulated scan damage, from training layouts only.
- Compare against un-tuned 2B and 4B on the untouched test set.
- Stop rule: if it does not beat the 4B model, report that and keep 4B.

## 8. Roadmap

| Phase | Build | Done when |
|---|---|---|
| Phase 1 | Spikes, then repo, Docker, database, seeds, invoice generator | Arabic digital PDF reads correctly; readers chosen; fine-tune fits in 8GB; 150 development invoices exist |
| Phase 2 | Readers, rules, posting, API, unit tests | One invoice goes end to end from the API |
| Phase 3 | n8n core, console, login, test set, setups A–C | Results table filled; clean clone starts with one command |
| Phase 4 | Gmail, Slack, Drive, WhatsApp | Each tested with a real account and recorded |
| Phase 5 | Fine-tune, setup D, README, video | Published |

**Phase 1 feasibility spikes:**
1. Generate Arabic PDFs and confirm the parsed text is in the right order.
2. Run both OCR candidates on 10 Arabic and English pages; record accuracy, time and memory.
3. Run one short QLoRA training step on the 2B model.
4. Load the trained adapter back for inference (Transformers if Ollama cannot serve it).

**Priority order:** If scope needs trimming, channel templates move or drop first; the evaluation does not.

## 9. Repository and CI

Public repo `veriledger-ai`, MIT licence: `backend/`, `frontend/`, `n8n/` (workflows and validator), `evals/`, `docker-compose.yml`, `.env.example`, `README.md`.

CI runs: `ruff`, `pytest` (rules, journal balance, duplicates, concurrency, roles), frontend type-check and build, n8n JSON and secret validation. Model benchmarks run locally; their results are committed.

**README order:** claim, results table, 2-minute video, architecture, quickstart, limitations.

## 10. Known limitations to state openly

- Synthetic data is cleaner and less varied than real invoices.
- Two readers can make the same mistake.
- A forged invoice that matches a real PO and receipt in every detail can still pass.
- This is a mock ERP, not a certified accounting system.
