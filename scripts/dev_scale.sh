#!/usr/bin/env bash
# Run on the Linux controller in the scale environment after the previous queues exit.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MILE_WORKER:?Missing authorized worker}"
: "${MILE_STOP_AT:?Missing user deadline}"
export MILE_CACHE="${MILE_SCALE_CACHE:-$HOME/.local/share/swe-mile-scale}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
mkdir -p logs runs
exec 8>runs/.paired.lock
exec 9>runs/.guided.lock
flock -n 8 && flock -n 9 || { echo "Another study is using the GPU." >&2; exit 1; }
for arm in original focused guided; do
    run="dev-$arm"
    python3 -u -m mile.run --run "$run" --config "configs/$run.json" --mode base 2>&1 | tee -a "logs/$run-base.log"
    python3 scripts/diagnose.py "$run" base
done
python3 scripts/dev_scale.py
