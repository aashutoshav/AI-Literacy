# AI Literacy Coding — Results

## Latest: Gemma 4 12B-it LoRA + 5-fold Conceptual (`v8`) on expanded set (`data/coding_n337.csv`, held-out TEST, `n=80`)

Best overall pipeline on `data/coding_n337.csv` (`257 train+val / 80 held-out test` from `data/split_n337_ft80.csv`): **Gemma 4 12B-it LoRA** (`prompt v7`, `outputs/preds_lora_12b_v7_ft80.csv`) for Critical, Applied, and Governance, paired with the **5-fold CV `12B` LoRA ordinal classifier** (`prompt v8`, `outputs/preds_cls_conc_12b_v8_p85_5f.csv`) for Conceptual. Compared side by side with the Human vs Human benchmark (`n=42` overlapping cases):

| Dimension | Model linear κ | Human linear κ | Model quad κ | Human quad κ | Model α | Human α | Model exact | Human exact |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Conceptual *(v8 5-fold)* | .479 | .817 | .538 | .824 | .576 | .848 | 71.2% (57/80) | 90.5% (38/42) |
| Critical *(12B LoRA)* | **.699** | .700 | **.741** | .674 | **.775** | .711 | 82.5% (66/80) | 83.3% (35/42) |
| Applied *(12B LoRA)* | **.767** | .824 | **.810** | .806 | **.791** | .830 | 85.0% (68/80) | 90.5% (38/42) |
| Governance *(12B LoRA)* | .554 | .705 | .617 | .784 | .602 | .751 | 77.5% (62/80) | 81.0% (34/42) |
| Overall four-dimension average | **.682** | .738 | **.853** | .846 | **.852** | .858 | 38.8% (31/80) | 61.9% (26/42) |

Overall average (`n=80` TEST): ICC(A,1) = **.855** (Human benchmark: `.849`). Mean absolute difference = **0.147** points on the 0–2 scale (Human benchmark: `0.143`). *(Standalone `12B` LoRA without 5-fold Conceptual: Conceptual α = `.446`, Overall α = `.850`, ICC = `.861`, Joint = `35.0%`, MAD = `0.147`.)*

### Immediate second best: Gemma 4 12B-it LoRA vs Gemma 4 31B-it 4-bit QLoRA (held-out TEST, `n=80`)

Same `237 train / 20 val / 80 test` split (`data/split_n337_ft80.csv`, `prompt v7`; `outputs/preds_lora_31b_v7_ft80.csv` vs `outputs/preds_lora_12b_v7_ft80.csv`):

| Dimension | 12B LoRA linear κ | 31B QLoRA linear κ | 12B LoRA quad κ | 31B QLoRA quad κ | 12B LoRA α | 31B QLoRA α | 12B LoRA exact | 31B QLoRA exact |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Conceptual | **.360** | .268 | **.419** | .327 | **.446** | .344 | **66.2% (53/80)** | 62.5% (50/80) |
| Critical | **.699** | .537 | **.741** | .607 | **.775** | .622 | **82.5% (66/80)** | 72.5% (58/80) |
| Applied | **.767** | .662 | **.810** | .707 | **.791** | .712 | **85.0% (68/80)** | 80.0% (64/80) |
| Governance | **.554** | .527 | **.617** | .600 | **.602** | .589 | **77.5% (62/80)** | 75.0% (60/80) |
| Overall four-dimension average | **.677** | .599 | **.859** | .798 | **.850** | .799 | **35.0% (28/80)** | 30.0% (24/80) |

Overall average (31B QLoRA, `n=80` TEST): ICC(A,1) = `.800` (vs `.861` for 12B LoRA); Mean absolute difference = `0.175` (vs `0.147` for 12B LoRA).

### Best LoRA (`12B` LoRA, `n=80` TEST) vs Best non-LoRA (`31B v6` zero-shot, `n=168` TEST)

| Dimension | 12B LoRA linear κ | Non-LoRA (31B v6) linear κ | 12B LoRA α | Non-LoRA (31B v6) α | 12B LoRA exact | Non-LoRA (31B v6) exact |
|---|---:|---:|---:|---:|---:|---:|
| Conceptual | **.360** | .334 | .446 | **.452** | **66.2% (53/80)** | 50.0% (84/168) |
| Critical | **.699** | .551 | **.775** | .624 | **82.5% (66/80)** | 72.0% (121/168) |
| Applied | **.767** | .552 | **.791** | .621 | **85.0% (68/80)** | 69.6% (117/168) |
| Governance | .554 | **.589** | .602 | **.644** | 77.5% (62/80) | **78.6% (132/168)** |
| Overall four-dimension average | **.677** | .507 *(mean)* | **.850** | .780 | **35.0% (28/80)** | 16.1% (27/168) |

Overall average: `12B LoRA` ICC(A,1) = **.861** / MAD = **0.147** vs `31B v6` non-LoRA ICC(A,1) = `.776` / MAD = `0.228`. *(Earlier `v5` 31B zero-shot on `n=200` TEST `n=100` is below.)*

---

Best prompting-only method on the 200-call coding file compiled 2026-10-30 (`data/coding_n200.csv`): **Gemma 4 31B-it, prompt v5, zero-shot**. It scores the AI-related text from executive earnings calls 0–2 on **conceptual, critical, applied, governance**, and is compared with the human codes. Headline numbers are on the **held-out TEST half (100 calls)**, which was not used to write the prompt.

## Model vs human codes — TEST (held-out, n=100)

| Dimension | Linear weighted κ | Quadratic weighted κ | Ordinal Krippendorff's α | Exact agreement |
|---|---:|---:|---:|---:|
| Conceptual | .476 | .573 | .612 | 66.0% (66/100) |
| Critical | .444 | .507 | .491 | 79.0% (79/100) |
| Applied | .563 | .641 | .665 | 72.0% (72/100) |
| Governance | .470 | .513 | .497 | 89.0% (89/100) |
| Overall four-dimension average | .562 | .757 | .771 | 34.0% (34/100) |

Overall average: ICC(A,1) = **.759** (95% bootstrap CI .651–.837). Mean absolute difference between model and human codes = 0.180 points on the 0–2 scale.

## Model vs human codes — all 200 calls

| Dimension | Linear weighted κ | Quadratic weighted κ | Ordinal Krippendorff's α | Exact agreement |
|---|---:|---:|---:|---:|
| Conceptual | .462 | .551 | .564 | 66.5% (133/200) |
| Critical | .421 | .474 | .469 | 79.0% (158/200) |
| Applied | .601 | .675 | .691 | 74.0% (148/200) |
| Governance | .499 | .528 | .547 | 88.5% (177/200) |
| Overall four-dimension average | .553 | .749 | .756 | 35.0% (70/200) |

Overall average: ICC(A,1) = **.750** (95% bootstrap CI .678–.806). Mean absolute difference between model and human codes = 0.185 points on the 0–2 scale.

## Older 143-call file (`data/coding.csv`)

| Best method on this file | Overall-average α, all 143 | Overall-average α, TEST (73) |
|---|---:|---:|
| Gemma 4 12B-it, prompt v4, zero-shot | .711 | .663 |

Prompt v5 does not transfer to this file: the two coding rounds set different bars for a 2 on conceptual and applied (see [EXHAUSTIVE.md §10](EXHAUSTIVE.md)).

## Human benchmark

| Dimension | Linear weighted κ | Quadratic weighted κ | Ordinal Krippendorff's α | Exact agreement |
|---|---:|---:|---:|---:|
| Conceptual | .817 | .824 | .848 | 90.5% (38/42) |
| Critical | .700 | .674 | .711 | 83.3% (35/42) |
| Applied | .824 | .806 | .830 | 90.5% (38/42) |
| Governance | .705 | .784 | .751 | 81.0% (34/42) |
| Overall four-dimension average | .738 | .846 | .858 | 61.9% (26/42) |

Overall average: ICC(A,1) = **.849** (95% bootstrap CI .695–.942). Mean absolute difference between coders = 0.143 points on the 0–2 scale.

Note: this is human vs human on 42 cases; the model is scored against the human codes on different cases, so the comparison is indicative, not like-for-like.

## Side by side (model on TEST, n=100)

| Dimension | Model linear κ | Human linear κ | Model α | Human α | Model exact | Human exact |
|---|---:|---:|---:|---:|---:|---:|
| Conceptual | .476 | .817 | .612 | .848 | 66.0% | 90.5% |
| Critical | .444 | .700 | .491 | .711 | 79.0% | 83.3% |
| Applied | .563 | .824 | .665 | .830 | 72.0% | 90.5% |
| Governance | .470 | .705 | .497 | .751 | 89.0% | 81.0% |
| Overall four-dimension average | .562 | .738 | .771 | .858 | 34.0% | 61.9% |

## Methods

- **Model:** Google Gemma 4 instruction-tuned models (12B-it and 31B-it), prompting only, no fine-tuning.
- **Task:** score each call's AI-related sentences 0, 1 or 2 on four dimensions (conceptual, critical, applied, governance), returning JSON with verbatim evidence quotes.
- **Prompt versions:**
  - *Sheet-aligned:* the rubric written to follow the human coding sheet.
  - *v3:* broader governance (security, privacy, risk or oversight connected to AI); stricter critical; multi-area use counted as applied 2.
  - *v4:* v3 with the sheet-aligned applied rule.
  - *v5:* v4 revised from the DEV calls. It uses observed base rates and drops the "when unsure, assign 1" default. A 2 on conceptual or applied is given for specific AI content or uses developed over several statements. Supplying products for AI counts as applied 1. Critical 1 also covers AI-enabled threats and disruption risk.
- **Modes:**
  - *zero-shot:* rubric only;
  - *vote5:* 5 samples, majority per dimension;
  - *few-shot:* 10 worked examples;
  - *ensembles:* per-dimension majority across runs.
- **Evaluation:** each coding file is split into DEV and TEST (stratified, fixed seed). Prompt rules and examples come from DEV only, and TEST is the headline. Model scores are compared with the human codes using the measures below.

## Metrics key

- **Linear weighted κ:** chance-corrected agreement; off by 1 counts half as bad as off by 2. Primary measure.
- **Quadratic weighted κ:** same, but the penalty grows with the square of the distance.
- **Ordinal Krippendorff's α:** chance-corrected reliability for ordered scores.
- **Exact agreement:** share of cases with identical scores (k/n). On the overall row, all four dimensions must match.
- **Overall four-dimension average:** each case's mean of its four scores.
- **ICC(A,1):** absolute agreement on the overall average, single rater.

All runs, splits, ensembles, score distributions, method notes and how to reproduce: [EXHAUSTIVE.md](EXHAUSTIVE.md).
