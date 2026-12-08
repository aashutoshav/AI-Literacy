#!/usr/bin/env python3
"""LoRA / QLoRA fine-tuning + held-out inference for Gemma 4 IT on AI-literacy coding.

Trains on `train` rows of --split-csv, selects the best checkpoint by `val` loss,
and runs greedy inference on `val` + `test` rows, writing predictions in the same
CSV/JSONL format as `src.infer_gemma` so `src.agreement` and `scripts/score_splits.py`
can score them directly.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from torch.utils.data import Dataset
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

from .infer_gemma import _extract_json, _resolve_text_col
from .prompts import PROMPT_VERSIONS, build_messages
from .schema import SCORE_DIMS, coerce_result, normalize_gold_frame


def _seed_all(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _target_json(row: pd.Series) -> str:
    payload = {
        "uid": str(row["uid"]),
        "scores": {d: int(row[d]) for d in SCORE_DIMS},
        "evidence": {d: [] for d in SCORE_DIMS},
        "notes": "Scores match the coding sheet.",
    }
    return json.dumps(payload, ensure_ascii=False)


class CodingDataset(Dataset):
    def __init__(self, items: list[dict[str, torch.Tensor]]) -> None:
        self.items = items

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, idx: int) -> dict[str, torch.Tensor]:
        return self.items[idx]


def _encode_example(
    tokenizer: Any,
    row: pd.Series,
    text_col: str,
    prompt_version: str,
    max_length: int,
) -> dict[str, torch.Tensor]:
    msgs = build_messages(
        uid=str(row["uid"]),
        executive=str(row.get("executive", "") or ""),
        company=str(row.get("company", "") or row.get("call_title", "") or ""),
        call_date=str(row.get("call_date", "") or ""),
        sentences=str(row[text_col] or ""),
        prompt_version=prompt_version,
    )
    prompt_text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    full_text = prompt_text + _target_json(row) + (tokenizer.eos_token or "")

    prompt_ids = tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
    target_ids = tokenizer(_target_json(row) + (tokenizer.eos_token or ""), add_special_tokens=False)["input_ids"]

    # Keep the entire target JSON intact; truncate prompt from the left if needed.
    max_prompt = max(128, max_length - len(target_ids))
    if len(prompt_ids) > max_prompt:
        prompt_ids = prompt_ids[:max_prompt]

    full_ids = prompt_ids + target_ids
    labels = [-100] * len(prompt_ids) + target_ids
    return {
        "input_ids": torch.tensor(full_ids, dtype=torch.long),
        "attention_mask": torch.ones(len(full_ids), dtype=torch.long),
        "labels": torch.tensor(labels, dtype=torch.long),
    }


def _eval_loss(model: Any, dataset: CodingDataset, device: torch.device) -> float:
    model.eval()
    total = 0.0
    with torch.no_grad():
        for item in dataset:
            batch = {k: v.unsqueeze(0).to(device) for k, v in item.items()}
            out = model(**batch)
            total += float(out.loss.item())
    return total / max(1, len(dataset))


def _generate_one(model: Any, tokenizer: Any, row: pd.Series, text_col: str, prompt_version: str, max_new_tokens: int) -> dict[str, Any]:
    msgs = build_messages(
        uid=str(row["uid"]),
        executive=str(row.get("executive", "") or ""),
        company=str(row.get("company", "") or row.get("call_title", "") or ""),
        call_date=str(row.get("call_date", "") or ""),
        sentences=str(row[text_col] or ""),
        prompt_version=prompt_version,
    )
    prompt_text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    inputs = tokenizer(prompt_text, return_tensors="pt").to(model.device)
    with torch.no_grad():
        gen_ids = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            pad_token_id=tokenizer.eos_token_id,
        )
    new_tokens = gen_ids[0][inputs["input_ids"].shape[1]:]
    raw = tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
    try:
        parsed = _extract_json(raw)
        return coerce_result(parsed, str(row["uid"]))
    except Exception as e:
        return coerce_result({"uid": str(row["uid"]), "notes": f"parse_error: {e} | {raw[:120]}"}, str(row["uid"]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=Path("data/coding_n337.csv"))
    ap.add_argument("--split-csv", type=Path, default=Path("data/split_n337_ft80.csv"))
    ap.add_argument("--model-id", default="google/gemma-4-12B-it")
    ap.add_argument("--prompt-version", choices=list(PROMPT_VERSIONS), default="v7")
    ap.add_argument("--load-in-4bit", action="store_true")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lora-r", type=int, default=16)
    ap.add_argument("--lora-alpha", type=int, default=32)
    ap.add_argument("--max-length", type=int, default=4096)
    ap.add_argument("--max-new-tokens", type=int, default=512)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()

    _seed_all(args.seed)
    df = normalize_gold_frame(pd.read_csv(args.csv))
    sp = pd.read_csv(args.split_csv)[["uid", "split"]]
    df = df.merge(sp, on="uid", how="inner")
    text_col = _resolve_text_col(list(df.columns))

    train_df = df[df["split"] == "train"].reset_index(drop=True)
    val_df = df[df["split"] == "val"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)
    print(f"[info] model={args.model_id} 4bit={args.load_in_4bit} prompt={args.prompt_version} train={len(train_df)} val={len(val_df)} test={len(test_df)}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model_id)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token_id = tokenizer.eos_token_id

    bnb_cfg = None
    if args.load_in_4bit:
        bnb_cfg = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type="nf4",
            bnb_4bit_compute_dtype=torch.bfloat16,
            bnb_4bit_use_double_quant=True,
        )

    model = AutoModelForCausalLM.from_pretrained(
        args.model_id,
        torch_dtype=torch.bfloat16,
        device_map="auto",
        quantization_config=bnb_cfg,
    )
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    if args.load_in_4bit:
        model = prepare_model_for_kbit_training(model)

    # Gemma 4 wraps some projections in Gemma4ClippableLinear(.linear); pick actual nn.Linear leaves in language_model.
    proj_names = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
    target_modules = [
        name for name, mod in model.named_modules()
        if isinstance(mod, torch.nn.Linear)
        and "vision" not in name
        and any(p in name.split(".") for p in proj_names)
    ]
    if not target_modules:
        target_modules = list(proj_names)
    print(f"[info] matched {len(target_modules)} LoRA target linear layers (e.g. {target_modules[:3]})", flush=True)

    lora_cfg = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=target_modules,
    )
    model = get_peft_model(model, lora_cfg)
    model.print_trainable_parameters()

    train_ds = CodingDataset([_encode_example(tokenizer, r, text_col, args.prompt_version, args.max_length) for _, r in train_df.iterrows()])
    val_ds = CodingDataset([_encode_example(tokenizer, r, text_col, args.prompt_version, args.max_length) for _, r in val_df.iterrows()])

    device = model.device
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    total_steps = math.ceil(len(train_ds) / args.grad_accum) * args.epochs
    step = 0
    best_val = float("inf")
    adapter_dir = Path("outputs") / "adapters" / args.tag
    adapter_dir.mkdir(parents=True, exist_ok=True)

    for epoch in range(1, args.epochs + 1):
        model.train()
        order = list(range(len(train_ds)))
        random.shuffle(order)
        optimizer.zero_grad()
        running_loss = 0.0
        for i, idx in enumerate(order, start=1):
            item = train_ds[idx]
            batch = {k: v.unsqueeze(0).to(device) for k, v in item.items()}
            raw_loss = model(**batch).loss
            if torch.isnan(raw_loss) or torch.isinf(raw_loss):
                continue
            loss = raw_loss / args.grad_accum
            loss.backward()
            running_loss += float(raw_loss.item())
            if i % args.grad_accum == 0 or i == len(order):
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                optimizer.zero_grad()
                step += 1
        val_loss = _eval_loss(model, val_ds, device)
        print(f"[epoch {epoch}/{args.epochs}] step={step}/{total_steps} train_loss={running_loss/len(order):.4f} val_loss={val_loss:.4f}", flush=True)
        if val_loss < best_val:
            best_val = val_loss
            model.save_pretrained(adapter_dir)
            print(f"  -> saved best adapter (val_loss={best_val:.4f}) to {adapter_dir}", flush=True)

    # Reload best adapter weights from adapter_dir for inference
    from peft import set_peft_model_state_dict
    from safetensors.torch import load_file
    sf = adapter_dir / "adapter_model.safetensors"
    if sf.exists():
        set_peft_model_state_dict(model, load_file(str(sf)))

    model.eval()
    model.config.use_cache = True
    eval_df = pd.concat([val_df, test_df], ignore_index=True)
    rows_out = []
    jsonl_path = Path("outputs") / f"preds_lora_{args.tag}.jsonl"
    csv_path = Path("outputs") / f"preds_lora_{args.tag}.csv"
    with jsonl_path.open("w") as jf:
        for _, r in eval_df.iterrows():
            res = _generate_one(model, tokenizer, r, text_col, args.prompt_version, args.max_new_tokens)
            jf.write(json.dumps(res, ensure_ascii=False) + "\n")
            rows_out.append({
                "uid": res["uid"],
                **res["scores"],
                "notes": res.get("notes", ""),
            })
    pd.DataFrame(rows_out).to_csv(csv_path, index=False)
    print(f"[done] wrote {csv_path} and {jsonl_path} (n={len(rows_out)})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
