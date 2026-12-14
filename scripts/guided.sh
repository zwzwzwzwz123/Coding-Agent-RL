#!/usr/bin/env bash
# This isolated retest never changes the behavior or data of the original runs.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs runs
exec 9>runs/.guided.lock
flock -n 9 || { echo "A guided study is already active." >&2; exit 1; }
exec 8>runs/.paired.lock
if [[ "${1:-}" == wait ]]; then
    flock -x 8
else
    flock -n 8 || { echo "The primary study is running." >&2; exit 1; }
fi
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
if not accepted or not any(e.get('event')=='completed' and e['mode']=='all' for e in events):
    raise SystemExit(f'{root} has no completed all run')
print(accepted[-1]['checkpoint'])
PY
}
test -s results/paired-extra/summary.json
full=$(last_checkpoint full01)
control guided01 guided all
guided=$(last_checkpoint guided01)
control guided01 guided post --checkpoint "$full" --label full
python3 scripts/compare.py --study base guided01 base --study full guided01 full \
    --study guided guided01 post --output guided
control guidedextra01 guided-extra both --checkpoint "$guided"
control guidedextra01 guided-extra post --checkpoint "$full" --label full
python3 scripts/compare.py --study base guidedextra01 base --study full guidedextra01 full \
    --study guided guidedextra01 post --output guided-extra
