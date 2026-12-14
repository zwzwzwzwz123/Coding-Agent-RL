"""Prepare a frozen scale split, or reproduce candidate screening without changing it."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import importlib.metadata
import os
import sys

from audit import ROOT, read
from scale_manifest import verify

sys.path.insert(0, str(ROOT))
from mile import prepare as source
from mile.sandbox import CACHE, ARCHIVES, qualify
from mile.upstream import metadata

BASE = ROOT / "data/scale"
RECHECK = BASE / "recheck"


def dependencies():
    wanted = {}
    for kind in ("tests", "scale"):
        for line in (ROOT / f"requirements-{kind}.txt").read_text().splitlines():
            if "==" in line:
                package, version = line.split("==")
                wanted[package.lower().replace("_", "-")] = version
    installed = {d.name.lower().replace("_", "-"): d.version
                 for d in importlib.metadata.distributions(path=[str(CACHE / "deps")])}
    if installed != wanted:
        raise RuntimeError(f"Unexpected dependency tree {installed.items() ^ wanted.items()}")
    print(f"{len(wanted)} pinned test distributions match", flush=True)


def prepare(task, data, frozen):
    row = data[task]
    primary = source.prepare(row)
    if not primary["eligible"]:
        if task in frozen:
            raise RuntimeError(f"Initial qualification failed for {task}. Preserve results and inspect logs.")
        return False
    audit_path = RECHECK / f"{task}.json"
    if not audit_path.is_file():
        second = qualify(row)
        second.update(sha256=source.sha(ARCHIVES / (task + ".tar.gz")),
                      relevant_files=metadata(row)["relevant_files"])
        source.save(audit_path, second)
    second = read(audit_path)
    if task in frozen:
        if read(source.RAW / f"{task}.json") != row:
            raise RuntimeError(f"Task metadata mismatch for {task}")
        for result in (primary, second):
            verify(task, row, result)
            assert result["relevant_files"] == metadata(row)["relevant_files"]
            assert result["sha256"] == frozen[task]["sha256"]
    return second["eligible"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all-candidates", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    dependencies()
    for path in (source.RAW, source.AUDIT, ARCHIVES, RECHECK, CACHE):
        path.mkdir(parents=True, exist_ok=True)
    split, dev = [read(ROOT / f"configs/split-{x}.json") for x in ("scale", "scale-dev")]
    tasks = split["train"] + dev["eval"] + split["eval"]
    assert len(tasks) == len(set(tasks)) == 101 and split["train"] == dev["train"]
    with (ROOT / "results/scale-data/split.csv").open(encoding="utf8", newline="") as f:
        frozen = {row["task"]:row for row in csv.DictReader(f)}
    assert set(tasks) == set(frozen)
    if args.all_candidates:
        for label in "abc":
            candidates = read(ROOT / f"configs/candidates-scale-{label}.json")["train"]
            tasks.extend(t for t in candidates if t not in tasks)
        assert len(tasks) == 49 + 146
    if os.environ.get("MILE_PREPARE_OFFLINE"):
        if not (source.RAW / "train-00000-of-00001.parquet").is_file():
            raise FileNotFoundError("Missing offline parquet shard")
        for t in tasks:
            if not (source.AUDIT / f"{t}.json").exists() and not (ARCHIVES / f"{t}.tar.gz").is_file():
                raise FileNotFoundError(f"Missing offline archive for {t}")
    data = source.get_data()
    train = {data[t]["repo"].lower() for t in split["train"] + dev["eval"]}
    held = {data[t]["repo"].lower() for t in split["eval"]}
    assert train.isdisjoint(held)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda task: prepare(task, data, frozen), tasks))
    assert all(results[:101])
    print(f"Verified all 101 frozen tasks, {sum(results)}/{len(tasks)} pass both checks", flush=True)


if __name__ == "__main__":
    main()
