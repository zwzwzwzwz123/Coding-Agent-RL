#!/usr/bin/env bash
# Execute the frozen ablation and expansion serially on the same device.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs runs
exec 8>runs/.paired.lock
flock -n 8 || { echo "A paired study is already active." >&2; exit 1; }
export PYTHONPATH="${MILE_CACHE:-$HOME/.local/share/swe-mile-lab}/tools-deps:$PWD/SWE-MILE"
export PYTHONUNBUFFERED=1
control() {
    local run="$1" config="$2" mode="$3"
    shift 3
    python3 -m mile.run --run "$run" --config "configs/$config.json" --mode "$mode" "$@" \
        2>&1 | tee -a "logs/$run-$mode.log"
}
last_checkpoint() {
    python3 - "$1" <<'PY'
import json, sys
from pathlib import Path
root = Path('runs') / sys.argv[1]
history = json.loads((root/'train.json').read_text())
accepted = [x for x in history if 'checkpoint' in x]
events = [json.loads(s) for s in (root/'events.jsonl').read_text().splitlines()]
required = "all" if sys.argv[1] == "full01" else "train"
if not accepted or not any(e.get('event')=='completed' and e['mode']==required for e in events):
    raise SystemExit(f'{root} has no completed training run')
print(accepted[-1]['checkpoint'])
PY
}

case "${1:-all}" in
    wait)
        # Join a running full01 process without restarting it or taking its GPU.
        test -f runs/full01/.lock
        flock -x runs/full01/.lock true
        ;;
    all) control full01 full all ;;
    ablation|extra) ;;
    *) echo "usage: bash scripts/paired.sh [all|wait|ablation|extra]" >&2; exit 2 ;;
esac
full=$(last_checkpoint full01)
if [[ "${1:-all}" != extra ]]; then
    control noback01 noback train
    control noback01 noback post
fi
noback=$(last_checkpoint noback01)
python3 scripts/compare.py --study base full01 base --study full full01 post \
    --study noback noback01 post --output paired
control extra01 extra both --checkpoint "$full" --label full
control extra01 extra post --checkpoint "$noback" --label noback
python3 scripts/compare.py --study base extra01 base --study full extra01 full \
    --study noback extra01 noback --output paired-extra
