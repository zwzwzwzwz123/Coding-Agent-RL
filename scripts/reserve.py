"""Optional second fresh panel. Reuse only the previously frozen scale policies and settings."""
from __future__ import annotations
import argparse
import fcntl
import subprocess
import sys

from audit import ROOT, read, dump
from compare import compare, write_csv
from scale_plan import lock_json
from scale_eval import freeze, summarize_part

RUN = "scale-reserve"


def evaluate(offline):
    plan = freeze(check_only=True)
    reserve = read(ROOT/"configs/split-reserve.json")
    cfg = dict(read(ROOT/"configs/scale-full.json"),split="configs/split-reserve.json")
    assert set(plan["tasks"]).isdisjoint(reserve["eval"])
    assert len(reserve["eval"]) == 9
    path = ROOT/"configs"/(RUN+".json")
    if offline:
        assert read(path)==cfg
    else:
        lock_json(path,cfg)
    source = ROOT/"runs"/RUN
    studies, combined = [], {}
    for name in ("base","full","noback"):
        base = name=="base"
        info = None if base else plan["arms"][name]["final"]
        if not offline:
            cmd=[sys.executable,"-u","-m","mile.run","--run",RUN,"--config",str(path),
                 "--mode","base" if base else "post"]
            if info:
                cmd.extend(["--checkpoint",info["checkpoint"],"--label",name])
            subprocess.run(cmd,check=True,cwd=ROOT)
        assert read(source/"config.json") == cfg and read(source/"split.json") == reserve
        rows = read(source/(name+".json"))
        assert [r["task"] for r in rows]==reserve["eval"]
        policy = plan["base"] if base else info["policy"]
        assert all(r["policy"] == policy for r in rows if "passed" in r)
        studies.append((name,RUN,name))
        primary_run = "scale-zero" if name=="noback" else "scale-full"
        ref = read(ROOT/"runs"/primary_run/("base.json" if base else "post.json"))
        assert [r["task"] for r in ref] == plan["tasks"]
        assert all(r["policy"] == policy for r in ref if "passed" in r)
        combined[name] = {r["task"]:r for r in ref[22:]+rows if "passed" in r}
    compare(studies,"scale-reserve")
    new = plan["new_tasks"]+reserve["eval"]
    assert len(set(new)) == 19
    comparisons = [("base","full"),("base","noback"),("noback","full")]
    stats = {label:summarize_part(combined, tasks, comparisons)
             for label,tasks in [("reserve",reserve["eval"]),("fresh",new)]}
    dest = ROOT/"results/scale-reserve"
    dump(dest/"fresh.json",stats)
    write_csv(dest/"fresh.csv",[dict(task=t,panel="new" if i<10 else "reserve",
        **{k:" ".join(map(str,v[t]["passed"])) if t in v else "" for k,v in combined.items()})
        for i,t in enumerate(new)])
    print("Fresh tasks",stats["fresh"]["common"],"of",len(new))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--offline",action="store_true")
    args=p.parse_args()
    with (ROOT/"runs/.paired.lock").open("a") as lock:
        if not args.offline:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        evaluate(args.offline)
