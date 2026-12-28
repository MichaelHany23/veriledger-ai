# Phase 3 — Task 3.4: Reader A 4B Vision Model Shootout

Controlled head-to-head benchmark comparing **`qwen3.5:4b`** and **`qwen3-vl:4b`** 
on the same 10 scanned invoices from `data/dev/` (5 Arabic + 5 English) against the same 
CPU-only Reader B (**Tesseract `ara+eng+eng` at 300 DPI**) verifier.

**Selected Winner:** **`qwen3.5:4b`**

## Summary Comparison

| Metric | `qwen3.5:4b` | `qwen3-vl:4b` |
|---|---:|---:|
| Schema Valid (/10) | 10/10 | 10/10 |
| 9-Field Exact Accuracy (All) | 93.3% (84/90) | 92.2% (83/90) |
| 9-Field Accuracy (English) | 97.8% (44/45) | 95.6% (43/45) |
| 9-Field Accuracy (Arabic) | 88.9% (40/45) | 88.9% (40/45) |
| Line-Item Exact (/10) | 10/10 | 8/10 |
| Reader B Full Agreement (/10) | 4/10 | 5/10 |
| Reader B Avg Matched Fields | 7.9/9 | 8.2/9 |
| Avg Latency (steady-state) | 25.01 s | 7.3 s |
| Median Latency | 25.1 s | 6.97 s |
| Max Latency | 29.2 s | 8.65 s |
| Cold Load Time (warmup) | 37.86 s | 10.34 s |
| Peak VRAM (MiB) | 6718 | 5897 |
| VRAM Delta vs Idle (MiB) | +5511 | +4428 |

## Per-Field Exact Accuracy (/10)

| Field | `qwen3.5:4b` | `qwen3-vl:4b` |
|---|---:|---:|
| `supplier_tax_id` | 7/10 | 10/10 |
| `invoice_number` | 10/10 | 10/10 |
| `invoice_date` | 10/10 | 10/10 |
| `currency` | 10/10 | 10/10 |
| `net` | 9/10 | 9/10 |
| `vat_amount` | 9/10 | 9/10 |
| `total` | 10/10 | 9/10 |
| `po_number` | 10/10 | 10/10 |
| `iban` | 9/10 | 6/10 |

## Per-Invoice Breakdown

### `qwen3.5:4b`

| Doc ID | Lang | Fault | Schema | Fields | Lines | Reader B | Latency | Missed Fields |
|---|---|---|---|---:|---|---|---|---|
| `dev_0003_en` | EN | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 24.21s | — |
| `dev_0011_en` | EN | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 25.08s | — |
| `dev_0021_en` | EN | `CLEAN` | OK | 8/9 | OK | 8/9 ⚠️ | 21.47s | iban |
| `dev_0079_en` | EN | `PROMPT_INJECTION` | OK | 9/9 | OK | 9/9 ✅ | 25.12s | — |
| `dev_0095_en` | EN | `DEGRADED_SCAN` | OK | 9/9 | OK | 8/9 ⚠️ | 29.2s | — |
| `dev_0006_ar` | AR | `CLEAN` | OK | 8/9 | OK | 8/9 ⚠️ | 26.5s | supplier_tax_id |
| `dev_0008_ar` | AR | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 24.86s | — |
| `dev_0074_ar` | AR | `BANK_CHANGED` | OK | 9/9 | OK | 8/9 ⚠️ | 25.88s | — |
| `dev_0100_ar` | AR | `VAT_RATE` | OK | 6/9 | OK | 5/9 ⚠️ | 26.82s | supplier_tax_id, net, vat_amount |
| `dev_0124_ar` | AR | `PROMPT_INJECTION` | OK | 8/9 | OK | 6/9 ⚠️ | 20.98s | supplier_tax_id |

### `qwen3-vl:4b`

| Doc ID | Lang | Fault | Schema | Fields | Lines | Reader B | Latency | Missed Fields |
|---|---|---|---|---:|---|---|---|---|
| `dev_0003_en` | EN | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 6.29s | — |
| `dev_0011_en` | EN | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 6.91s | — |
| `dev_0021_en` | EN | `CLEAN` | OK | 8/9 | OK | 8/9 ⚠️ | 6.14s | iban |
| `dev_0079_en` | EN | `PROMPT_INJECTION` | OK | 9/9 | MISS | 9/9 ✅ | 6.87s | — |
| `dev_0095_en` | EN | `DEGRADED_SCAN` | OK | 8/9 | OK | 8/9 ⚠️ | 8.4s | iban |
| `dev_0006_ar` | AR | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 8.44s | — |
| `dev_0008_ar` | AR | `CLEAN` | OK | 9/9 | OK | 9/9 ✅ | 8.65s | — |
| `dev_0074_ar` | AR | `BANK_CHANGED` | OK | 8/9 | OK | 8/9 ⚠️ | 7.92s | iban |
| `dev_0100_ar` | AR | `VAT_RATE` | OK | 6/9 | MISS | 6/9 ⚠️ | 7.03s | net, vat_amount, total |
| `dev_0124_ar` | AR | `PROMPT_INJECTION` | OK | 8/9 | OK | 7/9 ⚠️ | 6.39s | iban |

## Selection Rationale

`qwen3.5:4b` is locked as VeriLedger's default `READER_A_MODEL` for Phase 3 evaluation (Setups A, B, and C) based on the priority hierarchy: (1) 9-field exact accuracy (with Arabic tie-break), (2) dual-reader agreement with Tesseract, (3) strict JSON schema reliability, (4) line-item accuracy, and (5) steady-state latency and RTX 5070 8 GB VRAM headroom.
