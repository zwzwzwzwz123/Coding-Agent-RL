"""Check launch-time source fingerprints against local history and index raw evidence."""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess

from audit import ROOT, read
from checkpoints import sha256
from compare import write_csv


def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)


@lru_cache(maxsize=None)
def fingerprint(blob):
    return hashlib.sha256(git("cat-file","blob",blob)).hexdigest()


def versions():
    """An exact content match documents source identity, not checkout time."""
    commits = git("log","--reverse","--format=%H","--","mile").decode().splitlines()
    for commit in commits:
        files = {}
        for line in git("ls-tree","-r",commit,"mile").decode().splitlines():
            header,path = line.split("\t",1)
            if path.endswith(".py") and path.count("/")==1:
                files[path] = fingerprint(header.split()[2])
        yield commit, files


def evidence(runs, output="evidence"):
    commits = list(versions())
    launches, files = [], []
    for name in runs:
        src = ROOT/"runs"/name
        events = [json.loads(line) for line in (src/"events.jsonl").read_text(encoding="utf8").splitlines()]
        assert events[-1].get("event") == "completed"
        cfg = read(src/"config.json")
        assert read(src/"split.json") == read(ROOT/cfg["split"])
        for start in (e for e in events if e.get("event")=="start"):
            observed = start["sources"]
            exact = [c for c,s in commits if s == observed]
            if not exact:
                raise ValueError(f"No commit matches the launch snapshot of {name} at {start['time']}")
            launches.append(dict(run=name, mode=start["mode"], started=start["time"],
                matching_mile_commit=exact[0], python_files=len(observed),
                config_sha256=sha256(src/"config.json"), split_sha256=sha256(src/"split.json"),
                worker_sha256=observed["mile/worker.py"]))
        selected = [src/"events.jsonl", *sorted(src.glob("*.json")), *sorted(src.glob("*.manifest"))]
        for phase in sorted(src.glob("*.json")):
            if phase.stem not in ("config","split"):
                selected.extend(src/(r["name"]+".json.gz") for r in read(phase) if "environment_error" not in r)
        assert len(set(selected)) == len(selected)
        for p in selected:
            files.append(dict(path=p.relative_to(ROOT).as_posix(), bytes=p.stat().st_size, sha256=sha256(p)))
    dest = ROOT/"results"/output
    dest.mkdir(parents=True, exist_ok=True)
    write_csv(dest/"launches.csv",launches)
    write_csv(dest/"raw-files.csv",files)
    print(len(launches),"launches matched to Git content,",len(files),"raw evidence files")


def check(output="evidence"):
    import csv
    with (ROOT/"results"/output/"raw-files.csv").open(encoding="utf8",newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows
    for item in rows:
        p = (ROOT / item["path"]).resolve()
        assert p.is_relative_to((ROOT/"runs").resolve())
        assert p.stat().st_size == int(item["bytes"]) and sha256(p) == item["sha256"], item["path"]
    print(len(rows),"raw evidence files matched")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    p.add_argument("--output", default="evidence")
    p.add_argument("runs", nargs="*")
    a = p.parse_args()
    if a.check:
        check(a.output)
    else:
        evidence(a.runs or read(ROOT/"results"/a.output/"summary.json")["runs"],a.output)
