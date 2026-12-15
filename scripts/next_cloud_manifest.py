"""Freeze a disjoint, auditable cloud-only candidate shard without screening it."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from zoneinfo import ZoneInfo

import next_pool
from audit import ROOT, read
from checkpoints import sha256
from mile.sandbox import test_args


FILTERS = {
    "patch_chars_le": 7500,
    "issue_chars_le": 7000,
    "p2p_le": 1000,
    "f2p_le": 20,
    "total_test_ids_le": 150,
    "exclude_cohort": "retry-setup",
}
PROTECTED_SPLITS = (*next_pool.SPLITS, "next-pilot-a")


def canonical_json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def atomic_create(path: Path, value: object) -> None:
    """Publish a complete file atomically and fail if another run used this name."""
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".part", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode() + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        # Hard-link publication is atomic and cannot replace a concurrently created manifest.
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main(batch: str) -> None:
    config_path = ROOT / "configs" / f"next-{batch}.json"
    plan_path = ROOT / "results/next-pool" / f"{batch}-plan.json"
    selection_path = ROOT / "results/next-pool" / f"{batch}-selection.json"
    output = ROOT / "results/next-pool" / f"{batch}-manifest.json"
    config = read(config_path)
    plan = read(plan_path)
    selection = read(selection_path)

    data, retained = next_pool.shard()
    inventory, stats = next_pool.inventory(data, retained)
    chosen = next_pool.select(inventory, data, config)
    tasks = [row["task"] for row in chosen]
    if tasks != plan["tasks"]:
        raise RuntimeError("Frozen plan no longer matches deterministic selection")
    if len(tasks) != len(set(tasks)):
        raise RuntimeError("Duplicate task IDs in shard")

    a_plan = read(ROOT / "results/next-pool/a-plan.json")
    b_plan = read(ROOT / "results/next-pool/b-plan.json")
    prior_ids = set(a_plan["tasks"]) | set(b_plan["tasks"])
    prior_repos = {next_pool.canonical(data[t]["repo"]) for t in prior_ids}
    selected_repos = {next_pool.canonical(data[t]["repo"]) for t in tasks}
    if set(tasks) & prior_ids or selected_repos & prior_repos:
        raise RuntimeError("Shard overlaps the active or completed A/B task/repository set")

    protected = {}
    for split_name in PROTECTED_SPLITS:
        split_path = ROOT / "configs" / f"split-{split_name}.json"
        if not split_path.is_file():
            continue
        split = read(split_path)
        for part, members in split.items():
            if isinstance(members, list):
                for task in members:
                    if task in data:
                        protected.setdefault(next_pool.canonical(data[task]["repo"]), []).append(
                            {"split": split_name, "part": part, "task": task}
                        )
    collisions = sorted(selected_repos & set(protected))
    if collisions:
        raise RuntimeError(f"Shard overlaps protected train/dev/held-out repositories: {collisions}")

    inventory_path = ROOT / "results/next-pool/inventory.csv"
    with inventory_path.open(newline="", encoding="utf-8") as stream:
        all_rows = list(csv.DictReader(stream))
    size_pool = [
        row for row in all_rows
        if next_pool.canonical(row["repo"]) not in prior_repos
        and row["cohort"] != FILTERS["exclude_cohort"]
        and int(row["editable"]) > 0
        and int(row["patch_chars"]) <= FILTERS["patch_chars_le"]
        and int(row["issue_chars"]) <= FILTERS["issue_chars_le"]
        and int(row["p2p"]) <= FILTERS["p2p_le"]
        and int(row["f2p"]) <= FILTERS["f2p_le"]
        and int(row["f2p"]) + int(row["p2p"]) <= FILTERS["total_test_ids_le"]
    ]

    records = []
    for selected in chosen:
        task = data[selected["task"]]
        if len(task["base_commit"]) != 40:
            raise RuntimeError(f"Expected a full base commit for {selected['task']}")
        args = test_args(task)
        patch_files = re.findall(r"^\+\+\+ b/(.*)$", task["patch"], re.M)
        records.append({
            "task_id": selected["task"],
            "repo": next_pool.canonical(task["repo"]),
            "base_commit": task["base_commit"],
            "archive_url": f"https://codeload.github.com/{task['repo']}/tar.gz/{task['base_commit']}",
            "source_row_sha256": hashlib.sha256(canonical_json(task)).hexdigest(),
            "issue_sha256": hashlib.sha256(task["problem_statement"].encode()).hexdigest(),
            "reference_patch_sha256": hashlib.sha256(task["patch"].encode()).hexdigest(),
            "test_patch_sha256": hashlib.sha256(task["test_patch"].encode()).hexdigest(),
            "test_command": task["install_config"]["test_cmd"],
            "parsed_test_args": args,
            "fail_to_pass": task["FAIL_TO_PASS"],
            "pass_to_pass": task["PASS_TO_PASS"],
            "editable_patch_files": patch_files,
            "cohort": selected["cohort"],
            "patch_chars": selected["patch_chars"],
            "changed_lines": selected["changed_lines"],
            "issue_chars": selected["issue_chars"],
            "source_filternorm": selected["source_filternorm"],
        })

    payload = {
        "status": "candidate-shard-only; no environment or task has passed qualification",
        "created_at": dt.datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "batch": batch,
        "source_dataset_sha256": stats["source_sha256"],
        "upstream_revision": stats["upstream"],
        "config_sha256": sha256(config_path),
        "plan_sha256": sha256(plan_path),
        "selection_sha256": sha256(selection_path),
        "source_inventory_sha256": sha256(inventory_path),
        "selection_rule": selection,
        "candidate_pool_after_filters": {
            "tasks": len(size_pool),
            "repositories": len({next_pool.canonical(row["repo"]) for row in size_pool}),
        },
        "prior_ab": {"task_count": len(prior_ids), "repository_count": len(prior_repos)},
        "protected_split_repositories": len(protected),
        "task_count": len(records),
        "repository_count": len(selected_repos),
        "tasks": records,
    }
    payload["canonical_record_sha256"] = hashlib.sha256(canonical_json(payload)).hexdigest()
    atomic_create(output, payload)
    print(json.dumps({
        "manifest": str(output),
        "manifest_sha256": sha256(output),
        "tasks": len(records),
        "repositories": len(selected_repos),
        "filtered_pool": payload["candidate_pool_after_filters"],
        "overlaps": 0,
    }, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch", choices=("cloud-cpu1",))
    main(parser.parse_args().batch)
