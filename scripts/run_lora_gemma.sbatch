#!/bin/bash
#SBATCH --job-name=ai_lit_lora
#SBATCH --partition=ice-gpu
#SBATCH --account=coc
#SBATCH --qos=coc-ice
#SBATCH --gres=gpu:a100:1
#SBATCH --nodes=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=64G
#SBATCH --time=03:00:00
#SBATCH --output=slurm/%j.out
#SBATCH --error=slurm/%j.err

set -euo pipefail
cd "$SLURM_SUBMIT_DIR"
mkdir -p slurm outputs outputs/adapters

export HF_HOME="${HF_HOME:-/home/hice1/av84/scratch/hf_cache}"
export TRANSFORMERS_CACHE="$HF_HOME"
export HF_HUB_CACHE="$HF_HOME/hub"

if command -v module >/dev/null 2>&1; then
  module load "${CUDA_MODULE:-cuda}" 2>/dev/null || module load cuda/12.1 2>/dev/null || module load cuda/12.4 2>/dev/null || true
fi

nvidia-smi
PYTHON_EXEC="/home/hice1/av84/scratch/conda_envs/ai_literacy/bin/python"

SIZE="${SIZE:-12b}"
case "$(echo "$SIZE" | tr '[:upper:]' '[:lower:]')" in
  12|12b) MODEL_ID="google/gemma-4-12B-it"; EXTRA=(--lr 2e-4) ;;
  31|31b) MODEL_ID="google/gemma-4-31B-it"; EXTRA=(--load-in-4bit --lr 1e-4) ;;
  *) echo "ERROR: unknown SIZE='$SIZE'" >&2; exit 1 ;;
esac

TAG="${TAG:-${SIZE}_v7_ft80}"
srun "$PYTHON_EXEC" -m src.train_lora \
  --csv "${CSV:-data/coding_n337.csv}" \
  --split-csv "${SPLIT_CSV:-data/split_n337_ft80.csv}" \
  --model-id "$MODEL_ID" \
  --prompt-version "${PROMPT_VERSION:-v7}" \
  --epochs "${EPOCHS:-4}" \
  --tag "$TAG" \
  "${EXTRA[@]}"
