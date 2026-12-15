"""Independent behavioral checks on designated-test successes, never during RL.

Preparing the frozen battery only runs original/reference/reset snapshots.
Scoring uses saved trajectories and the same bounded, offline test runner.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections import Counter
from audit import ROOT, read, trace
from compare import write_csv
from scale_plan import lock_json

sys.path.insert(0, str(ROOT))
from mile.agent import Agent, load_task
from mile.focused import FocusedAgent
from mile.guided import GuidedAgent
from mile.sandbox import run_tests, apply_patch
from mile.prepare import save
from behavior_checks import CHECKS

DEST = ROOT / "results/scale-behavior"
BATTERY = DEST / "battery.json"
CLASSES = {"original": Agent, "guided": GuidedAgent, "focused": FocusedAgent}


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def case(task, reference=False, trajectory=None, config=None):
    assert not (reference and trajectory)
    config = config or {}
    actor = CLASSES[config.get("scaffold", "original")](
        load_task(task), turns=config.get("turns", 15), train=False)
    try:
        if reference:
            apply_patch(actor.repo, actor.task["patch"])
        if trajectory:
            assert task == trajectory["task"] and trajectory["solved"]
            for s in trajectory["steps"]:
                assert actor.state == s["before"]
                if s["changed"] or s["tool"] == "read_file" and s["ok"]:
                    applied = actor.act(s["text"])
                    assert applied["ok"] and applied["changed"] == s["changed"]
                    if s["tool"] == "read_file":
                        assert applied["observation"] == s["observation"]
                assert actor.state == s["after"]
            assert actor.state == trajectory["state"]
        path = actor.repo / "test_mile_behavior.py"
        assert not path.exists()
        path.write_text(CHECKS[task], encoding="utf8")
        rc, log, _ = run_tests(actor.repo, ["-q", "--tb=short", "-p", "no:cacheprovider", path.name])
        log = re.sub(r"\bin [0-9.]+s\b", "in <time>", log)
        return dict(passed=rc == 0, return_code=rc, diagnostic=log[-900:] if rc else "")
    finally:
        actor.close()


def subjects():
    return [t for split in ("scale", "reserve")
            for t in read(ROOT / f"configs/split-{split}.json")["eval"]]


def identity(task):
    raw = load_task(task)
    return dict(check_sha256=digest(CHECKS[task]), revision=raw["base_commit"],
                reference_sha256=digest(raw["patch"]))


def qualify(tasks, write=False):
    all_tasks = subjects()
    assert set(CHECKS) <= set(all_tasks)
    if write:
        assert not tasks
        assert not list((ROOT / "runs/scale-full").glob("base-*.json.gz")), "Holdout already started"
    if tasks:
        chosen = [all_tasks[int(t)] if t.isdigit() else t for t in tasks]
    else:
        chosen = [t for t in all_tasks if t in CHECKS]
    qualified = {}
    for task in chosen:
        initial, reference, reset = case(task), case(task, reference=True), case(task)
        outcomes = [x["return_code"] for x in (initial, reference, reset)]
        if outcomes == [1, 0, 1]:
            qualified[task] = dict(**identity(task), outcomes=outcomes)
            print(task, "fail/pass/fail", flush=True)
        else:
            print(task, outcomes, reference["diagnostic"] or initial["diagnostic"], flush=True)
    assert len(qualified) == len(chosen)
    if write:
        DEST.mkdir(parents=True, exist_ok=True)
        lock_json(BATTERY, dict(checked=qualified, untested=[t for t in all_tasks if t not in CHECKS]))


def validate():
    spec = read(BATTERY)
    assert set(spec["checked"]) == set(CHECKS)
    assert spec["untested"] == [t for t in subjects() if t not in CHECKS]
    for t in CHECKS:
        assert spec["checked"][t] == dict(**identity(t), outcomes=[1, 0, 1])
    return spec


def score(study):
    validate()
    base = read(ROOT / "results/scale-study/plan.json")
    if study == "short":
        keys = read(ROOT/"results/scale-interaction/summary.json")["keys"]
        names = {arm: ("scale-short", arm, base["base"] if arm == "base"
                       else base["arms"][arm]["final"]["policy"]) for arm in keys}
        tasks = base["tasks"]
    elif study in {"reserve", "repeat"}:
        names = {arm: ("scale-"+study, arm, base["base"] if arm == "base"
                       else base["arms"][arm]["final"]["policy"]) for arm in ("base", "full", "noback")}
        tasks = read(ROOT/"configs/split-reserve.json")["eval"] if study=="reserve" else base["new_tasks"]
    else:
        names = read(ROOT / ("results/scale-" + study) / "summary.json")["models"]
        tasks = base["tasks"]
    stats, attempts, cache, by_task = {}, [], {}, {}
    for arm, (run, phase, policy) in names.items():
        origin = ROOT/"runs"/run
        config = read(origin/"config.json")
        rows = read(origin/(phase+".json"))
        assert [r["task"] for r in rows] == tasks
        counts = Counter()
        for row in rows:
            task = row["task"]
            supported = task in CHECKS
            cell = by_task.setdefault(task, dict(task=task, covered=int(supported)))
            cell[arm] = None
            if "environment_error" in row:
                counts["environment_errors"] += 1
                continue
            group = trace(origin/(row["name"]+".json.gz"))
            assert group["policy"] == row["policy"] == policy
            assert [int(t["solved"]) for t in group["trajectories"]] == row["passed"]
            counts["attempts"] += len(row["passed"])
            counts["covered_attempts"] += len(row["passed"]) * int(supported)
            if supported:
                cell[arm] = 0
            for index, t in enumerate(group["trajectories"], 1):
                if not t["solved"]:
                    continue
                counts["passed"] += 1
                record = dict(model=arm, task=task, run=run, phase=phase, attempt=index,
                              state=t["state"], policy=policy, extra_passed=None)
                attempts.append(record)
                if not supported:
                    counts["untested_successes"] += 1
                    continue
                key = task + "/" + t["state"]
                if key not in cache:
                    decision = case(task, trajectory=t, config=config)
                    assert decision["return_code"] in (0, 1, 2), decision
                    cache[key] = dict(**decision, patch=t["patch"])
                assert cache[key]["patch"] == t["patch"]
                record["extra_passed"] = int(cache[key]["passed"])
                cell[arm] += record["extra_passed"]
                counts["both_passed"] += record["extra_passed"]
                counts["check_failed"] += 1 - record["extra_passed"]
        assert counts["passed"] == counts["both_passed"] + counts["check_failed"] + counts["untested_successes"]
        stats[arm] = {key: counts[key] for key in ("attempts", "covered_attempts", "passed",
                      "both_passed", "check_failed", "untested_successes", "environment_errors")}
        print(study, arm, stats[arm], flush=True)
    if attempts:
        write_csv(DEST / f"{study}-attempts.csv", attempts)
    write_csv(DEST / f"{study}-tasks.csv", list(by_task.values()))
    save(DEST / f"{study}-states.json", cache)
    save(DEST / f"{study}-summary.json", dict(metrics=stats, unique_checked_states=len(cache),
         covered_tasks=sum(t in CHECKS for t in tasks), tasks=len(tasks)))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["qualify", "freeze", "verify", "study", "matched", "reserve", "repeat", "short"])
    p.add_argument("tasks", nargs="*")
    args = p.parse_args()
    if args.action in ("qualify", "freeze"):
        qualify(args.tasks, args.action == "freeze")
    elif args.action == "verify":
        validate()
        qualify([])
    else:
        score(args.action)
