"""Freeze paired online plans without reading a single held-out model score."""
from __future__ import annotations
import argparse
import hashlib
import json
from collections import Counter
import statistics

from audit import ROOT, read, dump, trace
from compare import write_csv

BRANCHES = ("scale-full", "scale-zero")


def lock_json(path, value):
    if path.exists():
        if read(path) != value:
            raise RuntimeError(f"Existing plan differs from computed plan at {path}")
    else:
        staging = path.with_suffix(".tmp")
        dump(staging, value)
        staging.replace(path)


def configs(chosen, lr, k, seed):
    preset = read(ROOT/"configs"/f"dev-{chosen}.json")
    assert preset["scaffold"] == chosen and preset["scale_recheck"]
    common = dict(preset, split="configs/split-scale.json",seed=seed,eval_seed=824321,
                  lr=lr,k=k,passes=2,max_updates=120,paired_retries="configs/scale-retries.json",
                  stable_repr=True)
    return {"scale-full":dict(common, lam=.2),
            "scale-zero":dict(common, lam=0),
            "scale-short":dict(common, turns=10,context=8192,max_new=384)}


def freeze(lr, k, seed):
    selection = read(ROOT/"results/scale-dev/selection.json")
    chosen = selection["chosen"]
    for name, value in configs(chosen,lr,k,seed).items():
        lock_json(ROOT/"configs"/(name+".json"),value)
    print("Frozen",chosen,"learning rate",lr,"group size",k,"seed",seed)


def fingerprint(rows):
    keys = ("task","name","seed","policy","resolution","checkpoint")
    data = [{k:r[k] for k in keys if k in r} for r in rows]
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def features(root, entry):
    """Only the training status, actual edits and verifier results inform replay priority."""
    g = trace(root/(entry["name"]+".json.gz"))
    assert g["mode"] == "train" and g["task"] == entry["task"]
    assert g["summary"] == entry["summary"]
    candidates = []
    edits = 0
    for t in g["trajectories"]:
        edited = False
        for s in t["steps"]:
            if "probe" in s:
                p = s["probe"]
                edited = True
                candidates.append(p["fixed"]/p["f2p"])
        edits += int(edited)
    return dict(updated="audit" in entry, solved=g["summary"]["solved"], edited=edits,
                best=max(candidates,default=0.),easy=g["resolution"] in ("easy","passed_uniform"))


def priority(left, right, index):
    """Symmetric curriculum. Never consult development or held-out outcomes here."""
    rows = (left,right)
    sides = sum(m["updated"] for m in rows)
    repaired = max(m["best"] for m in rows)
    edited = sum(m["edited"] for m in rows)
    if all(m["easy"] for m in rows):
        tier = 5
    elif sides == 1:
        tier = 0
    elif not sides and repaired:
        tier = 1
    elif sides == 2:
        tier = 2
    elif edited:
        tier = 3
    else:
        tier = 4
    return tier, -repaired, -edited, index


def retries(limit):
    first, cfg, timings = {}, {}, []
    original = read(ROOT/"configs/split-scale.json")["train"]
    if not 0 <= limit <= len(original):
        raise ValueError("Invalid retry count")
    for branch in BRANCHES:
        root = ROOT/"runs"/branch
        cfg[branch] = read(root/"config.json")
        first[branch] = [r for r in read(root/"train.json") if not r["epoch"]]
        assert [r["task"] for r in first[branch]] == original, "Check incomplete first-round groups"
        timings.extend(r["seconds"]+r.get("audit",{}).get("seconds",0) for r in first[branch])
    full,zero = (cfg[b] for b in BRANCHES)
    assert full["lam"] == .2 and dict(full,lam=0)==zero
    diagnostics = []
    for i,t in enumerate(original):
        left,right = [features(ROOT/"runs"/b, first[b][i]) for b in BRANCHES]
        key = priority(left,right,i)
        diagnostics.append(dict(task=t,key=key,tier=key[0],full=left,zero=right))
    diagnostics.sort(key=lambda r:r["key"])
    active = [r["task"] for r in diagnostics if r["tier"] != 5][:limit]
    plan = dict(train=original,seed=full["seed"],tasks=active,
                first_round={b:fingerprint(first[b]) for b in BRANCHES})
    stats = dict(tiers=Counter(r["tier"] for r in diagnostics), seconds_mean=statistics.fmean(timings),
                 seconds_median=statistics.median(timings),seconds_p90=statistics.quantiles(timings,n=10)[-1],
                 requested=limit,selected=len(active))
    print(stats)
    return plan,stats,diagnostics


def write_retries(limit):
    plan,stats,rows = retries(limit)
    lock_json(ROOT/"configs/scale-retries.json",plan)
    dest = ROOT/"results/scale-dev"
    dump(dest/"retry-cost.json",stats)
    write_csv(dest/"retry-order.csv",[
        dict(task=r["task"],tier=r["tier"],chosen=int(r["task"] in plan["tasks"]),
             **{key+"_"+k:v for key in ("full","zero") for k,v in r[key].items()})
        for r in rows])


def verify_training():
    plans = read(ROOT/"configs/scale-retries.json")
    repeat,stats,_ = retries(len(plans["tasks"]))
    assert repeat == plans
    for name in BRANCHES:
        src = ROOT/"runs"/name
        cfg = read(src/"config.json")
        assert cfg == read(ROOT/"configs"/(name+".json"))
        assert read(src/"retry-plan.manifest") == plans
        history = read(src/"train.json")
        assert [r["task"] for r in history] == plans["train"] + plans["tasks"]
        for n,r in enumerate(history):
            ep = int(n >= len(plans["train"]))
            idx = plans["train"].index(r["task"])
            assert r["epoch"] == ep and r["seed"] == cfg["seed"] + ep*10000 + idx*100
            assert r["summary"]["n"] == cfg["k"]
            assert ("audit" in r) == (r["resolution"] == "mixed")
    print("Both scale arms matched the shared task and seed order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action",required=True)
    base = sub.add_parser("freeze")
    base.add_argument("--lr",type=float,default=5e-5)
    base.add_argument("--k",type=int,default=6)
    base.add_argument("--seed",type=int,default=314159)
    sub.add_parser("cost")
    retry = sub.add_parser("retries")
    retry.add_argument("--count",type=int,required=True)
    sub.add_parser("verify")
    a = parser.parse_args()
    if a.action=="freeze":
        freeze(a.lr,a.k,a.seed)
    if a.action=="cost":
        retries(60)
    if a.action=="retries":
        write_retries(a.count)
    if a.action=="verify":
        verify_training()
