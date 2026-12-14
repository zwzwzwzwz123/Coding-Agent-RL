#!/usr/bin/env bash
# Run only after the primary and guided studies release their GPU.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs runs
exec 8>runs/.paired.lock
flock -n 8 || { echo "Another study is still using the GPU." >&2; exit 1; }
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
p = Path("runs")/sys.argv[1]
print([r["checkpoint"] for r in json.loads((p/"train.json").read_text()) if "checkpoint" in r][-1])
PY
}
test -f runs/full01/base.json
test -f runs/extra01/base.json
control full02 replica train
control full02 replica post
control noback02 replica-noback train
control noback02 replica-noback post
python3 scripts/compare.py --study base full01 base --study full full02 post \
    --study noback noback02 post --output replicated
control extra02 extra post --checkpoint "$(last_checkpoint full02)" --label full
control extra02 extra post --checkpoint "$(last_checkpoint noback02)" --label noback
python3 scripts/compare.py --study base extra01 base --study full extra02 full \
    --study noback extra02 noback --output replicated-extra
python3 scripts/aggregate.py replicated
