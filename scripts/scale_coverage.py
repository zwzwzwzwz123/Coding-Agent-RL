"""Account for the flow from sampled groups to independently contributing tasks."""
from __future__ import annotations

import argparse
import re
from collections import Counter
from audit import ROOT, dump, read, trace
from compare import write_csv


def path_status(t):
    probes = [s["probe"] for s in t["steps"] if "probe" in s]
    if t["solved"]:
        return "solved"
    if not probes:
        return "never_changed"
    if any(p["solved"] for p in probes):
        return "lost_repair"
    if any(p["fixed"] for p in probes):
        return "partial_or_regressed"
    return "no_f2p_progress"


def measure(run, row, initial):
    group = trace(ROOT/"runs"/run/(row["name"]+".json.gz"))
    task = row["task"]
    assert group["summary"] == row["summary"]
    attempts = group["trajectories"]
    statuses = Counter(map(path_status,attempts))
    stats = row["summary"]
    updated = int("audit" in row)
    assert stats["n"] == sum(statuses.values()) and stats["solved"] == statuses["solved"]
    assert updated == int(row["resolution"]=="mixed")
    changes = [s for t in attempts for s in t["steps"] if "probe" in s]
    assert len(changes) == stats["edits"]
    raw = read(ROOT/"data/raw"/(task+".json"))
    targets = set(re.findall(r"^\+\+\+ b/(.+\.py)$", raw["patch"], re.M))
    def read_target(s):
        return s["tool"]=="read_file" and s["ok"] and any(
            path in targets and kind == "read" for path, kind in s["exposures"])
    def touched_target(s):
        return bool(set(s["changed"]) & targets)
    def any_step(test):
        return sum(any(test(s) for s in t["steps"]) for t in attempts)
    return dict(task=task, repo=task.rsplit("-", 1)[0], source="original" if task in initial else "added",
                epoch=row["epoch"], name=row["name"], result=row["resolution"], updated=updated,
                attempts=len(attempts), generated=stats["generated"], trained=stats["generated"] * updated,
                optimizer_steps=len(row.get("audit",{}).get("epochs",[])),
                solved=statuses["solved"], never_changed=statuses["never_changed"],
                no_f2p_progress=statuses["no_f2p_progress"], lost_repair=statuses["lost_repair"],
                partial_or_regressed=statuses["partial_or_regressed"],
                progress_without_update=int(not updated and not stats["solved"] and
                                            any(s["probe"]["fixed"] for s in changes)),
                probes=len(changes),
                read_reference_source=any_step(read_target),
                touched_reference_source=any_step(touched_target),
                edited_without_f2p_on_target=sum(path_status(t)=="no_f2p_progress"
                    and any(touched_target(s) for s in t["steps"]) for t in attempts),
                public_passed_but_unsolved=sum(not t["solved"] and any(
                    s["observation"].startswith("pytest exit 0\n") for s in t["steps"]) for t in attempts),
                missing_terminal=sum(bool(t["final"]["missing"]) for t in attempts),
                incomplete_probes=sum(bool(s["probe"]["missing"]) for s in changes),
                first_edit_late=sum(next((i>10 for i,s in enumerate(t["steps"],1)
                                        if "probe" in s),False) for t in attempts),
                first_repair_late=sum(next((i>10 for i,s in enumerate(t["steps"],1)
                                          if s.get("probe",{}).get("solved")),False) for t in attempts),
                long_action_accepted=sum(len(s["output_ids"])>384 and s["ok"]
                                         for t in attempts for s in t["steps"]),
                turn_limit=stats["stops"].get("turns",0), context_limit=stats["stops"].get("context",0),
                seconds=row["seconds"] + row.get("audit",{}).get("seconds",0))


def aggregate(table):
    count = Counter()
    mass = Counter()
    for row in table:
        count.update({key:v for key,v in row.items() if type(v) in (float,int) and key!="epoch"})
        if row["updated"]:
            mass[row["task"]] += row["trained"]
    denom = sum(mass.values())
    assert denom == count["trained"]
    return dict(groups=len(table), independent_sampled=len({r["task"] for r in table}),
                independent_updated=len(mass), repos_updated=len({k.rsplit("-",1)[0] for k in mass}),
                largest_task_token_fraction=max(mass.values()) / denom if mass else None,
                inverse_token_concentration=denom**2 / sum(v*v for v in mass.values()) if mass else None,
                resolution=dict(Counter(r["result"] for r in table)), **count)


def analyze(run):
    root = ROOT / "runs" / run
    original = set(read(ROOT/"configs/split-v1.json")["train"])
    assert len(original) == 18
    history = read(root/"train.json")
    table = [measure(run, r, original) for r in history]
    assert sum(r["trained"] for r in table) == sum(e["audit"]["trained_tokens"] for e in history if "audit" in e)
    first = {r["task"] for r in table if r["updated"] and not r["epoch"]}
    second = {r["task"] for r in table if r["updated"] and r["epoch"]}
    info = dict(all=aggregate(table), first=aggregate([r for r in table if not r["epoch"]]),
                retry=aggregate([r for r in table if r["epoch"]]), newly_updated=sorted(second-first),
                updated_twice=sorted(second&first), contributors=sorted(first|second),
                original=aggregate([r for r in table if r["source"]=="original"]),
                added=aggregate([r for r in table if r["source"]=="added"]))
    out = ROOT/"results"/run
    out.mkdir(exist_ok=True,parents=True)
    write_csv(out/"coverage.csv",table)
    dump(out/"coverage.json",info)
    d = info["all"]
    print(run, d["independent_updated"], "contributing tasks,", len(second-first),
          "first accepted during retry,", d["first_repair_late"], "first repairs beyond turn 10,",
          d["progress_without_update"], "unsolved groups with progress and no gradient")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runs", nargs="+")
    for run in p.parse_args().runs:
        analyze(run)
