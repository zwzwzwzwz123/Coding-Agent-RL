"""Freeze and run a small base-policy pilot on strictly qualified next-pool tasks.

The pilot uses the same inference budget and guided tools as the scale study. Its
task qualification records are read from an isolated overlay under data/next/.
No sensitivity-only task is accepted by this driver.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import shutil
import sys
from pathlib import Path

from audit import ROOT, dump, read
from aggregate import read_csv
from checkpoints import sha256
from scale_plan import lock_json

PILOT_SEED = 1_150_321
MAX_TASKS = 60


def strict_tasks(batch: str) -> list[dict]:
    summary = read(ROOT / "results/next-pool" / f"{batch}-summary.json")
    rows = read_csv(ROOT / "results/next-pool" / f"{batch}-qualification.csv")
    accepted = {r["task"] for r in rows if str(r["eligible"]) in ("1", "True")}
    declared = set(summary["eligible"])
    if accepted != declared:
        raise RuntimeError("qualification CSV and summary disagree")
    if len(accepted) != len(summary["eligible"]):
        raise RuntimeError("duplicate strict candidate")
    if summary.get("sensitivity") or summary.get("sensitive"):
        raise RuntimeError("sensitivity candidates cannot enter the strict pilot")
    return [r for r in rows if r["task"] in accepted]


def select_pilot(rows: list[dict], limit: int = MAX_TASKS, seed: int = PILOT_SEED) -> list[dict]:
    """Deterministically sample cohorts round-robin when the qualified pool is large."""
    by_cohort: dict[str, list[dict]] = collections.defaultdict(list)
    for row in rows:
        if str(row.get("eligible")) not in ("1", "True"):
            raise ValueError("non-strict task passed into pilot selector")
        by_cohort[str(row["cohort"])].append(row)
    rng = random.Random(seed)
    for values in by_cohort.values():
        rng.shuffle(values)
    selected = []
    cohorts = sorted(by_cohort)
    used_repos = set()
    while len(selected) < min(limit, len(rows)):
        changed = False
        for cohort in cohorts:
            if len(selected) >= min(limit, len(rows)):
                break
            # Earlier batches may contain multiple strict tasks from one repo.
            # Keep candidate sampling repo-balanced instead of raising or allowing
            # one repository to consume several independent-task slots.
            while by_cohort[cohort]:
                candidate = by_cohort[cohort].pop()
                if candidate["repo"] in used_repos:
                    continue
                selected.append(candidate)
                used_repos.add(candidate["repo"])
                changed = True
                break
        if not changed:
            break
    repos = [r["repo"] for r in selected]
    tasks = [r["task"] for r in selected]
    if len(tasks) != len(set(tasks)) or len(repos) != len(set(repos)):
        raise ValueError("pilot must retain unique tasks and repositories")
    return selected


def freeze(batch: str, limit: int = MAX_TASKS) -> dict:
    if not batch.replace("-", "").isalnum() or batch.lower() != batch:
        raise ValueError("invalid batch name")
    rows = strict_tasks(batch)
    selected = select_pilot(rows, limit=limit)
    tasks = [r["task"] for r in selected]
    run = f"next-pilot-{batch}"
    split_name = f"split-{run}.json"
    config_name = f"{run}.json"
    overlay = ROOT / "data/next" / f"{batch}-pilot-overlay"
    split = {"train": [], "eval": tasks}
    config = dict(
        split=f"configs/{split_name}", seed=314159, eval_seed=PILOT_SEED,
        turns=15, context=10240, max_new=768, temperature=1,
        eval_temperature=0.6, k=4, eval_k=4, lr=5e-5, kl=0.001,
        epochs=2, lam=0.2, max_updates=0, passes=1, dynamic=True,
        stable_train_timings=True, stable_test_timings=True, scale_recheck=True,
        stable_repr=True, scaffold="guided", paired_retries=None,
    )

    for name, value in ((split_name, split), (config_name, config)):
        dst = ROOT / "configs" / name
        if dst.exists() and read(dst) != value:
            raise RuntimeError(f"frozen pilot file changed: {dst.name}")
        lock_json(dst, value)

    # This overlay is separate from the primary qualification records. The raw task
    # rows and archive files remain the immutable, pinned SWE-MILE inputs.
    for part in ("raw", "qualification", "scale/recheck"):
        (overlay / "data" / part).mkdir(parents=True, exist_ok=True)
    for row in selected:
        task = row["task"]
        raw_src = ROOT / "data/raw" / f"{task}.json"
        q_src = ROOT / "data/next" / batch / "first" / f"{task}.json"
        rq_src = ROOT / "data/next" / batch / "recheck" / f"{task}.json"
        if not q_src.is_file() or not rq_src.is_file():
            raise FileNotFoundError(f"missing strict qualification record for {task}")
        target_sources = (
            (raw_src, overlay / "data/raw" / raw_src.name),
            (q_src, overlay / "data/qualification" / q_src.name),
            (rq_src, overlay / "data/scale/recheck" / rq_src.name),
        )
        for src, dst in target_sources:
            if not src.is_file():
                raise FileNotFoundError(src)
            if dst.exists():
                if sha256(src) != sha256(dst):
                    raise RuntimeError(f"pilot overlay record changed: {dst}")
            else:
                shutil.copyfile(src, dst)

    selection = dict(
        run=run, batch=batch, tasks=tasks, repos=[r["repo"] for r in selected],
        cohorts=collections.Counter(r["cohort"] for r in selected),
        strict_qualification_sha256={r["task"]:r["recheck_sha256"] for r in selected},
        config_sha256=sha256(ROOT / "configs" / config_name),
        split_sha256=sha256(ROOT / "configs" / split_name),
        selection_seed=PILOT_SEED, eval_k=4, overlay=str(overlay.relative_to(ROOT)),
    )
    dest = ROOT / "results/next-pool" / f"{run}-selection.json"
    if dest.exists() and read(dest) != selection:
        raise RuntimeError("pilot selection changed after freeze")
    lock_json(dest, selection)
    print(run, len(tasks), "strict tasks", len(set(selection["repos"])), "repos",
          dict(selection["cohorts"]), flush=True)
    return selection


def launch(batch: str) -> None:
    run = f"next-pilot-{batch}"
    selection = read(ROOT / "results/next-pool" / f"{run}-selection.json")
    overlay = ROOT / selection["overlay"]
    # run.py and its checkpoints remain in the normal isolated runs/<name> path.
    # Only task lookup and strict qualification lookup are redirected to the copy.
    from mile import agent
    from mile.run import run_main
    agent.ROOT = overlay
    sys.argv = ["mile.run", "--run", run, "--config", f"configs/{run}.json", "--mode", "base"]
    run_main()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("freeze", "run"))
    parser.add_argument("batch")
    parser.add_argument("--limit", type=int, default=MAX_TASKS)
    args = parser.parse_args()
    if args.action == "freeze":
        freeze(args.batch, args.limit)
    else:
        launch(args.batch)


if __name__ == "__main__":
    main()
