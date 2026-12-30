# VeriLedger (قَيد) — Complete Evaluation Results (Setups A, B, C, D)

- **Frozen Test Manifest:** `evals/test_v3_manifest.jsonl` (300 invoices: 100 clean, 200 faulty; 54 Arabic scans)
- **Manifest SHA-256 Verified:** `cff5b4cd70a430b64be01e9358da689c270595ff088125e30510d801e5863c9b`
- **Section 7 Stop Rule Decision:** **`ADOPT_FINETUNED_2B_FOR_AR_SCANS`** — Fine-tuned 2B beat 4B on frozen Arabic scans (87.7% vs 81.1%, +22.9 pts over un-tuned 2B 64.8%) with 0/200 false approvals.

## 1. End-to-End 300-Invoice Comparison (Setups A, B, C, D)

| Setup | Architecture | False Approvals / 200 (95% CI) | Clean Auto-Approved / 100 | 9-Field Acc (All) | AR Scan Acc (54) | Avg Latency |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **A** | `qwen3.5:4b` reads + decides | `71/200` (35.5%, [28.88%, 42.56%]) | `82/100` (82.0%) | — | — | 4.81s |
| **B** | Same Reader A + 14 rules (no Reader B verifier) | `16/200` (8.0%, [4.64%, 12.67%]) | `83/100` (83.0%) | 95.8% | 81.1% | 2.6s |
| **C** | **Full VeriLedger** (Reader A + Tesseract Reader B + 14 rules) | **`0/200`** (0.0%, [0.0%, 1.83%]) | **`50/100`** (50.0%) | **95.8%** | 81.1% | 6.79s |
| **D** | **Full VeriLedger + QLoRA 2B** (AR scans via FT 2B) | **`0/200`** (0.0%, [0.0%, 1.83%]) | **`53/100`** (53.0%) | **97.0%** | **87.7%** | 7.96s |

## 2. Three-Way Arabic Scan Ablation (54 Frozen Arabic Scans, Held-Out `TEST_*` Layouts)

| Reader A Model | Valid JSON | 9-Field Acc (54 AR Scans) | Arabic-Indic Digits Acc (21) | Clean Auto-Approved (17) | False Approvals (37) | Avg Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Un-tuned `Qwen3-VL-2B` (4-bit)** | 51/54 | 64.8% (315/486) | 43.4% | 0/17 | 0/37 | 17.96s |
| **QLoRA Fine-Tuned `Qwen3-VL-2B`** | 54/54 | **87.7%** (426/486) | **76.7%** | 7/17 | 0/37 | 18.76s |
| **`Qwen3.5-4B` (Setup C)** | 54/54 | 81.1% (394/486) | 65.6% | 4/17 | 0/37 | 12.28s |

### Per-Field Accuracy on the 54 Frozen Arabic Scans

| Field | Un-tuned 2B | Fine-Tuned 2B (QLoRA) | Qwen3.5-4B (Setup C) |
| :--- | :---: | :---: | :---: |
| `supplier_tax_id` | 61.1% | 85.2% | 61.1% |
| `invoice_number` | 94.4% | 98.1% | 92.6% |
| `invoice_date` | 94.4% | 100.0% | 100.0% |
| `currency` | 9.3% | 100.0% | 100.0% |
| `net` | 61.1% | 79.6% | 68.5% |
| `vat_amount` | 59.3% | 81.5% | 72.2% |
| `total` | 57.4% | 79.6% | 70.4% |
| `po_number` | 94.4% | 100.0% | 98.1% |
| `iban` | 51.9% | 64.8% | 66.7% |

## 3. Local QLoRA Training Summary (RTX 5070 8 GB, WSL2)

- **Base Model:** `Qwen/Qwen3-VL-2B-Instruct` (4-bit NF4, `bfloat16`, prompt-masked `labels=-100`)
- **Training Data:** 1900 train / 100 val synthetic Arabic scans (strictly `DEV_*` layouts: `DEV_CLASSIC_BOX, DEV_COMPACT_GRID, DEV_MODERN_BAR`)
- **LoRA Config:** `r=8`, `alpha=16`, `epochs=1`, `grad_accum=8`, `lr=0.0002`
- **Validation Loss:** `0.5547` → **`0.0135`**
- **Peak VRAM Reserved:** `5540.0 MiB` / `8150.6 MiB`
- **Training Time:** `22.1 min`
