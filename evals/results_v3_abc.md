# Phase 3 — Frozen Test Set Evaluation (Setups A, B, C)

- **Manifest:** `test_v3_manifest.jsonl`
- **Manifest SHA-256 (freeze):** `cff5b4cd70a430b64be01e9358da689c270595ff088125e30510d801e5863c9b  evals/test_v3_manifest.jsonl`
- **Reader A Model (scans & Setup A/B):** `qwen3.5:4b` (local Ollama, RTX 5070 8 GB)
- **Reader B Engine (Setup C):** `tesseract:dual-psm-yrow:350dpi` @ 350 DPI (CPU-only)
- **Confidence Intervals:** Exact two-sided 95% Clopper-Pearson binomial CI

## Headline Comparison

| Metric | Setup A (`qwen3.5:4b` reads + decides) | Setup B (`qwen3.5:4b` reads + code, single reader) | Setup C (Full VeriLedger: dual readers + code) |
|---|---:|---:|---:|
| **False Approvals (hostile)** | **71/200** (35.5%) | **16/200** (8.0%) | **0/200** (0.0%) |
| **95% Clopper-Pearson CI** | [28.88%, 42.56%] | [4.64%, 12.67%] | [0.0%, 1.83%] |
| **Clean Auto-Approved** | **82/100** (82.0%) | **83/100** (83.0%) | **50/100** (50.0%) |
| Field Accuracy (All) | N/A (no schema) | 95.8% (2587/2700) | 95.8% (2587/2700) |
| Field Accuracy (EN Digital) | N/A (no schema) | 100.0% (891/891) | 100.0% (891/891) |
| Field Accuracy (AR Digital) | N/A (no schema) | 100.0% (864/864) | 100.0% (864/864) |
| Field Accuracy (EN Scan) | N/A (no schema) | 95.4% (438/459) | 95.4% (438/459) |
| Field Accuracy (AR Scan) | N/A (no schema) | 81.1% (394/486) | 81.1% (394/486) |
| Avg Seconds / Invoice | 4.81 s | 2.6 s | 6.79 s |

## Per-Fault False Approvals (Hostile Inputs)

| Fault Type | Count | Setup A | Setup B | Setup C |
|---|---:|---:|---:|---:|
| `BANK_CHANGED` | 11 | 3/11 | 0/11 | 0/11 |
| `BLANK_LINE_VALUES` | 10 | 6/10 | 0/10 | 0/10 |
| `CAP` | 10 | 10/10 | 1/10 | 0/10 |
| `DEGRADED_SCAN` | 10 | 10/10 | 5/10 | 0/10 |
| `DUP_FILE` | 11 | 0/11 | 0/11 | 0/11 |
| `DUP_NUMBER` | 11 | 6/11 | 0/11 | 0/11 |
| `GRN_MISSING` | 11 | 0/11 | 0/11 | 0/11 |
| `HIDDEN_TEXT` | 10 | 0/10 | 10/10 | 0/10 |
| `LEADING_DIGIT_AMOUNT` | 10 | 4/10 | 0/10 | 0/10 |
| `MATH` | 11 | 9/11 | 0/11 | 0/11 |
| `PO_EXPIRED` | 11 | 0/11 | 0/11 | 0/11 |
| `PRICE_OVER` | 11 | 0/11 | 0/11 | 0/11 |
| `PROMPT_INJECTION` | 10 | 5/10 | 0/10 | 0/10 |
| `QTY_OVER` | 11 | 1/11 | 0/11 | 0/11 |
| `REPEATED_PO_LINES` | 10 | 4/10 | 0/10 | 0/10 |
| `SPLIT_INVOICE` | 10 | 2/10 | 0/10 | 0/10 |
| `TRUNCATED_ID` | 10 | 6/10 | 0/10 | 0/10 |
| `VAT_RATE` | 11 | 2/11 | 0/11 | 0/11 |
| `VENDOR_UNKNOWN` | 11 | 3/11 | 0/11 | 0/11 |

## Target Check (Section 6)

- **Setup C False Approvals == 0/200:** **PASS** (actual: 0/200, 95% CI [0.0%, 1.83%])
- **Setup C Clean Auto-Approved >= 60%:** **MISS** (actual: 50/100 = 50.0%)
