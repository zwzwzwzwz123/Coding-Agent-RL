#!/usr/bin/env bash
# Operational recovery only. Frozen evaluation settings and checkpoint selection are unchanged.
# Frozen Qwen3.5-4B evaluation for pool-v2-1 verified training arms.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MILE_WORKER:?Missing authorized worker command}"
: "${MILE_STOP_AT:?Missing authorized time limit}"
export MILE_CACHE="${MILE_CACHE:-$HOME/.local/share/swe-mile-next}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE:$PWD/scripts"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
mkdir -p logs runs

# Use the same study-wide exclusion locks as the paired training controller.
exec 8>>runs/.paired.lock
exec 9>>runs/.guided.lock
flock -n 8 && flock -n 9 || { echo "Another study is using the GPU." >&2; exit 13; }

python3 -B - <<'PY'
import hashlib, json
import subprocess
from pathlib import Path

root = Path.cwd()
plan_path = root / "results/pool-v2-1-verified-v1/evaluation-plan.json"
plan = json.loads(plan_path.read_text())
addendum_path = root / "results/pool-v2-1-verified-v1/evaluation-plan.addendum.json"
addendum = json.loads(addendum_path.read_text())
assert hashlib.sha256(plan_path.read_bytes()).hexdigest() == addendum["frozen_plan_sha256"]
lock_path = root / "results/pool-v2/v2.1/lock.json"
lock = json.loads(lock_path.read_text())
protocol = root / "results/pretrain-audit/v1/protocol.json"
protocol_data = json.loads(protocol.read_text())
assert hashlib.sha256(lock_path.read_bytes()).hexdigest() == plan["data_release_lock"]
assert hashlib.sha256(protocol.read_bytes()).hexdigest() == plan["protocol_sha256"]
assert protocol_data["upstream"] == addendum["current_protocol"]["swe_mile_commit"]
assert addendum["current_protocol"]["model_revision"] == "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
git = ["git", "-c", "safe.directory=" + str(root / "SWE-MILE"),
       "-c", "core.autocrlf=true", "-c", "core.filemode=false", "-C", str(root / "SWE-MILE")]
assert subprocess.check_output(git + ["rev-parse", "HEAD"], text=True).strip() == protocol_data["upstream"]
assert not subprocess.check_output(git + ["status", "--porcelain", "--", "rllm"], text=True).strip()
for rel, expected in protocol_data["files"].items():
    assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == expected
assert hashlib.sha256((root / "configs/split-pool-v2-1.json").read_bytes()).hexdigest() == lock["files"]["configs/split-pool-v2-1.json"]
for arm, expected in (("full", .2), ("zero", 0)):
    cfg = json.loads((root / f"configs/pool-v2-1-{arm}.json").read_text())
    assert cfg["lam"] == expected
    assert cfg["split"] == "configs/split-pool-v2-1.json"
    assert cfg["eval_seed"] == 824321 and cfg["eval_k"] == 4
    digest_key = f"configs/pool-v2-1-{arm}.json"
    assert hashlib.sha256((root / digest_key).read_bytes()).hexdigest() == lock["files"][digest_key]
for panel, cfgname in (("main", "scale-full"), ("reserve", "scale-reserve")):
    spec = plan["evaluation"][panel]
    cfgpath = root / "configs" / f"{cfgname}.json"
    cfg = json.loads(cfgpath.read_text())
    assert hashlib.sha256(cfgpath.read_bytes()).hexdigest() == spec["config_sha256"]
    splitpath = root / cfg["split"]
    assert hashlib.sha256(splitpath.read_bytes()).hexdigest() == spec["split_sha256"]
    assert cfg["eval_seed"] == spec["seed"] and cfg["eval_k"] == spec["attempts_per_task"]
    assert cfg["turns"] == spec["turns"] and cfg["context"] == spec["context"]
    assert cfg["max_new"] == spec["max_new"] and cfg["eval_temperature"] == spec["temperature"]
    split = json.loads(splitpath.read_text())
    assert len(split["eval"]) == spec["tasks"]
    assert not set(split["train"]) & set(split["eval"])
    if panel == "main":
        assert split["eval"] == json.loads((root / "configs/split-scale.json").read_text())["eval"]
    else:
        assert split["eval"] == json.loads((root / "configs/split-reserve.json").read_text())["eval"]
baseline = json.loads((root / "results/pool-v2-1-verified-v1/baseline-reuse-validation.json").read_text())
assert baseline["main"]["trace_validation"] == baseline["reserve"]["trace_validation"] == "passed"
train = json.loads((root / "configs/split-pool-v2-1.json").read_text())["train"]
manifest = json.loads((root / "results/pool-v2/v2.1/manifest.json").read_text())
repo_by_task = {row["task"]: row["repo"] for row in manifest}
assert set(train) <= set(repo_by_task)
train_repos = {repo_by_task[task] for task in train}
assert len(train_repos) == 64
for splitname in ("split-scale.json", "split-reserve.json", "split-scale-dev.json"):
    heldout = json.loads((root / "configs" / splitname).read_text())["eval"]
    heldout_repos = {(json.loads((root / "data/raw" / f"{task}.json").read_text()))["repo"]
                     for task in heldout}
    assert train_repos.isdisjoint(heldout_repos), f"training/heldout repository overlap: {splitname}"
    print("repository isolation verified", splitname, len(heldout), "tasks", len(heldout_repos), "repos", flush=True)
for arm in ("full", "zero"):
    runroot = root / "runs" / f"pool-v2-1-verified-v1-{arm}"
    history = json.loads((runroot / "train.json").read_text())
    events = [json.loads(line) for line in (runroot / "events.jsonl").read_text().splitlines() if line]
    assert len(history) == 200
    assert any(e.get("event") == "completed" and e.get("mode") == "train" for e in events)
print("Frozen evaluation plan and data lock verified", flush=True)
PY

# Select each arm's last accepted update, as frozen before evaluation.
for arm in full zero; do
    python3 -B "scripts/checkpoints.py" --final "pool-v2-1-verified-v1-${arm}"
done

evaluate() {
    local arm="$1" panel="$2" cfg="$3" label="$4"
    local run="pool-v2-1-verified-v1-${arm}-${panel}"
    if [[ "$arm" == zero && "$panel" == main ]]; then run="pool-v2-1-verified-v1-zero-main-resume-20261217t1045"; fi
    local step
    step=$(python3 - "$arm" <<'PY'
import json, sys
from pathlib import Path
arm = sys.argv[1]
history = json.loads((Path("runs") / f"pool-v2-1-verified-v1-{arm}" / "train.json").read_text())
updates = [r for r in history if "checkpoint" in r]
if len(history) != 200 or not updates:
    raise SystemExit(f"training history incomplete for {arm}: {len(history)}/200")
print(updates[-1]["checkpoint"])
PY
)
    python3 -u -m mile.run --run "$run" --config "configs/${cfg}.json" \
        --mode post --label "$label" --checkpoint "$step" \
        2>&1 | tee -a "logs/${run}-${label}.log"
}

# Reuse the frozen historical base only after the saved trace and policy checks above.
# The completed full main panel remains in its original run directory.
evaluate zero main scale-full zero
main_output=pool-v2-1-verified-v1/main
if [[ -e "results/${main_output}/summary.json" ]]; then
    main_output="${main_output}-rerun-$(date +%Y%m%dT%H%M%S)"
fi
python3 -B scripts/compare.py \
    --study base scale-full base \
    --study full pool-v2-1-verified-v1-full-main full \
    --study zero pool-v2-1-verified-v1-zero-main-resume-20261217t1045 zero \
    --output "$main_output"

evaluate full reserve scale-reserve full
evaluate zero reserve scale-reserve zero
reserve_output=pool-v2-1-verified-v1/reserve
if [[ -e "results/${reserve_output}/summary.json" ]]; then
    reserve_output="${reserve_output}-rerun-$(date +%Y%m%dT%H%M%S)"
fi
python3 -B scripts/compare.py \
    --study base scale-reserve base \
    --study full pool-v2-1-verified-v1-full-reserve full \
    --study zero pool-v2-1-verified-v1-zero-reserve zero \
    --output "$reserve_output"

python3 -B scripts/verified_training_report.py --arm full --arm zero
python3 -B scripts/optimization.py \
    pool-v2-1-verified-v1-full pool-v2-1-verified-v1-zero
echo "Frozen paired evaluations with verified historical base and offline update analysis complete" | tee -a logs/pool-v2-1-verified-v1-eval-recovery-20261217T1045.log
