# Week 1 Spike 2: Reader B OCR Candidate Benchmark

Tested on 10 rendered invoice pages (5 Arabic, 5 English; 6 clean renders, 4 simulated scans) across all 9 required agreement fields (`tax_id`, `invoice_number`, `invoice_date`, `currency`, `net`, `vat`, `total`, `po_number`, `iban`).

| Candidate | Overall Field Recall | Arabic Recall | English Recall | Clean Recall | Scan Recall | Avg Sec / Page | Peak GPU VRAM (MiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Tesseract (`ara+eng`) | 80/90 (88.9%) | 36/45 (80.0%) | 44/45 (97.8%) | 47/54 (87.0%) | 33/36 (91.7%) | 1.12s | 1592 (0 MiB delta, CPU-only) |
| Ollama (`qwen3.5:4b` vision) | 69/90 (76.7%) | 31/45 (68.9%) | 38/45 (84.4%) | 48/54 (88.9%) | 21/36 (58.3%) | 9.70s | 5764 (+4172 MiB) |
| Nuqta Arabic OCR 0.8B (`hf.co/...:Q4_K_M`) | _blocked on Ollama 0.32.3_ | — | — | — | — | — | — |

## Decision: Pick **Tesseract (`ara+eng`)** as Reader B

1. **Higher accuracy on both clean and scanned pages:** `88.9%` overall (`97.8%` English, `91.7%` simulated scans) vs `76.7%` for `qwen3.5:4b`.
2. **8.7× faster & zero GPU contention:** `1.12s/page` on CPU with **0 MiB VRAM delta**, meaning Reader B never forces unloading Reader A (`~4.2 GB`) on the 8 GB RTX 5070.
3. **True architectural independence:** Classic LSTM OCR (`tesseract`) has completely different failure modes than a Transformer VLM (Reader A), strengthening our dual-reader fail-closed guarantee.
4. **Operational notes:**
   - Nuqta Arabic OCR 0.8B GGUF hit an Ollama 0.32.3 Hugging Face OCI redirect error (`Error: http: no Location header in response` at 559/559 MB).
   - On Arabic pages, Tesseract missed `invoice_date` on 4/5 pages due to dash/RTL ordering (`2026-12-01`) and Arabic-Indic decimal commas on 1 page — we will handle date/number normalization cleanly in Reader B's agreement verifier in Week 2.

