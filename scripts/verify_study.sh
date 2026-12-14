#!/usr/bin/env bash
# Replay fresh repositories and inspect all completed studies locally. No GPU or SSH here.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="${MILE_CACHE:-$HOME/.local/share/swe-mile-lab}/tools-deps:$PWD/SWE-MILE"
python3 -m pytest tests -q
python3 scripts/manifest.py
python3 scripts/audit.py pilot01 full01 noback01 guided01 full02 noback02
python3 scripts/optimization.py pilot01 full01 noback01 guided01 full02 noback02
python3 scripts/horizon.py pilot01 full01 noback01 guided01 full02 noback02
python3 scripts/training_diagnostics.py full01 noback01 guided01 full02 noback02
python3 scripts/ablation.py full01 noback01
python3 scripts/ablation.py full02 noback02
python3 scripts/checkpoints.py --offline pilot01 full01 noback01 guided01 full02 noback02
python3 scripts/effective_delta.py full01 noback01
python3 scripts/effective_delta.py full02 noback02
verify_run() {
    local name="$1"
    shift
    python3 scripts/diagnose.py "$name" "$@"
    for phase in "$@"; do
        python3 -u -m mile.replay --run "$name" --phase "$phase" | tee -a "logs/$name-$phase-replay.log" | tail -n 1
    done
}
verify_run pilot01 train
verify_run full01 train base post
verify_run noback01 train post
verify_run extra01 base full noback
verify_run guided01 train base post full
verify_run guidedextra01 base post full
verify_run full02 train post
verify_run noback02 train post
verify_run extra02 full noback
matched=()
for name in matched01 matchedextra01 matched02 matchedextra02; do
    if [[ -f "runs/$name/aligned.json" ]]; then
        verify_run "$name" aligned
        matched+=("$name")
    fi
done
python3 -m mile.behavior
python3 scripts/compare.py --study base full01 base --study full full01 post --study noback noback01 post --output paired
python3 scripts/compare.py --study base extra01 base --study full extra01 full --study noback extra01 noback --output paired-extra
python3 scripts/compare.py --study base guided01 base --study full guided01 full --study guided guided01 post --output guided
python3 scripts/compare.py --study base guidedextra01 base --study full guidedextra01 full --study guided guidedextra01 post --output guided-extra
python3 scripts/compare.py --study base full01 base --study full full02 post --study noback noback02 post --output replicated
python3 scripts/compare.py --study base extra01 base --study full extra02 full --study noback extra02 noback --output replicated-extra
python3 scripts/aggregate.py both
python3 scripts/aggregate.py replicated
python3 scripts/matched.py --offline 01 02
python3 scripts/seed_summary.py
python3 scripts/evidence.py pilot01 full01 noback01 extra01 guided01 guidedextra01 full02 noback02 extra02 "${matched[@]}"
python3 scripts/provenance.py
python3 scripts/provenance.py --check
python3 scripts/report.py
