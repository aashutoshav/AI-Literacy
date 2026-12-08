#!/usr/bin/env bash
# Prompt v6 ("fix6") runs + v5 baseline on the combined 337-call set (data/coding_n337.csv).
# Few-shot uses configs/fewshot_exemplars_n337dev.json (10 DEV-only boundary calls including
# critical=2 and governance=2); --exclude-exemplars drops them from DEV/ALL while TEST (n=168) is untouched.
# Usage (from project root on the cluster):  bash scripts/queue_v6.sh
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
# v5 baseline on n337 for direct apples-to-apples comparison
q v5_zs31_n337   04:00:00 $N3 337 SIZE=31b,PROMPT_VERSION=v5,MODE=zeroshot,TAG=fix5_zeroshot_31b_n337
# v6 runs on n337
q v6_zs12_n337   02:30:00 $N3 337 SIZE=12b,PROMPT_VERSION=v6,MODE=zeroshot,TAG=fix6_zeroshot_12b_n337
q v6_zs31_n337   04:00:00 $N3 337 SIZE=31b,PROMPT_VERSION=v6,MODE=zeroshot,TAG=fix6_zeroshot_31b_n337
q v6_v5_12_n337  05:00:00 $N3 337 SIZE=12b,PROMPT_VERSION=v6,MODE=vote5,NSAMPLES=5,TAG=fix6_vote5_zeroshot_12b_n337
q v6_fs12_n337   04:00:00 $N3 337 SIZE=12b,PROMPT_VERSION=v6,MODE=fewshot_boundary,SHOTS=10,EXEMPLARS_BOUNDARY=$EXD,TAG=fix6_fewshot_n337dev10_12b_n337
q v6_fs31_n337   06:00:00 $N3 337 SIZE=31b,PROMPT_VERSION=v6,MODE=fewshot_boundary,SHOTS=10,EXEMPLARS_BOUNDARY=$EXD,TAG=fix6_fewshot_n337dev10_31b_n337
echo; echo "Monitor: squeue -u \$USER"
echo "After completion, score all splits with: python scripts/score_splits.py"
