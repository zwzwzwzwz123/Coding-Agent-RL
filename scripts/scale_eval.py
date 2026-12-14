"""Freeze, evaluate and verify paired budgets and an update-matched sensitivity analysis."""
from __future__ import annotations

import argparse
import collections
import json
import random
import statistics
import subprocess
import sys
from audit import ROOT, dump, read, trace
from aggregate import compare_rows, reduce_panel
from compare import check_group, compare, write_csv
from checkpoints import sha256
from scale_plan import BRANCHES, lock_json

PLAN = ROOT / "results/scale-study/plan.json"
ARM = {"full":BRANCHES[0],"noback":BRANCHES[1]}
BUDGET_KEYS = ("turns","context","max_new")


def validate_design(conf):
    full = conf["scale-full"]
    assert full["lam"] == .2 and dict(full,lam=0) == conf["scale-zero"]
    assert conf["scale-short"] == dict(full,turns=10,context=8192,max_new=384)
    assert full["split"] == "configs/split-scale.json"
    assert full["eval_k"] == 4 and full["scale_recheck"] and full["stable_test_timings"] and full["stable_repr"]


def freeze(check_only=False):
    cfg = {r:read(ROOT/"configs"/(r+".json")) for r in (*BRANCHES,"scale-short")}
    validate_design(cfg)
    split = read(ROOT/cfg["scale-full"]["split"])
    heads = {}
    for arm,run in ARM.items():
        path = ROOT/"runs"/run
        assert cfg[run] == read(path/"config.json") and read(path/"split.json") == split
        events = [json.loads(s) for s in (path/"events.jsonl").read_text(encoding="utf8").splitlines()]
        assert any(e.get("event")=="completed" and e.get("mode")=="train" and not e.get("first_pass") for e in events)
        heads[arm] = [r for r in read(path/"train.json") if "audit" in r]
        assert heads[arm]
    limit = min(map(len,heads.values()))
    base = heads["full"][0]["policy"]
    assert heads["noback"][0]["policy"] == base
    selected = {}
    for name,items in heads.items():
        def describe(end):
            row = items[end-1]
            return dict(step=end,checkpoint=row["checkpoint"],policy=row["audit"]["policy"],
                        tasks=len({r["task"] for r in items[:end]}),
                        tokens=sum(r["audit"]["trained_tokens"] for r in items[:end]))
        selected[name] = dict(final=describe(len(items)),matched=describe(limit))
    plan = dict(base=base,arms=selected,criterion="last accepted update",matched_step=limit,
                tasks=split["eval"],new_tasks=split["eval"][22:],
                config_digests={k:sha256(ROOT/"configs"/(k+".json")) for k in (*cfg,"scale-retries","split-scale")},
                long={k:cfg["scale-full"][k] for k in BUDGET_KEYS},
                short={k:cfg["scale-short"][k] for k in BUDGET_KEYS})
    if check_only:
        assert read(PLAN) == plan
    else:
        if not PLAN.exists():
            for folder in (*BRANCHES,"scale-short","scale-aligned"):
                for phase in ("base","post","aligned"):
                    assert not list((ROOT/"runs"/folder).glob(f"{phase}-*.json.gz")), "Holdout already started"
        PLAN.parent.mkdir(exist_ok=True,parents=True)
        lock_json(PLAN,plan)
    return plan


def normalized(messages, turns):
    system, issue = messages
    text = system["content"]
    marker = f"{turns} turns"
    assert system["role"]=="system" and issue["role"]=="user" and text.count(marker)==1
    return (text.replace(marker,"<budget> turns"),issue["content"])


def cluster(a,b, repetitions=20000):
    """Resample repositories with replacement, preserving each selected task and all attempts."""
    assert a and [r["task"] for r in a] == [r["task"] for r in b]
    groups = collections.defaultdict(list)
    for x,y in zip(a,b):
        repo = x["task"].rsplit("-",1)[0]
        groups[repo].append(statistics.fmean(y["passed"])-statistics.fmean(x["passed"]))
    blocks = [(sum(v),len(v)) for v in groups.values()]
    rng = random.Random(42)
    stats = []
    for _ in range(repetitions):
        sampled = rng.choices(blocks,k=len(blocks))
        stats.append(sum(d for d,n in sampled)/sum(n for d,n in sampled))
    stats.sort()
    k = int(.025*repetitions)
    return [stats[k], stats[-k-1]]


def summarize_part(rows, order, comparisons):
    panels = {label:[p[t] for t in order if t in p] for label,p in rows.items()}
    complete = [t for t in order if all(t in p for p in rows.values())]
    matched = {label:[p[t] for t in complete] for label,p in rows.items()}
    if not complete:
        raise ValueError("No tasks jointly completed")
    stats = {label:reduce_panel(v) for label,v in matched.items()}
    for label, valid in panels.items():
        stats[label]["failure_imputed_rate"] = sum(sum(r["passed"]) for r in valid)/(4*len(order))
        stats[label]["environment_errors"] = len(order)-len(valid)
        stats[label]["generated"] = sum(r["summary"]["generated"] for r in matched[label])
        stats[label]["turns"] = sum(r["summary"]["turns"] for r in matched[label])
        stats[label]["rollout_seconds"] = sum(r["seconds"] for r in matched[label])
    paired = {}
    for a,b in comparisons:
        record = compare_rows(matched[a],matched[b])
        record["repo_cluster_interval"] = cluster(matched[a],matched[b])
        paired[b+"_minus_"+a] = record
    return dict(intended=len(order),common=len(complete),metrics=stats,paired=paired)


def panels(aligned=False, run_gpu=False):
    plan = freeze(True)
    target = "matched" if aligned else "final"
    name = "scale-matched" if aligned else "scale-study"
    root = ROOT/"results"/name
    root.mkdir(exist_ok=True,parents=True)
    models = {"base":("scale-full","base",plan["base"])}
    for label, run in ARM.items():
        info = plan["arms"][label]
        checkpoint = info[target]
        if checkpoint != info["final"]:
            run,phase = "scale-aligned","aligned"
            if run_gpu:
                cmd = [sys.executable,"-u","-m","mile.run","--run",run,
                       "--config","configs/scale-full.json","--mode","post",
                       "--label",phase,"--checkpoint",checkpoint["checkpoint"]]
                subprocess.run(cmd,cwd=ROOT,check=True)
        else:
            phase = "post"
        models[label]=(run,phase,checkpoint["policy"])
    compare([(arm,r,p) for arm,(r,p,_) in models.items()],name+"-long")
    if not aligned:
        models["short"] = ("scale-short","base",plan["base"])
    series, details, issues, failures = {}, [], {}, []
    for label,(run,phase,policy) in models.items():
        src = ROOT/"runs"/run
        cfg = read(src/"config.json")
        ref = "scale-full" if run=="scale-aligned" else run
        assert cfg == read(ROOT/"configs"/(ref+".json"))
        assert read(src/"split.json") == read(ROOT/cfg["split"])
        series[label]={}
        entries = read(src/(phase+".json"))
        assert [r["task"] for r in entries] == plan["tasks"]
        for i,r in enumerate(entries):
            if "environment_error" in r:
                failures.append(dict(model=label,**r))
                continue
            assert r["seed"] == cfg["eval_seed"] + i*100
            g = trace(src/(r["name"]+".json.gz"))
            assert r["policy"] == policy and g["summary"]==r["summary"]
            attempts, prompt = check_group(g,r,cfg,policy)
            shared = normalized(prompt,cfg["turns"])
            assert shared == issues.setdefault(r["task"],shared)
            details.extend(dict(model=label,**row) for row in attempts)
            series[label][r["task"]] = r
    comparisons = [("base","full"),("base","noback"),("noback","full")]
    if not aligned:
        comparisons.append(("short","base"))
    strata = {"all":plan["tasks"],"original":plan["tasks"][:22],"new":plan["new_tasks"]}
    result = {s:summarize_part(series,tasks,comparisons) for s,tasks in strata.items()}
    result.update(models=models,environment_errors=failures,criterion=target)
    tasks=[]
    for task in plan["tasks"]:
        item = dict(task=task,partition="new" if task in plan["new_tasks"] else "original")
        for label,records in series.items():
            row = records.get(task)
            item[label] = sum(row["passed"]) if row else None
            item[label+"_attempts"] = " ".join(map(str,row["passed"])) if row else ""
        tasks.append(item)
    write_csv(root/"tasks.csv",tasks)
    write_csv(root/"attempts.csv",details)
    dump(root/"summary.json",result)
    print(name,{k:round(v["avg_rate"],5) for k,v in result["all"]["metrics"].items()})
    return result


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["freeze","summarize","matched","verify-matched"])
    a = p.parse_args()
    if a.action=="freeze":
        print("Checkpoints locked",freeze()["arms"])
    else:
        panels(aligned=a.action!="summarize",run_gpu=a.action=="matched")
