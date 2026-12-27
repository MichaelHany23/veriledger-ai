# Week 1 Spikes 3 & 4: `Qwen3-VL-2B` QLoRA Fit & Adapter Reload (RTX 5070 8 GB, WSL2)

## Hardware & Environment
- **GPU:** NVIDIA GeForce RTX 5070 Laptop GPU (`8,151 MiB` VRAM) exposed inside WSL2 Ubuntu
- **Stack:** `veriledger-ft` conda env — Python 3.12, `torch 2.11.0+cu128`, `transformers 5.27.1`, `peft 0.22.0`, `bitsandbytes 0.51.0`
- **Model:** `Qwen/Qwen3-VL-2B-Instruct` loaded in 4-bit NF4 (`bfloat16` compute, double quantization, gradient checkpointing, `use_kernels=False`)
- **LoRA Config:** `r=8`, `lora_alpha=16`, `q_proj/k_proj/v_proj/o_proj` (`3,211,264` trainable params = `0.1507%` of `2.13B`)

## Measured Results

| Spike | Task | Time | Peak VRAM Allocated | Peak VRAM Reserved | Fits 8 GB? |
|---|---|---:|---:|---:|:---:|
| **Spike 3** | 1-step QLoRA train + save adapter | `5.67s` step (`19.2s` w/ load) | `4,100 MiB` | `4,574 MiB` / `8,151 MiB` | **YES (+3.5 GB headroom)** |
| **Spike 4** | Clean reload base + LoRA adapter + inference | `9.7s` load, `47.9s` gen | `1,680 MiB` | `1,694 MiB` / `8,151 MiB` | **YES (+6.4 GB headroom)** |

## Key Engineering Takeaways
1. **Blackwell (`sm_120`) works cleanly** with `torch 2.11.0+cu128` in WSL2.
2. **Disable external Triton/Liger kernels (`use_kernels=False`)** in `from_pretrained` unless `gcc` is installed in WSL2; native PyTorch CUDA kernels run cleanly with zero compiler setup.
3. **Why both Dual-Reader + Week 5 Fine-Tuning matter:** On the Arabic invoice test image (`ar_01_eg_clean.png`), the un-tuned 2B model nailed 8/10 JSON fields (`tax_id`, `invoice_number`, `invoice_date`, `po_number`, `currency`, `net`, `vat_amount`, `total`), but dropped a single `0` inside the 29-character IBAN and misread the Arabic supplier name (`دروما`). Reader B (Tesseract) + deterministic rules immediately catch the IBAN discrepancy, and Week 5 QLoRA fine-tuning has a clear, concrete baseline to improve upon.
