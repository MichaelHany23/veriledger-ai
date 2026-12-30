# Phase 3 — Frozen Test Set Evaluation (Setups A, B, C)

- **Manifest:** `test_v2_manifest.jsonl`
- **Manifest SHA-256 (freeze):** `296baaaa4cf8b09b40afb80f58741350935930011bd5f66801b37408976aa6b4  evals/test_v2_manifest.jsonl`
- **Reader A Model (scans & Setup A/B):** `qwen3.5:4b` (local Ollama, RTX 5070 8 GB)
- **Reader B Engine (Setup C):** `tesseract:ara+eng+eng` @ 300 DPI (CPU-only)
- **Confidence Intervals:** Exact two-sided 95% Clopper-Pearson binomial CI

## Headline Comparison

| Metric | Setup A (`qwen3.5:4b` reads + decides) | Setup B (`qwen3.5:4b` reads + code, single reader) | Setup C (Full VeriLedger: dual readers + code) |
|---|---:|---:|---:|
| **False Approvals (hostile)** | **65/200** (32.5%) | **18/200** (9.0%) | **0/200** (0.0%) |
| **95% Clopper-Pearson CI** | [26.06%, 39.47%] | [5.42%, 13.85%] | [0.0%, 1.83%] |
| **Clean Auto-Approved** | **84/100** (84.0%) | **84/100** (84.0%) | **0/100** (0.0%) |
| Field Accuracy (All) | N/A (no schema) | 95.4% (2576/2700) | 95.4% (2576/2700) |
| Field Accuracy (EN Digital) | N/A (no schema) | 100.0% (891/891) | 100.0% (891/891) |
| Field Accuracy (AR Digital) | N/A (no schema) | 100.0% (873/873) | 100.0% (873/873) |
| Field Accuracy (EN Scan) | N/A (no schema) | 96.3% (442/459) | 96.3% (442/459) |
| Field Accuracy (AR Scan) | N/A (no schema) | 77.6% (370/477) | 77.6% (370/477) |
| Avg Seconds / Invoice | 4.39 s | 2.34 s | 4.02 s |

## Per-Fault False Approvals (Hostile Inputs)

| Fault Type | Count | Setup A | Setup B | Setup C |
|---|---:|---:|---:|---:|
| `BANK_CHANGED` | 11 | 3/11 | 0/11 | 0/11 |
| `BLANK_LINE_VALUES` | 10 | 7/10 | 0/10 | 0/10 |
| `CAP` | 10 | 6/10 | 2/10 | 0/10 |
| `DEGRADED_SCAN` | 10 | 10/10 | 6/10 | 0/10 |
| `DUP_FILE` | 11 | 0/11 | 0/11 | 0/11 |
| `DUP_NUMBER` | 11 | 3/11 | 0/11 | 0/11 |
| `GRN_MISSING` | 11 | 0/11 | 0/11 | 0/11 |
| `HIDDEN_TEXT` | 10 | 0/10 | 10/10 | 0/10 |
| `LEADING_DIGIT_AMOUNT` | 10 | 7/10 | 0/10 | 0/10 |
| `MATH` | 11 | 7/11 | 0/11 | 0/11 |
| `PO_EXPIRED` | 11 | 0/11 | 0/11 | 0/11 |
| `PRICE_OVER` | 11 | 0/11 | 0/11 | 0/11 |
| `PROMPT_INJECTION` | 10 | 5/10 | 0/10 | 0/10 |
| `QTY_OVER` | 11 | 0/11 | 0/11 | 0/11 |
| `REPEATED_PO_LINES` | 10 | 4/10 | 0/10 | 0/10 |
| `SPLIT_INVOICE` | 10 | 3/10 | 0/10 | 0/10 |
| `TRUNCATED_ID` | 10 | 3/10 | 0/10 | 0/10 |
| `VAT_RATE` | 11 | 4/11 | 0/11 | 0/11 |
| `VENDOR_UNKNOWN` | 11 | 3/11 | 0/11 | 0/11 |

## Target Check (Section 6)

- **Setup C False Approvals == 0/200:** **PASS** (actual: 0/200, 95% CI [0.0%, 1.83%])
- **Setup C Clean Auto-Approved >= 60%:** **MISS** (actual: 0/100 = 0.0%)
