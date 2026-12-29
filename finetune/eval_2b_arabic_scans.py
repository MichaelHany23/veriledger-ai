"""Evaluate Qwen3-VL-2B-Instruct (base or QLoRA adapter) on the 53 frozen Arabic scans.

Run inside WSL2 (veriledger-ft conda env):
    /home/micha/miniconda3/envs/veriledger-ft/bin/python finetune/eval_2b_arabic_scans.py \
        --out data/test/.eval_cache/setup_d_base2b_ar_scans.jsonl

    /home/micha/miniconda3/envs/veriledger-ft/bin/python finetune/eval_2b_arabic_scans.py \
        --adapter adapters/qwen3vl2b_arabic_v1 \
        --out data/test/.eval_cache/setup_d_ft2b_ar_scans.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import torch
from peft import PeftModel
from PIL import Image
from transformers import (
    AutoProcessor,
    BitsAndBytesConfig,
    Qwen3VLForConditionalGeneration,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from finetune.prompts import ARABIC_SCAN_PROMPT, parse_json_payload

MODEL_ID = "Qwen/Qwen3-VL-2B-Instruct"
DEFAULT_MANIFEST = REPO_ROOT / "data" / "test" / ".eval_cache" / "ar_scan_manifest.jsonl"


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate 2B model on 53 frozen Arabic scans.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--adapter", type=Path, default=None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--max-new-tokens", type=int, default=768)
    args = parser.parse_args()

    assert torch.cuda.is_available(), "CUDA GPU is required."
    device_name = torch.cuda.get_device_name(0)
    print(f"GPU: {device_name} | adapter={args.adapter}", flush=True)

    manifest_path = args.manifest if args.manifest.is_absolute() else REPO_ROOT / args.manifest
    out_path = args.out if args.out.is_absolute() else REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)

    records = [
        json.loads(line)
        for line in manifest_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    done_ids: set[str] = set()
    if out_path.exists():
        for line in out_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done_ids.add(json.loads(line)["id"])
    print(f"Loaded {len(records)} Arabic scans ({len(done_ids)} already cached).", flush=True)

    if len(done_ids) >= len(records):
        print("All records already cached; nothing to do.", flush=True)
        return 0

    bnb_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )

    t_load = time.perf_counter()
    processor = AutoProcessor.from_pretrained(MODEL_ID)
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        MODEL_ID,
        quantization_config=bnb_config,
        device_map="auto",
        dtype=torch.bfloat16,
        use_kernels=False,
    )
    if args.adapter is not None:
        adapter_path = args.adapter if args.adapter.is_absolute() else REPO_ROOT / args.adapter
        model = PeftModel.from_pretrained(model, str(adapter_path))
    model.eval()
    print(f"Model loaded in {time.perf_counter() - t_load:.1f}s.", flush=True)

    torch.cuda.reset_peak_memory_stats()
    parsed_ok = 0
    processed = 0

    with out_path.open("a", encoding="utf-8") as fh:
        for idx, rec in enumerate(records, start=1):
            if rec["id"] in done_ids:
                continue
            img_path = REPO_ROOT / rec["image_path"]
            img = Image.open(img_path).convert("RGB")
            img.thumbnail((896, 896))

            messages = [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "image": img},
                        {"type": "text", "text": ARABIC_SCAN_PROMPT},
                    ],
                }
            ]
            prompt_text = processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            inputs = processor(text=[prompt_text], images=[img], return_tensors="pt").to("cuda")
            prompt_len = inputs["input_ids"].shape[1]

            t0 = time.perf_counter()
            with torch.inference_mode():
                gen_ids = model.generate(
                    **inputs,
                    max_new_tokens=args.max_new_tokens,
                    do_sample=False,
                )
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - t0

            new_tokens = gen_ids[0, prompt_len:]
            raw_text = processor.decode(new_tokens, skip_special_tokens=True).strip()
            parsed: dict[str, Any] | None = parse_json_payload(raw_text)
            if parsed is not None:
                parsed_ok += 1
            processed += 1

            peak_mib = torch.cuda.max_memory_reserved() / (1024**2)
            row = {
                "id": rec["id"],
                "adapter": str(args.adapter) if args.adapter else None,
                "latency_sec": round(elapsed, 3),
                "peak_vram_mib": round(peak_mib, 1),
                "parse_ok": parsed is not None,
                "parsed": parsed,
                "raw_text": raw_text,
            }
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()

            if processed % 10 == 0 or idx == len(records):
                print(
                    f"[{idx}/{len(records)}] id={rec['id']} parse_ok={parsed is not None} "
                    f"lat={elapsed:.2f}s peak_vram={peak_mib:.0f}MiB "
                    f"(ok={parsed_ok}/{processed})",
                    flush=True,
                )

    print(
        f"Done: processed={processed}, parse_ok={parsed_ok}/{processed}, out={out_path}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
