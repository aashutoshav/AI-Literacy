#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p slurm outputs outputs/adapters

j12=$(sbatch --parsable --gres=gpu:a40:1  --job-name=ail_lora_12b --export=ALL,SIZE=12b,TAG=12b_v7_ft80 scripts/run_lora_gemma.sbatch)
j31=$(sbatch --parsable --gres=gpu:a100:1 --job-name=ail_lora_31b --export=ALL,SIZE=31b,TAG=31b_v7_ft80 scripts/run_lora_gemma.sbatch)
echo "queued lora 12B (a40)  -> job ${j12}"
echo "queued lora 31B (a100) -> job ${j31}"
