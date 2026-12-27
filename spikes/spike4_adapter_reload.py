"""Week 1 Spike 4: Reload the trained QLoRA adapter for local Transformers inference.

Run inside WSL2 from the repository root (after spike3_qlora_fit.py):
    ~/miniconda3/envs/veriledger-ft/bin/python spikes/spike4_adapter_reload.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import torch
from peft import PeftModel
from PIL import Image
from transformers import (
    AutoProcessor,
    BitsAndBytesConfig,
    Qwen3VLForConditionalGeneration,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
MODEL_ID = "Qwen/Qwen3-VL-2B-Instruct"
SAMPLE_IMAGE = REPO_ROOT / "spikes" / "out" / "spike2" / "ar_01_eg_clean.png"
ADAPTER_DIR = REPO_ROOT / "spikes" / "out" / "spike3_adapter"
REPORT_OUT = REPO_ROOT / "evals" / "spike3_4_qlora_results.json"


def main() -> int:
    assert torch.cuda.is_available(), "CUDA GPU is required."
    assert ADAPTER_DIR.exists(), f"Adapter not found at {ADAPTER_DIR}; run spike3 first."

    img = Image.open(SAMPLE_IMAGE).convert("RGB")
    img.thumbnail((896, 896))

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    print(f"Reloading base model {MODEL_ID} + LoRA adapter from {ADAPTER_DIR}...")
    t0 = time.perf_counter()
    processor = AutoProcessor.from_pretrained(ADAPTER_DIR)
    base_model = Qwen3VLForConditionalGeneration.from_pretrained(
        MODEL_ID,
        quantization_config=bnb_config,
        device_map="auto",
        dtype=torch.bfloat16,
        use_kernels=False,
    )
    model = PeftModel.from_pretrained(base_model, ADAPTER_DIR)
    model.eval()
    load_sec = time.perf_counter() - t0

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": img},
                {
                    "type": "text",
                    "text": (
                        "Extract supplier_name, supplier_tax_id, invoice_number, invoice_date, "
                        "po_number, iban, currency, net, vat_amount, and total as JSON."
                    ),
                },
            ],
        }
    ]
    prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = processor(text=[prompt], images=[img], return_tensors="pt").to("cuda")

    torch.cuda.reset_peak_memory_stats()
    t_gen = time.perf_counter()
    with torch.inference_mode():
        out_ids = model.generate(**inputs, max_new_tokens=256, do_sample=False)
    torch.cuda.synchronize()
    gen_sec = time.perf_counter() - t_gen

    trimmed = out_ids[:, inputs["input_ids"].shape[1] :]
    decoded = processor.batch_decode(trimmed, skip_special_tokens=True)[0]
    peak_alloc_mib = torch.cuda.max_memory_allocated() / (1024**2)
    peak_reserved_mib = torch.cuda.max_memory_reserved() / (1024**2)

    print(f"Reload time:        {load_sec:.1f}s")
    print(f"Inference time:     {gen_sec:.2f}s")
    print(f"Peak VRAM alloc:    {peak_alloc_mib:.0f} MiB")
    print(f"Peak VRAM reserved: {peak_reserved_mib:.0f} MiB")
    print("Output preview:")
    print(decoded)

    report = {}
    if REPORT_OUT.exists():
        report = json.loads(REPORT_OUT.read_text(encoding="utf-8"))
    report["spike4_reload"] = {
        "load_sec": round(load_sec, 2),
        "inference_sec": round(gen_sec, 2),
        "peak_allocated_mib": round(peak_alloc_mib, 1),
        "peak_reserved_mib": round(peak_reserved_mib, 1),
        "output_preview": decoded[:600],
    }
    REPORT_OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
