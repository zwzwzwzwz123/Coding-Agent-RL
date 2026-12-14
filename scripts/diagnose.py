"""Report what went wrong at each stage of the agent loop without using ground truth as input."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from audit import ROOT, read, dump, trace


def describe(t, relevant):
    steps = t["steps"]
    seen, reads, touched = set(), set(), set()
    flags = Counter()
    progress = []
    for i, s in enumerate(steps, 1):
        for path, exposure in s["exposures"]:
            if s["ok"]:
                seen.add(path)
                if exposure == "read":
                    reads.add(path)
        touched.update(s["changed"])
        if s["changed"]:
            flags["edits"] += 1
            if "first_edit" not in flags:
                flags["first_edit"] = i
        if s["tool"] in ("execute_bash", "run_test"):
            flags["tests_requested"] += 1
            flags["tests_ran"] += int(s["ok"])
            flags["tests_passed"] += int(s["ok"] and s["observation"].startswith("pytest exit 0\n"))
        if not s["valid"]:
            flags["invalid"] += 1
            flags["invalid_test_syntax"] += int(any(k in s["text"][:120] for k in ("execute_bash", "run_test")))
        if not s["ok"]:
            flags["errors"] += 1
            flags["edit_errors"] += int(s["tool"] == "edit_file")
            flags["read_errors"] += int(s["tool"] == "read_file")
        flags["truncated"] += int(s["truncated"])
        if s.get("probe"):
            progress.append(s["probe"])
    g = t["final"]
    stable = g["stable"] == g["p2p"]
    repair = g["fixed"] == g["f2p"]
    solved = bool(g["solved"])
    assert solved == (stable and repair)
    lost = any(r["solved"] for r in progress) and not solved
    if solved:
        reason = "solved"
    elif lost:
        reason = "lost_solution"
    elif not t["patch"]:
        reason = "no_final_edit"
    elif g["missing"]:
        reason = "missing_results"
    elif repair:
        reason = "regression_only"
    elif g["fixed"]:
        reason = "partial_repair"
    elif not stable:
        reason = "no_repair_and_regression"
    else:
        reason = "no_repair"
    return dict(solved=int(solved), failure=reason, turns=len(steps),
        paths=int(relevant <= seen), reads=int(relevant <= reads), touched=int(bool(relevant & touched)),
        edited=int(bool(t["patch"])), stop=t["stop"], probes=len(progress), lost=int(lost),
        fixed=g["fixed"], f2p=g["f2p"], stable=g["stable"], p2p=g["p2p"], missing=len(g["missing"]),
        generated=sum(len(s["output_ids"]) for s in steps),
        **{k:flags[k] for k in ("edits","first_edit","tests_requested","tests_ran","tests_passed",
                    "invalid","invalid_test_syntax","errors","edit_errors","read_errors","truncated")})


def summarize(rows):
    counts = Counter()
    for r in rows:
        for k, x in r.items():
            if type(x) is int and k not in ("sample", "round", "first_edit"):
                counts[k] += x
    return dict(n=len(rows), **counts, failure=dict(Counter(r["failure"] for r in rows)),
                stop=dict(Counter(r["stop"] for r in rows)))


def diagnose(run, phase):
    src = ROOT / "runs" / run
    dest = ROOT / "results" / run
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    for row in read(src / f"{phase}.json"):
        if "environment_error" in row:
            continue
        task = row["task"]
        g = trace(src / (row["name"] + ".json.gz"))
        assert g["task"] == task
        relevant = set(read(ROOT / "data/qualification" / (task + ".json"))["relevant_files"])
        assert relevant
        for j, t in enumerate(g["trajectories"], 1):
            records.append(dict(task=task, round=row.get("epoch",0)+1, sample=j, **describe(t, relevant)))
    total = summarize(records)
    by_round = {str(n):summarize([x for x in records if x["round"] == n])
                for n in sorted({x["round"] for x in records})}
    dump(dest / f"{phase}-diagnostics.json", {"total":total,"by_round":by_round})
    with (dest/f"{phase}-diagnostics.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, list(records[0]))
        writer.writeheader()
        writer.writerows(records)
    print(run, phase, total["n"], total["failure"], "tests executed",
          total["tests_ran"], "/", total["tests_requested"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("phases", nargs="+")
    args = parser.parse_args()
    for p in args.phases:
        diagnose(args.run, p)
