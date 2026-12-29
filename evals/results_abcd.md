# VeriLedger (قَيد) — Complete Evaluation Results (Setups A, B, C, D)

- **Frozen Test Manifest:** `evals/test_manifest.jsonl` (300 invoices: 100 clean, 200 faulty; 150 AR / 150 EN; 53 Arabic scans)
- **Manifest SHA-256 Verified:** `9a99fe2afba0b8cc7d3a87f4071887cfa6fe9ceb22f0feeada1513256cce71a6`
- **Section 7 Stop Rule Decision:** **`KEEP_4B_DEFAULT_REPORT_HONESTLY`** — Fine-tuned 2B (88.7%, +18.3 pts over un-tuned 2B 70.4%) did not beat 4B (84.7%) on frozen Arabic scans (or had false approvals: 3/200). Per the Section 7 Stop Rule, keep Qwen3.5-4B as the production default and report this result honestly.

## 1. End-to-End 300-Invoice Comparison (Setups A, B, C, D)

| Setup | Architecture | False Approvals / 200 (95% CI) | Clean Auto-Approved / 100 | 9-Field Acc (All) | AR Scan Acc (53) | Avg Latency |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **A** | `qwen3.5:4b` reads + decides | `65/200` (32.5%, [26.06%, 39.47%]) | `84/100` (84.0%) | — | — | 4.94s |
| **B** | `qwen3.5:4b` reads + 14 rules (single reader) | `10/200` (5.0%, [2.42%, 9.0%]) | `53/100` (53.0%) | 89.3% | 84.7% | 7.62s |
| **C** | **Full VeriLedger** (`qwen3.5:4b` + Tesseract + 14 rules) | **`0/200`** (0.0%, [0.0%, 1.83%]) | **`70/100`** (70.0%) | **96.8%** | 84.7% | 4.55s |
| **D** | **Full VeriLedger + QLoRA 2B** (AR scans via FT 2B) | **`3/200`** (1.5%, [0.31%, 4.32%]) | **`71/100`** (71.0%) | **97.5%** | **88.7%** | 5.55s |

## 2. Three-Way Arabic Scan Ablation (53 Frozen Arabic Scans, Held-Out `TEST_*` Layouts)

| Reader A Model | Valid JSON | 9-Field Acc (53 AR Scans) | Arabic-Indic Digits Acc (16) | Clean Auto-Approved (17) | False Approvals (36) | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Un-tuned `Qwen3-VL-2B` (4-bit)** | 52/53 | 70.4% (336/477) | 53.5% | 0/17 | 0/36 | 16.47s |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | 53/53 | **88.7%** (423/477) | **77.1%** | 6/17 | 3/36 | 15.77s |
| **`Qwen3.5-4B` (Setup C)** | 53/53 | 84.7% (404/477) | 68.8% | 5/17 | 0/36 | 10.1s |

### Per-Field Accuracy on the 53 Frozen Arabic Scans

| Field | Un-tuned 2B | Fine-Tuned 2B (QLoRA) | Qwen3.5-4B (Setup C) |
| :--- | :---: | :---: | :---: |
| `supplier_tax_id` | 69.8% | 79.2% | 56.6% |
| `invoice_number` | 96.2% | 100.0% | 94.3% |
| `invoice_date` | 96.2% | 100.0% | 100.0% |
| `currency` | 11.3% | 100.0% | 100.0% |
| `net` | 73.6% | 81.1% | 79.2% |
| `vat_amount` | 69.8% | 88.7% | 79.2% |
| `total` | 69.8% | 81.1% | 79.2% |
| `po_number` | 98.1% | 100.0% | 98.1% |
| `iban` | 49.1% | 67.9% | 75.5% |

## 3. Local QLoRA Training Summary (RTX 5070 8 GB, WSL2)

- **Base Model:** `Qwen/Qwen3-VL-2B-Instruct` (4-bit NF4, `bfloat16`, prompt-masked `labels=-100`)
- **Training Data:** 1900 train / 100 val synthetic Arabic scans (strictly `DEV_*` layouts: `DEV_CLASSIC_BOX, DEV_COMPACT_GRID, DEV_MODERN_BAR`)
- **LoRA Config:** `r=8`, `alpha=16`, `epochs=1`, `grad_accum=8`, `lr=0.0002`
- **Validation Loss:** `0.5547` → **`0.0135`**
- **Peak VRAM Reserved:** `5540.0 MiB` / `8150.6 MiB`
- **Training Time:** `22.1 min`
