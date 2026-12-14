"""Evaluate at the smaller update count of each pair, without looking at the outcome."""
from __future__ import annotations
import argparse
import fcntl
import json
from pathlib import Path
import subprocess
import sys

from audit import ROOT, read, dump
from compare import compare
from aggregate import aggregate


def plan(seed):
    steps = {}
    for model in ("full","noback"):
        src = ROOT/"runs"/(model+seed)
        history = read(src/"train.json")
        events = [json.loads(line) for line in (src/"events.jsonl").read_text().splitlines()]
        assert any(r.get("event")=="completed" and r["mode"] in ("train","all") for r in events)
        steps[model] = [e for e in history if "audit" in e]
    limit = min(len(s) for s in steps.values())
    assert limit > 0
    return dict(seed=seed,updates=limit,arms={k:dict(updates=len(s),checkpoint=s[limit-1]["checkpoint"],
        policy=s[limit-1]["audit"]["policy"],trained_tokens=sum(e["audit"]["trained_tokens"] for e in s[:limit]))
        for k,s in steps.items()})


def execute(seed, offline):
    settings = plan(seed)
    out = "matched"+seed
    root = ROOT/"results"/(out+"-all")
    root.mkdir(parents=True,exist_ok=True)
    dump(root/"plan.json",settings)
    for extra in (False,True):
        models = [("base","extra01" if extra else "full01","base")]
        for name, arm in settings["arms"].items():
            if arm["updates"] == settings["updates"]:
                run = "extra"+seed if extra else name+seed
                phase = name if extra else "post"
            else:
                run = ("matchedextra" if extra else "matched")+seed
                phase = "aligned"
                if not offline:
                    config = "configs/extra.json" if extra else "configs/full.json"
                    cmd = [sys.executable,"-u","-m","mile.run","--run",run,"--config",config,
                           "--mode","post","--checkpoint",arm["checkpoint"],"--label",phase]
                    print("running"," ".join(cmd),flush=True)
                    subprocess.run(cmd,cwd=ROOT,check=True)
            rows=read(ROOT/"runs"/run/(phase+".json"))
            assert all(r.get("policy")==arm["policy"] for r in rows if "environment_error" not in r)
            models.append((name,run,phase))
        compare(models,out+("-extra" if extra else ""))
    aggregate(out)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("seeds",nargs="+",choices=["01","02"])
    p.add_argument("--offline",action="store_true")
    a=p.parse_args()
    with (ROOT/"runs/.paired.lock").open("a") as lock:
        if not a.offline:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for seed in a.seeds:
            execute(seed,a.offline)
