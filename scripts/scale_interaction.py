"""Secondary 2x2 (optionally 3x2) inference-budget sensitivity on the fixed main tasks."""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import os
import statistics
import subprocess
import sys
from audit import ROOT, read, dump
from compare import compare, write_csv
from aggregate import compare_rows
from scale_eval import freeze, cluster, summarize_part
from scale_plan import lock_json

ROOT_OUT = ROOT/"results/scale-interaction"
SHORT = ROOT/"runs/scale-short"
LONG = {"base":("scale-full","base"), "full":("scale-full","post"), "noback":("scale-zero","post")}


def threshold(rows):
    assert len(rows)==32 and all("seconds" in r and r["seconds"]>0 for r in rows)
    return 1.25*sum(r["seconds"] for r in rows)+480


def budget(key, run):
    path = ROOT_OUT/(key+"-budget.json")
    required = threshold(read(SHORT/"base.json"))
    if path.is_file():
        logged = read(path)
        assert logged["required_seconds"] == required
        assert logged["run"] == (logged["remaining_seconds"] >= required)
        return logged["run"]
    if not run:
        return False
    if not os.getenv("MILE_WORKER") or not os.getenv("MILE_STOP_AT"):
        raise RuntimeError("An authorized worker and deadline are required")
    now = dt.datetime.now(dt.timezone.utc)
    end = dt.datetime.fromisoformat(os.environ["MILE_STOP_AT"])
    remaining = (end-now).total_seconds()
    decision = remaining >= required
    lock_json(path, dict(start=now.astimezone(end.tzinfo).isoformat(), deadline=end.isoformat(),
                         remaining_seconds=remaining, required_seconds=required, run=decision))
    print(key,"seconds available / required",round(remaining),round(required),decision,flush=True)
    return decision


def contrasts(long, short, tasks, a, b):
    """Per-task difference of paired differences. Keep the same task in all four cells."""
    before, after, rows = [],[],[]
    for t in tasks:
        if any(t not in block[k] for block in (long,short) for k in (a,b)):
            continue
        def difference(block):
            x,y = (block[k][t] for k in (a,b))
            assert x["seed"]==y["seed"]==short[a][t]["seed"]
            assert len(x["passed"])==len(y["passed"])==4
            return statistics.fmean(y["passed"])-statistics.fmean(x["passed"])
        first,second = difference(short),difference(long)
        before.append(dict(task=t,passed=[first]))
        after.append(dict(task=t,passed=[second]))
        rows.append(dict(comparison=b+"_minus_"+a,task=t,short=first,long=second,interaction=second-first))
    assert before
    effects = compare_rows(before,after)
    effects.pop("gain_any")
    effects.pop("lost_any")
    effects.update(common=len(rows),intended=len(tasks),repo_cluster_interval=cluster(before,after),
                   short_delta=statistics.fmean(r["short"] for r in rows),
                   long_delta=statistics.fmean(r["long"] for r in rows))
    return effects,rows


def analyze(plan, keys):
    tasks = plan["tasks"]
    assert read(SHORT/"config.json") == read(ROOT/"configs/scale-short.json")
    assert read(SHORT/"split.json") == read(ROOT/"configs/split-scale.json")
    compare([(k,"scale-short",k) for k in keys],"scale-short-study")
    long, short = {}, {}
    for k in keys:
        run, phase = LONG[k]
        expected = plan["base"] if k=="base" else plan["arms"][k]["final"]["policy"]
        for path, target in ((ROOT/"runs"/run/(phase+".json"),long), (SHORT/(k+".json"),short)):
            rows = read(path)
            assert [r["task"] for r in rows] == tasks
            assert all(r["policy"] == expected for r in rows if "passed" in r)
            target[k] = {r["task"]:r for r in rows if "passed" in r}
    pairs = [("base","full")]
    if "noback" in keys:
        pairs.extend([("base","noback"),("noback","full")])
    effects, records = {}, []
    for a,b in pairs:
        data, details = contrasts(long, short, tasks, a, b)
        effects[b+"_minus_"+a] = data
        records.extend(details)
    # Recompute each two-by-two on its own common set for missingness sensitivity.
    dump(ROOT_OUT/"summary.json",dict(keys=keys, contrasts=effects,
         short=summarize_part(short,tasks,pairs)))
    write_csv(ROOT_OUT/"tasks.csv",records)
    print("Long minus short interactions",{k:r["delta_avg"] for k,r in effects.items()},flush=True)


def main(run):
    plan = freeze(True)
    assert (ROOT/"results/ablation-scale-full/gradient.json").is_file()
    assert (ROOT/"results/scale-repeat/combined.json").is_file()
    assert (ROOT/"results/scale-study/summary.json").is_file()
    ROOT_OUT.mkdir(exist_ok=True,parents=True)
    keys = ["base"]
    for key in ("full","noback"):
        if not budget(key, run):
            break
        if run:
            cmd = [sys.executable,"-u","-m","mile.run","--config","configs/scale-short.json",
                   "--run","scale-short","--mode","post","--label",key,
                   "--checkpoint",plan["arms"][key]["final"]["checkpoint"]]
            subprocess.run(cmd,cwd=ROOT,check=True)
        rows = read(SHORT/(key+".json"))
        assert [r["task"] for r in rows] == plan["tasks"]
        keys.append(key)
    if len(keys)>1:
        analyze(plan,keys)
    else:
        print("No additional short evaluation met the time threshold")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["run","offline"])
    opts = p.parse_args()
    with (ROOT/"runs/.paired.lock").open("a") as one, (ROOT/"runs/.guided.lock").open("a") as two:
        if opts.action=="run":
            for handle in (one,two):
                fcntl.flock(handle,fcntl.LOCK_EX | fcntl.LOCK_NB)
        main(opts.action=="run")
