#!/usr/bin/env python3
"""5-fold CV LoRA sequence classifier (class-weighted CE + ordinal MSE) per dimension.

Trains on the 257 non-test calls in --split-csv (merging `train` and `val`), tunes
ordinal thresholds (t1, t2) on the 257 out-of-fold probabilities to maximize
Krippendorff's alpha, and ensembles all 5 fold models on the held-out `test` (n=80).
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from sklearn.model_selection import StratifiedKFold
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig, get_cosine_schedule_with_warmup

from .agreement import kalpha
from .infer_gemma import _resolve_text_col
from .prompts import PROMPT_VERSIONS, build_perdim_messages
from .schema import SCORE_DIMS, normalize_gold_frame


def _seed_all(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


def _get_backbone(model: Any) -> Any:
    """Return the transformer decoder/text backbone without the 262k LM head."""
    if hasattr(model, "model") and hasattr(model.model, "language_model"):
        return model.model.language_model
    if hasattr(model, "language_model"):
        return model.language_model
    if hasattr(model, "model"):
        return model.model
    return model


def _hidden_size(model: Any) -> int:
    cfg = model.config
    if hasattr(cfg, "text_config") and hasattr(cfg.text_config, "hidden_size"):
        return int(cfg.text_config.hidden_size)
    return int(cfg.hidden_size)


def _encode_prompt(tokenizer: Any, row: pd.Series, text_col: str, dim: str, prompt_version: str, max_length: int) -> torch.Tensor:
    n_sent = row.get("n_AI_sentences")
    sent_text = str(row[text_col] or "")
    if pd.notna(n_sent):
        sent_text = f"[n_AI_sentences: {int(n_sent)}]\n{sent_text}"
    msgs = build_perdim_messages(
        dim=dim,
        uid=str(row["uid"]),
        executive=str(row.get("executive", "") or ""),
        company=str(row.get("company", "") or row.get("call_title", "") or ""),
        call_date=str(row.get("call_date", "") or ""),
        sentences=sent_text,
        prompt_version=prompt_version,
    )
    prompt_text = tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
    ids = tokenizer(prompt_text, add_special_tokens=False, truncation=True, max_length=max_length)["input_ids"]
    return torch.tensor(ids, dtype=torch.long)


def _forward_logits(backbone: Any, head: nn.Linear, input_ids: torch.Tensor) -> torch.Tensor:
    out = backbone(input_ids=input_ids, use_cache=False)
    last_h = out.last_hidden_state[:, -1, :]  # [B, H]
    return head(last_h.to(head.weight.dtype))  # [B, 3]


def _predict_probs(backbone: Any, head: nn.Linear, items: list[torch.Tensor], device: torch.device) -> np.ndarray:
    backbone.eval()
    head.eval()
    probs = []
    with torch.no_grad():
        for ids in items:
            logits = _forward_logits(backbone, head, ids.unsqueeze(0).to(device))
            p = F.softmax(logits.float(), dim=-1).squeeze(0).cpu().numpy()
            probs.append(p)
    return np.asarray(probs, dtype=np.float64)


def _alpha_ord(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    return float(kalpha(y_true, y_pred, "ordinal", [0, 1, 2]))


def _tune_thresholds(probs: np.ndarray, y_true: np.ndarray) -> tuple[float, float, float]:
    """Grid-search ordinal thresholds (t1, t2) on expected score E[y] to maximize alpha."""
    exp_scores = probs[:, 1] + 2.0 * probs[:, 2]
    best_a = -1.0
    best_t = (0.5, 1.5)
    for t1 in np.linspace(0.25, 0.95, 29):
        for t2 in np.linspace(max(t1 + 0.25, 1.05), 1.75, 29):
            pred = np.where(exp_scores < t1, 0, np.where(exp_scores < t2, 1, 2))
            a = _alpha_ord(y_true, pred)
            if a > best_a:
                best_a = a
                best_t = (float(t1), float(t2))
    return best_t[0], best_t[1], best_a


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dim", required=True, choices=list(SCORE_DIMS))
    ap.add_argument("--csv", type=Path, default=Path("data/coding_n337.csv"))
    ap.add_argument("--split-csv", type=Path, default=Path("data/split_n337_ft80.csv"))
    ap.add_argument("--model-id", default="google/gemma-4-12B-it")
    ap.add_argument("--prompt-version", choices=list(PROMPT_VERSIONS), default="v5")
    ap.add_argument("--load-in-4bit", action="store_true")
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=1.5e-4)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--lora-r", type=int, default=16)
    ap.add_argument("--lora-alpha", type=int, default=32)
    ap.add_argument("--class-power", type=float, default=0.75)
    ap.add_argument("--max-length", type=int, default=4096)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--tag", required=True)
    args = ap.parse_args()

    _seed_all(args.seed)
    df = normalize_gold_frame(pd.read_csv(args.csv))
    sp = pd.read_csv(args.split_csv)[["uid", "split"]]
    df = df.merge(sp, on="uid", how="inner")
    text_col = _resolve_text_col(list(df.columns))

    pool_df = df[df["split"] != "test"].reset_index(drop=True)
    test_df = df[df["split"] == "test"].reset_index(drop=True)
    y_pool = pool_df[args.dim].astype(int).to_numpy()
    y_test = test_df[args.dim].astype(int).to_numpy()
    print(f"[info] dim={args.dim} model={args.model_id} prompt={args.prompt_version} pool={len(pool_df)} test={len(test_df)} dist={np.bincount(y_pool, minlength=3).tolist()}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model_id)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token_id = tokenizer.eos_token_id

    pool_items = [_encode_prompt(tokenizer, r, text_col, args.dim, args.prompt_version, args.max_length) for _, r in pool_df.iterrows()]
    test_items = [_encode_prompt(tokenizer, r, text_col, args.dim, args.prompt_version, args.max_length) for _, r in test_df.iterrows()]

    bnb_cfg = None
    if args.load_in_4bit:
        bnb_cfg = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)

    skf = StratifiedKFold(n_splits=args.folds, shuffle=True, random_state=args.seed)
    oof_probs = np.zeros((len(pool_df), 3), dtype=np.float64)
    test_probs_folds = np.zeros((args.folds, len(test_df), 3), dtype=np.float64)

    for fold, (tr_idx, va_idx) in enumerate(skf.split(np.zeros(len(pool_df)), y_pool), start=1):
        print(f"\n=== Fold {fold}/{args.folds} (train={len(tr_idx)}, val={len(va_idx)}) ===", flush=True)
        _seed_all(args.seed + fold)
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

        backbone = _get_backbone(model)
        proj_names = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
        target_modules = [
            name for name, mod in backbone.named_modules()
            if isinstance(mod, torch.nn.Linear) and "vision" not in name and any(p in name.split(".") for p in proj_names)
        ]
        lora_cfg = LoraConfig(r=args.lora_r, lora_alpha=args.lora_alpha, lora_dropout=0.05, bias="none", target_modules=target_modules)
        backbone = get_peft_model(backbone, lora_cfg)
        if fold == 1:
            backbone.print_trainable_parameters()

        device = next(backbone.parameters()).device
        head = nn.Linear(_hidden_size(model), 3, dtype=torch.float32).to(device)

        # Class weights: inverse frequency^class_power on training fold
        counts = np.bincount(y_pool[tr_idx], minlength=3).astype(np.float32)
        weights = 1.0 / np.power(np.maximum(counts, 1.0), args.class_power)
        weights = weights / weights.mean()
        ce_fn = nn.CrossEntropyLoss(weight=torch.tensor(weights, dtype=torch.float32, device=device))

        params = [p for p in backbone.parameters() if p.requires_grad] + list(head.parameters())
        optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
        steps_per_epoch = math.ceil(len(tr_idx) / args.grad_accum)
        total_steps = steps_per_epoch * args.epochs
        scheduler = get_cosine_schedule_with_warmup(optimizer, num_warmup_steps=max(1, total_steps // 10), num_training_steps=total_steps)

        best_val_a = -1.0
        best_va_probs = None
        best_te_probs = None

        for epoch in range(1, args.epochs + 1):
            backbone.train()
            head.train()
            order = list(tr_idx)
            random.shuffle(order)
            optimizer.zero_grad()
            running = 0.0
            for i, idx in enumerate(order, start=1):
                ids = pool_items[idx].unsqueeze(0).to(device)
                y_t = torch.tensor([int(y_pool[idx])], dtype=torch.long, device=device)
                logits = _forward_logits(backbone, head, ids)
                ce = ce_fn(logits, y_t)
                probs = F.softmax(logits, dim=-1)
                exp_s = probs[:, 1] + 2.0 * probs[:, 2]
                mse = F.smooth_l1_loss(exp_s, y_t.float())
                loss = (0.7 * ce + 0.3 * mse) / args.grad_accum
                loss.backward()
                running += float(loss.item()) * args.grad_accum
                if i % args.grad_accum == 0 or i == len(order):
                    torch.nn.utils.clip_grad_norm_(params, 1.0)
                    optimizer.step()
                    scheduler.step()
                    optimizer.zero_grad()

            va_p = _predict_probs(backbone, head, [pool_items[j] for j in va_idx], device)
            va_pred = va_p.argmax(axis=-1)
            va_a = _alpha_ord(y_pool[va_idx], va_pred)
            print(f"  [epoch {epoch}/{args.epochs}] train_loss={running/len(order):.4f} val_alpha={va_a:.3f}", flush=True)
            if va_a >= best_val_a:
                best_val_a = va_a
                best_va_probs = va_p
                best_te_probs = _predict_probs(backbone, head, test_items, device)

        oof_probs[va_idx] = best_va_probs
        test_probs_folds[fold - 1] = best_te_probs
        del model, backbone, head, optimizer
        torch.cuda.empty_cache()

    t1, t2, oof_a = _tune_thresholds(oof_probs, y_pool)
    raw_oof_a = _alpha_ord(y_pool, oof_probs.argmax(axis=-1))
    print(f"\n[OOF n={len(pool_df)}] argmax_alpha={raw_oof_a:.3f} tuned_alpha={oof_a:.3f} (t1={t1:.3f}, t2={t2:.3f})", flush=True)

    mean_te_probs = test_probs_folds.mean(axis=0)
    te_exp = mean_te_probs[:, 1] + 2.0 * mean_te_probs[:, 2]
    te_pred_tuned = np.where(te_exp < t1, 0, np.where(te_exp < t2, 1, 2))
    te_pred_argmax = mean_te_probs.argmax(axis=-1)
    print(f"[TEST n={len(test_df)}] argmax_alpha={_alpha_ord(y_test, te_pred_argmax):.3f} tuned_alpha={_alpha_ord(y_test, te_pred_tuned):.3f}", flush=True)

    out_dir = Path("outputs")
    out_dir.mkdir(exist_ok=True)
    out_df = test_df[["uid"]].copy()
    out_df[args.dim] = te_pred_tuned
    out_df[f"{args.dim}_argmax"] = te_pred_argmax
    out_df["p0"] = mean_te_probs[:, 0]
    out_df["p1"] = mean_te_probs[:, 1]
    out_df["p2"] = mean_te_probs[:, 2]
    out_csv = out_dir / f"preds_cls_{args.tag}.csv"
    out_df.to_csv(out_csv, index=False)

    oof_df = pool_df[["uid"]].copy()
    oof_exp = oof_probs[:, 1] + 2.0 * oof_probs[:, 2]
    oof_df[args.dim] = np.where(oof_exp < t1, 0, np.where(oof_exp < t2, 1, 2))
    oof_df["p0"], oof_df["p1"], oof_df["p2"] = oof_probs[:, 0], oof_probs[:, 1], oof_probs[:, 2]
    oof_df.to_csv(out_dir / f"oof_cls_{args.tag}.csv", index=False)
    print(f"[done] wrote {out_csv}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
