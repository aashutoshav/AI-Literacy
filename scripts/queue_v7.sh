#!/usr/bin/env bash
# Prompt v7 ("fix7") runs on the combined 337-call set (data/coding_n337.csv).
# Usage (from project root on the cluster):  bash scripts/queue_v7.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p slurm outputs
EXD=configs/fewshot_exemplars_n337dev.json
q() {
  local name=$1 t=$2 csv=$3 limit=$4; shift 4
  local jid
  jid=$(sbatch --parsable --job-name="ail_${name}" --time="$t" --export="ALL,CSV=${csv},LIMIT=${limit},$*" scripts/run_code_gemma.sbatch)
  echo "queued ${name} (time ${t}) -> job ${jid}"
}
N3=data/coding_n337.csv
q v7_zs12_n337   02:30:00 $N3 337 SIZE=12b,PROMPT_VERSION=v7,MODE=zeroshot,TAG=fix7_zeroshot_12b_n337
q v7_zs31_n337   04:00:00 $N3 337 SIZE=31b,PROMPT_VERSION=v7,MODE=zeroshot,TAG=fix7_zeroshot_31b_n337
q v7_v5_12_n337  05:00:00 $N3 337 SIZE=12b,PROMPT_VERSION=v7,MODE=vote5,NSAMPLES=5,TAG=fix7_vote5_zeroshot_12b_n337
q v7_fs12_n337   04:00:00 $N3 337 SIZE=12b,PROMPT_VERSION=v7,MODE=fewshot_boundary,SHOTS=10,EXEMPLARS_BOUNDARY=$EXD,TAG=fix7_fewshot_n337dev10_12b_n337
q v7_fs31_n337   06:00:00 $N3 337 SIZE=31b,PROMPT_VERSION=v7,MODE=fewshot_boundary,SHOTS=10,EXEMPLARS_BOUNDARY=$EXD,TAG=fix7_fewshot_n337dev10_31b_n337
echo; echo "Monitor: squeue -u \$USER"
echo "After completion, score all splits with: python scripts/score_splits.py"
