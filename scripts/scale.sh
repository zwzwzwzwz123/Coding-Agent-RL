#!/usr/bin/env bash
# Pair the two scale runs. The common retry count is frozen between "first" and "retry".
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
control() {
    local name="$1" config="$2" mode="$3"
    shift 3
    python3 -u -m mile.run --run "$name" --config "configs/$config.json" --mode "$mode" "$@" \
        2>&1 | tee -a "logs/$name-$mode.log"
}
checkpoint() {
    python3 - "$1" <<'PY'
from pathlib import Path
import json,sys
root=Path("runs")/sys.argv[1]
print([r["checkpoint"] for r in json.loads((root/"train.json").read_text()) if "audit" in r][-1])
PY
}
case "${1:-help}" in
    first)
        for name in scale-full scale-zero; do
            control "$name" "$name" train --first-pass
        done
        python3 scripts/scale_plan.py cost
        ;;
    retry)
        test -s configs/scale-retries.json
        for name in scale-full scale-zero; do
            control "$name" "$name" train
        done
        python3 scripts/scale_plan.py verify
        ;;
    dev1|dev2)
        scaffold=$(python3 -c 'import json; print(json.load(open("configs/scale-full.json"))["scaffold"])')
        for name in scale-full scale-zero; do
            control "$name-$1" "dev-$scaffold" post --checkpoint "$(checkpoint "$name")"
        done
        ;;
    eval)
        python3 scripts/scale_plan.py verify
        python3 scripts/scale_eval.py freeze
        control scale-full scale-full base
        control scale-full scale-full post
        control scale-zero scale-zero post
        control scale-short scale-short base
        python3 scripts/scale_eval.py summarize
        ;;
    matched)
        python3 -u scripts/scale_eval.py matched
        ;;
    *)
        echo "Usage: bash scripts/scale.sh first|dev1|retry|dev2|eval|matched" >&2
        exit 2
        ;;
esac
