"""Phase 5 — Task 5.2: QLoRA fine-tune Qwen3-VL-2B-Instruct on 1,900 Arabic scanned invoices.

Runs inside WSL2 (veriledger-ft conda env) on RTX 5070 8 GB VRAM.
Computes cross-entropy loss ONLY on the assistant JSON target tokens (all prompt and
vision tokens are masked with -100).

Usage:
    /home/micha/miniconda3/envs/veriledger-ft/bin/python finetune/train_arabic_qlora.py \
        --epochs 1 --grad-accum 8 --lr 2e-4
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path
from typing import Any

import bitsandbytes as bnb
import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from PIL import Image
from transformers import (
    AutoProcessor,
    BitsAndBytesConfig,
    Qwen3VLForConditionalGeneration,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from finetune.prompts import ARABIC_SCAN_PROMPT

MODEL_ID = "Qwen/Qwen3-VL-2B-Instruct"
DEFAULT_MANIFEST = REPO_ROOT / "data" / "finetune" / "arabic_train" / "train_manifest.jsonl"
DEFAULT_OUT_DIR = REPO_ROOT / "adapters" / "qwen3vl2b_arabic_v1"
DEFAULT_METRICS = REPO_ROOT / "evals" / "phase5_qlora_train_metrics.json"


def build_masked_inputs(
    processor: Any,
    image_path: Path,
    target_obj: dict[str, Any],
) -> tuple[dict[str, torch.Tensor], int, int]:
    """Tokenize image + prompt + JSON target and mask all non-assistant tokens with -100."""
    img = Image.open(image_path).convert("RGB")
    img.thumbnail((896, 896))
    target_str = json.dumps(target_obj, ensure_ascii=False)

    user_only = [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": img},
                {"type": "text", "text": ARABIC_SCAN_PROMPT},
            ],
        }
    ]
    full_messages = user_only + [
        {
            "role": "assistant",
            "content": [{"type": "text", "text": target_str}],
        }
    ]

    prompt_text = processor.apply_chat_template(
        user_only, tokenize=False, add_generation_prompt=True
    )
    full_text = processor.apply_chat_template(
        full_messages, tokenize=False, add_generation_prompt=False
    )

    prompt_inputs = processor(text=[prompt_text], images=[img], return_tensors="pt")
    full_inputs = processor(text=[full_text], images=[img], return_tensors="pt")

    prompt_len = int(prompt_inputs["input_ids"].shape[1])
    total_len = int(full_inputs["input_ids"].shape[1])
    assert total_len > prompt_len, f"Expected full_len > prompt_len ({total_len} <= {prompt_len})"

    labels = full_inputs["input_ids"].clone()
    labels[:, :prompt_len] = -100
    full_inputs["labels"] = labels
    return {k: v.to("cuda") for k, v in full_inputs.items()}, prompt_len, total_len - prompt_len


@torch.inference_mode()
def evaluate_val_loss(
    model: Any,
    processor: Any,
    val_records: list[dict[str, Any]],
) -> float:
    model.eval()
    losses: list[float] = []
    for rec in val_records:
        inputs, _, _ = build_masked_inputs(
            processor, REPO_ROOT / rec["image_path"], rec["target"]
        )
        with torch.amp.autocast("cuda", dtype=torch.bfloat16):
            out = model(**inputs)
        losses.append(float(out.loss.item()))
        del inputs, out
    torch.cuda.empty_cache()
    model.train()
    return sum(losses) / max(len(losses), 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="QLoRA fine-tune Qwen3-VL-2B on Arabic scans.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--metrics-out", type=Path, default=DEFAULT_METRICS)
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--grad-accum", type=int, default=8)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--lora-r", type=int, default=8)
    parser.add_argument("--lora-alpha", type=int, default=16)
    parser.add_argument("--seed", type=int, default=5050)
    parser.add_argument("--max-train", type=int, default=0, help="Optional cap for smoke testing.")
    args = parser.parse_args()

    assert torch.cuda.is_available(), "CUDA GPU is required for QLoRA fine-tuning."
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)

    device_name = torch.cuda.get_device_name(0)
    total_vram_mib = torch.cuda.get_device_properties(0).total_memory / (1024**2)
    print(f"GPU: {device_name} ({total_vram_mib:.0f} MiB)", flush=True)

    manifest_path = args.manifest if args.manifest.is_absolute() else REPO_ROOT / args.manifest
    all_records = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    train_records = [r for r in all_records if r["split"] == "train"]
    val_records = [r for r in all_records if r["split"] == "val"]
    if args.max_train > 0:
        train_records = train_records[: args.max_train]
        val_records = val_records[: min(20, len(val_records))]

    layouts = sorted({r["layout"] for r in all_records})
    assert all(ly.startswith("DEV_") for ly in layouts), f"Test layout leakage: {layouts}"
    print(
        f"Dataset: train={len(train_records)}, val={len(val_records)}, layouts={layouts}",
        flush=True,
    )

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    t0 = time.perf_counter()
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

    target_modules = ["q_proj", "k_proj", "v_proj", "o_proj"]
    lora_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=target_modules,
    )
    model = get_peft_model(model, lora_config)
    model.config.use_cache = False
    model.print_trainable_parameters()

    # Verify prompt-token masking alignment on sample 0 before training
    sample_inputs, p_len, t_len = build_masked_inputs(
        processor, REPO_ROOT / train_records[0]["image_path"], train_records[0]["target"]
    )
    unmasked_ids = sample_inputs["labels"][0][sample_inputs["labels"][0] != -100]
    decoded_target = processor.decode(unmasked_ids, skip_special_tokens=False)
    assert decoded_target.lstrip().startswith("{"), (
        f"Mask alignment error! First unmasked text: {decoded_target[:80]!r}"
    )
    print(
        f"Mask verified: prompt_tokens={p_len}, target_tokens={t_len}, "
        f"preview={decoded_target[:60]!r}",
        flush=True,
    )
    del sample_inputs

    torch.cuda.reset_peak_memory_stats()
    val_loss_before = evaluate_val_loss(model, processor, val_records)
    print(f"Initial val loss (epoch 0): {val_loss_before:.4f}", flush=True)

    total_samples = len(train_records) * args.epochs
    total_opt_steps = max(1, math.ceil(total_samples / args.grad_accum))
    warmup_steps = max(1, int(0.05 * total_opt_steps))

    optimizer = bnb.optim.PagedAdamW8bit(
        [p for p in model.parameters() if p.requires_grad],
        lr=args.lr,
        weight_decay=0.01,
    )

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return float(step + 1) / float(warmup_steps)
        progress = (step - warmup_steps) / max(1, total_opt_steps - warmup_steps)
        return max(0.05, 0.5 * (1.0 + math.cos(math.pi * progress)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)

    model.train()
    optimizer.zero_grad(set_to_none=True)
    opt_step = 0
    seen = 0
    window_losses: list[float] = []
    loss_history: list[dict[str, Any]] = []
    t_train = time.perf_counter()

    for epoch in range(1, args.epochs + 1):
        order = list(train_records)
        rng.shuffle(order)
        for idx, rec in enumerate(order, start=1):
            inputs, _, _ = build_masked_inputs(
                processor, REPO_ROOT / rec["image_path"], rec["target"]
            )
            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                outputs = model(**inputs)
                raw_loss = float(outputs.loss.item())
                scaled_loss = outputs.loss / args.grad_accum
            scaled_loss.backward()
            del inputs, outputs, scaled_loss
            window_losses.append(raw_loss)
            seen += 1

            is_step = (seen % args.grad_accum == 0) or (idx == len(order))
            if is_step:
                torch.nn.utils.clip_grad_norm_(
                    [p for p in model.parameters() if p.requires_grad], max_norm=1.0
                )
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                opt_step += 1

            if seen % 25 == 0:
                torch.cuda.empty_cache()

            if seen % 500 == 0:
                ckpt_dir = args.out_dir if args.out_dir.is_absolute() else REPO_ROOT / args.out_dir
                ckpt_dir.mkdir(parents=True, exist_ok=True)
                model.save_pretrained(ckpt_dir)

            if seen % 100 == 0 or seen == total_samples:
                avg_loss = sum(window_losses) / len(window_losses)
                window_losses.clear()
                elapsed_min = (time.perf_counter() - t_train) / 60.0
                cur_lr = scheduler.get_last_lr()[0]
                peak_mib = torch.cuda.max_memory_reserved() / (1024**2)
                entry = {
                    "epoch": epoch,
                    "samples_seen": seen,
                    "opt_step": opt_step,
                    "train_loss": round(avg_loss, 4),
                    "lr": round(cur_lr, 7),
                    "elapsed_min": round(elapsed_min, 2),
                    "peak_vram_mib": round(peak_mib, 1),
                }
                loss_history.append(entry)
                print(
                    f"epoch={epoch} seen={seen}/{total_samples} step={opt_step}/{total_opt_steps} "
                    f"loss={avg_loss:.4f} lr={cur_lr:.2e} vram={peak_mib:.0f}MiB "
                    f"elapsed={elapsed_min:.1f}m",
                    flush=True,
                )

    val_loss_after = evaluate_val_loss(model, processor, val_records)
    train_min = (time.perf_counter() - t_train) / 60.0
    total_min = (time.perf_counter() - t0) / 60.0
    peak_alloc_mib = torch.cuda.max_memory_allocated() / (1024**2)
    peak_reserved_mib = torch.cuda.max_memory_reserved() / (1024**2)

    out_dir = args.out_dir if args.out_dir.is_absolute() else REPO_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(out_dir)
    processor.save_pretrained(out_dir)

    metrics = {
        "model_id": MODEL_ID,
        "gpu": device_name,
        "total_vram_mib": round(total_vram_mib, 1),
        "train_samples": len(train_records),
        "val_samples": len(val_records),
        "train_layouts": layouts,
        "epochs": args.epochs,
        "grad_accum": args.grad_accum,
        "lr": args.lr,
        "lora_r": args.lora_r,
        "lora_alpha": args.lora_alpha,
        "target_modules": target_modules,
        "opt_steps": opt_step,
        "val_loss_before": round(val_loss_before, 4),
        "val_loss_after": round(val_loss_after, 4),
        "peak_allocated_mib": round(peak_alloc_mib, 1),
        "peak_reserved_mib": round(peak_reserved_mib, 1),
        "train_minutes": round(train_min, 2),
        "total_minutes": round(total_min, 2),
        "adapter_dir": out_dir.relative_to(REPO_ROOT).as_posix(),
        "loss_history": loss_history,
    }
    metrics_out = (
        args.metrics_out if args.metrics_out.is_absolute() else REPO_ROOT / args.metrics_out
    )
    metrics_out.parent.mkdir(parents=True, exist_ok=True)
    metrics_out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    print(
        f"Training complete! val_loss: {val_loss_before:.4f} -> {val_loss_after:.4f} | "
        f"time={train_min:.1f}m | peak_vram={peak_reserved_mib:.0f}MiB | "
        f"adapter={out_dir.relative_to(REPO_ROOT).as_posix()}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
