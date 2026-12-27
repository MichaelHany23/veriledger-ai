# Week 1 Feasibility Spikes

1. `spike1_arabic_pdf.py` — Generate Arabic/English digital PDFs and verify `pdfplumber` + Arabic text repair order.
2. `spike2_ocr_benchmark.py` — Benchmark Reader B OCR candidates on 10 Arabic & English rendered pages (accuracy, latency, VRAM).
3. `spike3_qlora_fit.py` — Verify 1-step QLoRA fine-tune of `Qwen3-VL-2B` fits inside 8 GB VRAM (RTX 5070, WSL2).
4. `spike4_adapter_reload.py` — Reload trained adapter for local inference.
