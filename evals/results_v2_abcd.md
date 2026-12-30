# VeriLedger (قَيد) — Complete Evaluation Results (Setups A, B, C, D)

- **Frozen Test Manifest:** `evals/test_v2_manifest.jsonl` (300 invoices: 100 clean, 200 faulty; 53 Arabic scans)
- **Manifest SHA-256 Verified:** `296baaaa4cf8b09b40afb80f58741350935930011bd5f66801b37408976aa6b4`
- **Section 7 Stop Rule Decision:** **`ADOPT_FINETUNED_2B_FOR_AR_SCANS`** — Fine-tuned 2B beat 4B on frozen Arabic scans (86.4% vs 77.6%, +20.6 pts over un-tuned 2B 65.8%) with 0/200 false approvals.

## 1. End-to-End 300-Invoice Comparison (Setups A, B, C, D)

| Setup | Architecture | False Approvals / 200 (95% CI) | Clean Auto-Approved / 100 | 9-Field Acc (All) | AR Scan Acc (53) | Avg Latency |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **A** | `qwen3.5:4b` reads + decides | `65/200` (32.5%, [26.06%, 39.47%]) | `84/100` (84.0%) | — | — | 4.39s |
| **B** | Same Reader A + 14 rules (no Reader B verifier) | `18/200` (9.0%, [5.42%, 13.85%]) | `84/100` (84.0%) | 95.4% | 77.6% | 2.34s |
| **C** | **Full VeriLedger** (Reader A + Tesseract Reader B + 14 rules) | **`0/200`** (0.0%, [0.0%, 1.83%]) | **`0/100`** (0.0%) | **95.4%** | 77.6% | 4.02s |
| **D** | **Full VeriLedger + QLoRA 2B** (AR scans via FT 2B) | **`0/200`** (0.0%, [0.0%, 1.83%]) | **`0/100`** (0.0%) | **97.0%** | **86.4%** | 5.1s |

## 2. Three-Way Arabic Scan Ablation (53 Frozen Arabic Scans, Held-Out `TEST_*` Layouts)

| Reader A Model | Valid JSON | 9-Field Acc (53 AR Scans) | Arabic-Indic Digits Acc (22) | Clean Auto-Approved (17) | False Approvals (36) | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Un-tuned `Qwen3-VL-2B` (4-bit)** | 52/53 | 65.8% (314/477) | 43.4% | 0/17 | 0/36 | 12.17s |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | 53/53 | **86.4%** (412/477) | **74.7%** | 0/17 | 0/36 | 14.75s |
| **`Qwen3.5-4B` (Setup C)** | 53/53 | 77.6% (370/477) | 63.6% | 0/17 | 0/36 | 8.64s |

### Per-Field Accuracy on the 53 Frozen Arabic Scans

| Field | Un-tuned 2B | Fine-Tuned 2B (QLoRA) | Qwen3.5-4B (Setup C) |
| :--- | :---: | :---: | :---: |
| `supplier_tax_id` | 71.7% | 83.0% | 49.1% |
| `invoice_number` | 92.5% | 100.0% | 100.0% |
| `invoice_date` | 98.1% | 100.0% | 100.0% |
| `currency` | 9.4% | 100.0% | 100.0% |
| `net` | 58.5% | 79.2% | 58.5% |
| `vat_amount` | 58.5% | 75.5% | 62.3% |
| `total` | 56.6% | 69.8% | 60.4% |
| `po_number` | 96.2% | 100.0% | 100.0% |
| `iban` | 50.9% | 69.8% | 67.9% |

## 3. Local QLoRA Training Summary (RTX 5070 8 GB, WSL2)

- **Base Model:** `Qwen/Qwen3-VL-2B-Instruct` (4-bit NF4, `bfloat16`, prompt-masked `labels=-100`)
- **Training Data:** 1900 train / 100 val synthetic Arabic scans (strictly `DEV_*` layouts: `DEV_CLASSIC_BOX, DEV_COMPACT_GRID, DEV_MODERN_BAR`)
- **LoRA Config:** `r=8`, `alpha=16`, `epochs=1`, `grad_accum=8`, `lr=0.0002`
- **Validation Loss:** `0.5547` → **`0.0135`**
- **Peak VRAM Reserved:** `5540.0 MiB` / `8150.6 MiB`
- **Training Time:** `22.1 min`
