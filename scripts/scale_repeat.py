"""Predefined second evaluation seed on the ten new main-panel tasks, time permitting."""
from __future__ import annotations
import argparse
import datetime as dt
import fcntl
import os
import subprocess
import sys
from audit import ROOT, read, dump, trace
from aggregate import reduce_panel, compare_rows
from scale_plan import lock_json
from scale_eval import freeze, cluster
from compare import compare, write_csv

RUN = "scale-repeat"
OUT = ROOT / "results" / RUN
CONFIG = ROOT / "configs" / f"{RUN}.json"
SPLIT = ROOT / "configs/split-scale-repeat.json"
PRIMARY = {"base":("scale-full","base"), "full":("scale-full","post"), "noback":("scale-zero","post")}


def design(plan, create=False):
    main = read(ROOT/"configs/split-scale.json")
    tasks = plan["new_tasks"]
    assert tasks == main["eval"][22:] and len(tasks) == 10
    split = dict(train=main["train"], eval=tasks)
    primary = read(ROOT/"configs/scale-full.json")
    assert primary["eval_seed"] == 824321
    cfg = dict(primary, split="configs/split-scale-repeat.json", eval_seed=924321)
    if create:
        lock_json(SPLIT, split)
        lock_json(CONFIG, cfg)
    assert read(SPLIT) == split and read(CONFIG) == cfg
    return split, cfg


def prerequisites(plan):
    for panel in ("scale-study", "scale-matched", "scale-reserve"):
        assert (ROOT/"results"/panel/"summary.json").is_file(), panel
    first = {}
    for key, (name,phase) in PRIMARY.items():
        rows = read(ROOT/"runs"/name/(phase+".json"))[22:]
        assert [r["task"] for r in rows] == plan["new_tasks"]
        assert all("seconds" in r for r in rows)
        first[key] = rows
    return first


def cost(initial):
    seconds = sum(r["seconds"] for rows in initial.values() for r in rows)
    return seconds, 1.2 * seconds + 300


def guard(first):
    if not os.environ.get("MILE_STOP_AT") or not os.environ.get("MILE_WORKER"):
        raise RuntimeError("Missing worker or explicit deadline")
    now = dt.datetime.now(dt.timezone.utc)
    deadline = dt.datetime.fromisoformat(os.environ["MILE_STOP_AT"])
    seconds, required = cost(first)
    remaining = (deadline-now).total_seconds()
    path = OUT/"budget.json"
    if path.exists():
        saved = read(path)
        assert saved["required_seconds"] == required
        if saved["run"] and (ROOT/"runs"/RUN).exists():
            return True
        return False
    OUT.mkdir(exist_ok=True, parents=True)
    lock_json(path, dict(start=now.astimezone(deadline.tzinfo).isoformat(), deadline=deadline.isoformat(),
                         first_seconds=seconds, required_seconds=required, remaining_seconds=remaining,
                         run=remaining >= required))
    print("Second seed. Available / required seconds", round(remaining), round(required), flush=True)
    return remaining >= required


def joined(first, second):
    assert list(first) == list(second)
    combined = {}
    for key in first:
        combined[key] = []
        for x,y in zip(first[key],second[key],strict=True):
            assert x["task"] == y["task"] and x["policy"] == y["policy"]
            assert x["seed"] != y["seed"] and len(x["passed"])==len(y["passed"])==4
            combined[key].append(dict(task=x["task"],passed=x["passed"]+y["passed"]))
    return combined


def report(first, second):
    combined = joined(first, second)
    stats = {k:reduce_panel(v) for k,v in combined.items()}
    for m in stats.values():
        # "First of eight" would only describe the original draw; omit that redundant number.
        m.pop("solved_first")
        m.pop("first_rate")
    deltas = {}
    for a,b in [("base","full"),("base","noback"),("noback","full")]:
        x,y = combined[a], combined[b]
        deltas[b+"_minus_"+a] = dict(compare_rows(x,y),repo_cluster_interval=cluster(x,y))
    write_csv(OUT/"combined.csv",[dict(task=r["task"],
              **{k:" ".join(map(str,v[i]["passed"])) for k,v in combined.items()})
              for i,r in enumerate(combined["base"])])
    dump(OUT/"combined.json",dict(metrics=stats, paired=deltas, attempts_per_task=8, tasks=10))


def evaluate(action):
    plan = freeze(check_only=True)
    split, cfg = design(plan, create=action=="freeze")
    if action == "freeze":
        return
    first = prerequisites(plan)
    if action=="cost":
        print(cost(first))
        return
    if action == "run" and not guard(first):
        print("Second seed omitted under the recorded budget rule")
        return
    if action == "offline":
        log = read(OUT/"budget.json")
        assert log["run"] and log["remaining_seconds"] >= log["required_seconds"] == cost(first)[1]
    model, studies, second = ROOT/"runs"/RUN, [], {}
    for key, (name, phase) in PRIMARY.items():
        if action=="run":
            cmd = [sys.executable, "-u", "-m", "mile.run", "--config", str(CONFIG),
                   "--run", RUN, "--mode", "base" if key=="base" else "post"]
            if key != "base":
                cmd.extend(["--label",key,"--checkpoint",plan["arms"][key]["final"]["checkpoint"]])
            subprocess.run(cmd, cwd=ROOT, check=True)
        assert read(model/"split.json")==split and read(model/"config.json")==cfg
        rows = read(model/(key+".json"))
        assert [r["task"] for r in rows] == split["eval"]
        for a,b in zip(first[key],rows,strict=True):
            original = trace(ROOT/"runs"/name/(a["name"]+".json.gz"))
            repeated = trace(model/(b["name"]+".json.gz"))
            assert original["trajectories"][0]["messages"][:2]==repeated["trajectories"][0]["messages"][:2]
        second[key]=rows
        studies.append((key, RUN, key))
    compare(studies, RUN)
    report(first,second)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action", choices=("freeze","cost","run","offline"))
    args=p.parse_args()
    with (ROOT/"runs/.paired.lock").open("a") as lock:
        if args.action == "run":
            fcntl.flock(lock, fcntl.LOCK_EX|fcntl.LOCK_NB)
        evaluate(args.action)
