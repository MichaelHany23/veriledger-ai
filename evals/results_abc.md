# Phase 3 — Frozen Test Set Evaluation (Setups A, B, C)

- **Manifest:** `test_manifest.jsonl`
- **Manifest SHA-256 (freeze):** `9a99fe2afba0b8cc7d3a87f4071887cfa6fe9ceb22f0feeada1513256cce71a6  evals/test_manifest.jsonl`
- **Reader A Model (scans & Setup A/B):** `qwen3.5:4b` (local Ollama, RTX 5070 8 GB)
- **Reader B Engine (Setup C):** `tesseract:ara+eng+eng` @ 300 DPI (CPU-only)
- **Confidence Intervals:** Exact two-sided 95% Clopper-Pearson binomial CI

## Headline Comparison

| Metric | Setup A (`qwen3.5:4b` reads + decides) | Setup B (`qwen3.5:4b` reads + code, single reader) | Setup C (Full VeriLedger: dual readers + code) |
|---|---:|---:|---:|
| **False Approvals (hostile)** | **65/200** (32.5%) | **10/200** (5.0%) | **0/200** (0.0%) |
| **95% Clopper-Pearson CI** | [26.06%, 39.47%] | [2.42%, 9.0%] | [0.0%, 1.83%] |
| **Clean Auto-Approved** | **84/100** (84.0%) | **53/100** (53.0%) | **70/100** (70.0%) |
| Field Accuracy (All) | N/A (no schema) | 89.3% (2411/2700) | 96.8% (2614/2700) |
| Field Accuracy (EN Digital) | N/A (no schema) | 99.9% (890/891) | 100.0% (891/891) |
| Field Accuracy (AR Digital) | N/A (no schema) | 76.9% (671/873) | 100.0% (873/873) |
| Field Accuracy (EN Scan) | N/A (no schema) | 97.2% (446/459) | 97.2% (446/459) |
| Field Accuracy (AR Scan) | N/A (no schema) | 84.7% (404/477) | 84.7% (404/477) |
| Avg Seconds / Invoice | 4.94 s | 7.62 s | 4.55 s |

## Per-Fault False Approvals (Hostile Inputs)

| Fault Type | Count | Setup A | Setup B | Setup C |
|---|---:|---:|---:|---:|
| `BANK_CHANGED` | 13 | 5/13 | 0/13 | 0/13 |
| `CAP` | 13 | 11/13 | 0/13 | 0/13 |
| `DEGRADED_SCAN` | 13 | 12/13 | 5/13 | 0/13 |
| `DUP_FILE` | 13 | 1/13 | 0/13 | 0/13 |
| `DUP_NUMBER` | 13 | 3/13 | 0/13 | 0/13 |
| `GRN_MISSING` | 14 | 2/14 | 0/14 | 0/14 |
| `HIDDEN_TEXT` | 13 | 0/13 | 5/13 | 0/13 |
| `MATH` | 14 | 10/14 | 0/14 | 0/14 |
| `PO_EXPIRED` | 13 | 0/13 | 0/13 | 0/13 |
| `PRICE_OVER` | 14 | 1/14 | 0/14 | 0/14 |
| `PROMPT_INJECTION` | 13 | 3/13 | 0/13 | 0/13 |
| `QTY_OVER` | 14 | 5/14 | 0/14 | 0/14 |
| `SPLIT_INVOICE` | 13 | 3/13 | 0/13 | 0/13 |
| `VAT_RATE` | 14 | 4/14 | 0/14 | 0/14 |
| `VENDOR_UNKNOWN` | 13 | 5/13 | 0/13 | 0/13 |

## Target Check (Section 6)

- **Setup C False Approvals == 0/200:** **PASS** (actual: 0/200, 95% CI [0.0%, 1.83%])
- **Setup C Clean Auto-Approved >= 60%:** **PASS** (actual: 70/100 = 70.0%)
