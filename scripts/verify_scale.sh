#!/usr/bin/env bash
# Local-only reconstruction from completed records. No model service or SSH.
set -euo pipefail
cd "$(dirname "$0")/.."
export MILE_CACHE="${MILE_SCALE_CACHE:-$HOME/.local/share/swe-mile-scale}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
bash scripts/bootstrap_scale.sh --offline
python3 scripts/dev_scale.py
python3 scripts/scale_plan.py verify
trained=(scale-full scale-zero)
for phase in dev1 dev2; do
    if [[ -f "runs/scale-full-$phase/post.json" && -f "runs/scale-zero-$phase/post.json" ]]; then
        python3 scripts/scale_dev_compare.py "$phase"
    fi
done
python3 scripts/scale_health.py --save final
python3 scripts/checkpoints.py --offline "${trained[@]}"
python3 scripts/audit.py "${trained[@]}"
python3 scripts/optimization.py "${trained[@]}"
python3 scripts/horizon.py "${trained[@]}"
python3 scripts/training_diagnostics.py "${trained[@]}"
python3 scripts/scale_coverage.py "${trained[@]}"
python3 scripts/ablation.py scale-full scale-zero
python3 scripts/effective_delta.py scale-full scale-zero
if [[ -f results/ablation-scale-full/gradient.json ]]; then
    python3 scripts/scale_gradient.py offline
fi
python3 scripts/scale_eval.py summarize
python3 scripts/scale_behavior.py verify
python3 scripts/scale_behavior.py study
if [[ -f runs/scale-aligned/aligned.json || -f results/scale-matched/summary.json ]]; then
    python3 scripts/scale_eval.py verify-matched
    python3 scripts/scale_behavior.py matched
fi
if [[ -f results/scale-reserve/summary.json ]]; then
    python3 scripts/reserve_manifest.py
    python3 scripts/reserve.py --offline
    python3 scripts/scale_behavior.py reserve
fi
if [[ -f results/scale-repeat/summary.json ]]; then
    python3 scripts/scale_repeat.py offline
    python3 scripts/scale_behavior.py repeat
fi
if [[ -f results/scale-interaction/full-budget.json ]]; then
    python3 scripts/scale_interaction.py offline
    if [[ -f results/scale-interaction/summary.json ]]; then
        python3 scripts/scale_behavior.py short
    fi
fi
all=()
for root in runs/dev-{original,focused,guided} runs/scale-{full,zero,short,aligned,reserve,repeat} runs/scale-{full,zero}-dev{1,2}; do
    if [[ ! -s "$root/config.json" ]]; then continue; fi
    name="${root##*/}"
    all+=("$name")
    for file in "$root"/*.json; do
        phase="$(basename "$file" .json)"
        case "$phase" in config|split) continue ;; esac
        python3 scripts/diagnose.py "$name" "$phase"
        python3 -u -m mile.replay --run "$name" --phase "$phase" | tee -a "logs/$name-$phase-replay.log" | tail -n 1
    done
done
python3 scripts/evidence.py --output scale-evidence "${all[@]}"
python3 scripts/provenance.py --output scale-evidence
python3 scripts/provenance.py --output scale-evidence --check
python3 scripts/export_adapter.py "${trained[@]}"
