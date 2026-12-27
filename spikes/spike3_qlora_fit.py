"""Week 1 Spike 3: Verify 1-step QLoRA fine-tune of Qwen3-VL-2B fits in 8 GB VRAM (WSL2).

Run inside WSL2 from the repository root:
    ~/miniconda3/envs/veriledger-ft/bin/python spikes/spike3_qlora_fit.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from PIL import Image
from transformers import (
    AutoProcessor,
    BitsAndBytesConfig,
    Qwen3VLForConditionalGeneration,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
MODEL_ID = "Qwen/Qwen3-VL-2B-Instruct"
SAMPLE_IMAGE = REPO_ROOT / "spikes" / "out" / "spike2" / "ar_01_eg_clean.png"
ADAPTER_OUT = REPO_ROOT / "spikes" / "out" / "spike3_adapter"
REPORT_OUT = REPO_ROOT / "evals" / "spike3_4_qlora_results.json"

TARGET_JSON = json.dumps(
    {
        "supplier_name": "شركة النيل للتوريدات الصناعية",
        "supplier_tax_id": "310-445-892",
        "invoice_number": "EG-2026-1001",
        "invoice_date": "2026-12-01",
        "po_number": "PO-EG-2026-0101",
        "iban": "EG380019000500000000263180002",
        "currency": "EGP",
        "net": "10000.00",
        "vat_rate": "0.14",
        "vat_amount": "1400.00",
        "total": "11400.00",
    },
    ensure_ascii=False,
)


def main() -> int:
    assert torch.cuda.is_available(), "CUDA GPU is required for QLoRA spike."
    device_name = torch.cuda.get_device_name(0)
    total_vram_mib = torch.cuda.get_device_properties(0).total_memory / (1024**2)
    print(f"GPU: {device_name} ({total_vram_mib:.0f} MiB)")

    assert SAMPLE_IMAGE.exists(), f"Missing sample invoice image at {SAMPLE_IMAGE}"
    img = Image.open(SAMPLE_IMAGE).convert("RGB")
    # Cap resolution to keep vision token count bounded within 8 GB VRAM.
    img.thumbnail((896, 896))

    t0 = time.perf_counter()
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    print(f"Loading {MODEL_ID} in 4-bit NF4...")
    processor = AutoProcessor.from_pretrained(MODEL_ID)
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        MODEL_ID,
        quantization_config=bnb_config,
        device_map="auto",
        dtype=torch.bfloat16,
        use_kernels=False,
    )
    model.config.use_cache = False
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)

    lora_config = LoraConfig(
        r=8,
        lora_alpha=16,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": img},
                {"type": "text", "text": "Extract the invoice fields as strict JSON."},
            ],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": TARGET_JSON}],
        },
    ]

    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
    inputs = processor(text=[text], images=[img], return_tensors="pt").to("cuda")
    inputs["labels"] = inputs["input_ids"].clone()

    torch.cuda.reset_peak_memory_stats()
    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=2e-4,
    )

    print("Running 1 QLoRA training step (forward + backward + optimizer.step)...")
    t_step = time.perf_counter()
    model.train()
    outputs = model(**inputs)
    loss = outputs.loss
    loss.backward()
    optimizer.step()
    optimizer.zero_grad(set_to_none=True)
    torch.cuda.synchronize()
    step_sec = time.perf_counter() - t_step

    peak_alloc_mib = torch.cuda.max_memory_allocated() / (1024**2)
    peak_reserved_mib = torch.cuda.max_memory_reserved() / (1024**2)

    ADAPTER_OUT.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(ADAPTER_OUT)
    processor.save_pretrained(ADAPTER_OUT)

    total_sec = time.perf_counter() - t0
    print(f"Step loss:          {loss.item():.4f}")
    print(f"Step time:          {step_sec:.2f}s (total with load: {total_sec:.1f}s)")
    print(f"Peak VRAM alloc:    {peak_alloc_mib:.0f} MiB / {total_vram_mib:.0f} MiB")
    print(f"Peak VRAM reserved: {peak_reserved_mib:.0f} MiB / {total_vram_mib:.0f} MiB")
    print(f"Adapter saved to:   {ADAPTER_OUT}")

    report = {
        "spike3_train": {
            "model_id": MODEL_ID,
            "gpu": device_name,
            "total_vram_mib": round(total_vram_mib, 1),
            "loss": round(loss.item(), 4),
            "step_sec": round(step_sec, 2),
            "peak_allocated_mib": round(peak_alloc_mib, 1),
            "peak_reserved_mib": round(peak_reserved_mib, 1),
            "fits_8gb": peak_reserved_mib < total_vram_mib,
            "adapter_path": str(ADAPTER_OUT),
        }
    }
    REPORT_OUT.parent.mkdir(parents=True, exist_ok=True)
    REPORT_OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
