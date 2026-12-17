#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${MILE_WORKER:?Missing authorized worker command}"
: "${MILE_STOP_AT:?Missing authorized time limit}"
export MILE_CACHE="${MILE_CACHE:-$HOME/.local/share/swe-mile-next}"
export PYTHONPATH="$MILE_CACHE/tools-deps:$PWD/SWE-MILE:$PWD/scripts"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1

exec 8>>runs/.paired.lock
exec 9>>runs/.guided.lock
flock -n 8 && flock -n 9 || { echo "Another study is using the GPU." >&2; exit 13; }

python3 -B - <<'PY'
import hashlib, json
from pathlib import Path

root = Path.cwd()
version = "pool-v2-1-verified-v1"
plan_path = root / "results" / version / "evaluation-plan.json"
addendum_path = root / "results" / version / "evaluation-plan.addendum.json"
plan, addendum = json.loads(plan_path.read_text()), json.loads(addendum_path.read_text())
assert hashlib.sha256(plan_path.read_bytes()).hexdigest() == addendum["frozen_plan_sha256"]
lock_path = root / "results/pool-v2/v2.1/lock.json"
protocol_path = root / "results/pretrain-audit/v1/protocol.json"
lock, protocol = json.loads(lock_path.read_text()), json.loads(protocol_path.read_text())
assert hashlib.sha256(lock_path.read_bytes()).hexdigest() == plan["data_release_lock"]
assert hashlib.sha256(protocol_path.read_bytes()).hexdigest() == plan["protocol_sha256"]
assert addendum["current_protocol"]["model"] == "Qwen/Qwen3.5-4B"
assert addendum["current_protocol"]["model_revision"] == "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
for rel, expected in protocol["files"].items():
    assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == expected, rel
spec = plan["evaluation"]["reserve"]
for name in ("scale-reserve",):
    cfg_path = root / "configs" / f"{name}.json"
    cfg = json.loads(cfg_path.read_text())
    assert hashlib.sha256(cfg_path.read_bytes()).hexdigest() == spec["config_sha256"]
    split_path = root / cfg["split"]
    split = json.loads(split_path.read_text())
    assert hashlib.sha256(split_path.read_bytes()).hexdigest() == spec["split_sha256"]
    assert len(split["eval"]) == spec["tasks"] == 9
    assert cfg["eval_seed"] == spec["seed"] and cfg["eval_k"] == spec["attempts_per_task"]
    assert cfg["turns"] == spec["turns"] and cfg["context"] == spec["context"]
    assert cfg["max_new"] == spec["max_new"] and cfg["eval_temperature"] == spec["temperature"]
receipt_path = root / "results" / version / "eval-reserve-resume-20261217t1125.json"
receipt = json.loads(receipt_path.read_text())
src = root / receipt["source_run"]
dst = root / receipt["recovery_run"]
assert dst.is_dir() and receipt["completed_groups_copied"] == 7
for entry in receipt["copied_files"]:
    for rel in (entry["source"], entry["destination"]):
        path = root / rel
        assert path.stat().st_size == entry["bytes"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
rows = json.loads((dst / "full.json").read_text())
split = json.loads((dst / "split.json").read_text())
assert len(rows) == 7 and split["eval"][:7] == [r["task"] for r in rows]
assert not any("environment_error" in r for r in rows)
assert not (root / "runs/pool-v2-1-verified-v1-zero-reserve").exists()
assert not (root / f"results/{version}/reserve/summary.json").exists()
assert not (root / f"results/{version}/training-report-final-20261217t1125").exists()
print("Frozen plan, data lock, protocol, copied traces, and recovery destinations verified", flush=True)
PY

python3 -B scripts/checkpoints.py --offline --final pool-v2-1-verified-v1-full pool-v2-1-verified-v1-zero

python3 -u -m mile.run \
  --run pool-v2-1-verified-v1-full-reserve-resume-20261217t1125 \
  --config configs/scale-reserve.json --mode post --label full \
  --checkpoint runs/pool-v2-1-verified-v1-full/step-039 \
  2>&1 | tee -a logs/pool-v2-1-verified-v1-eval-reserve-resume-20261217T1125.log

python3 -u -m mile.run \
  --run pool-v2-1-verified-v1-zero-reserve \
  --config configs/scale-reserve.json --mode post --label zero \
  --checkpoint runs/pool-v2-1-verified-v1-zero/step-039 \
  2>&1 | tee -a logs/pool-v2-1-verified-v1-eval-reserve-resume-20261217T1125.log

python3 -B scripts/compare.py \
  --study base scale-reserve base \
  --study full pool-v2-1-verified-v1-full-reserve-resume-20261217t1125 full \
  --study zero pool-v2-1-verified-v1-zero-reserve zero \
  --output pool-v2-1-verified-v1/reserve

python3 -B scripts/verified_training_report.py --arm full --arm zero \
  --output results/pool-v2-1-verified-v1/training-report-final-20261217t1125
python3 -B scripts/optimization.py \
  pool-v2-1-verified-v1-full pool-v2-1-verified-v1-zero

echo "Frozen reserve comparison, training reports, and optimizer audit completed" \
  | tee -a logs/pool-v2-1-verified-v1-eval-reserve-resume-20261217T1125.log
