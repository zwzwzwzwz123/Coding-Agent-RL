"""Counterfactual CPU rechecks for every ambiguous scale trajectory, plus syntax controls.

Use only logged edits in a fresh sandbox. These findings never relabel an attempt.
"""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import platform
from mile import sandbox
from mile.guided import GuidedAgent
from mile.validity import EXCEPTION, require_base
from pool_local import ROOT, read, sha256, write_once
from pool_fingerprint import tree
from scale_manifest import verify


def observed(p):
    labels=EXCEPTION.findall(p["diagnostic"])
    return (p["rc"],p["results"],labels[-1] if labels else None)


def run_one(arm, group, attempt):
    task=group["task"]
    raw=read(ROOT/f"data/raw/{task}.json")
    check=read(ROOT/f"data/scale/recheck/{task}.json")
    verify(task,raw,check)
    source=ROOT/"runs"/("scale-"+arm)/(group["name"]+".json.gz")
    assert sha256(source)==group["sha256"]
    with gzip.open(source,"rt") as f:
        r=json.load(f)["trajectories"][attempt["slot"]-1]
    a=GuidedAgent(raw,turns=15,train=False)
    def baseline(actor):
        grade=sandbox.grade(raw,actor.repo)
        require_base(raw,grade,check["checks"][0])
        return grade["log_sha256"]
    def reproduce(probe):
        current=sandbox.grade(raw,a.repo)
        return dict(state=a.state,rc=current["rc"],missing=len(current["missing"]),
                    exception=observed(current)[-1],same_as_history=observed(current)==observed(probe),
                    log_sha256=current["log_sha256"])
    out=dict(arm=arm,name=group["name"],slot=attempt["slot"],task=task,
             category=attempt["category"],trace_sha256=group["sha256"],
             commit=raw["base_commit"],archive=check["sha256"],interrupted=[])
    try:
        out["baseline"]=baseline(a)
        for turn,s in enumerate(r["steps"],1):
            assert a.state==s["before"]
            if s["changed"]:
                assert a.act(s["text"])["ok"] and a.state==s["after"]
                if turn in attempt["strict_bad_turns"]:
                    out["interrupted"].append(dict(turn=turn,**reproduce(s["probe"])))
        assert a.state==r["state"]
        out["terminal"]=reproduce(r["final"])
    finally:
        a.close()
    restored=GuidedAgent(raw,turns=15,train=False)
    try:
        out["reset"]=baseline(restored)
    finally:
        restored.close()
    print(arm,out["name"],out["slot"],len(out["interrupted"]),
          all(x["same_as_history"] for x in out["interrupted"]+[out["terminal"]]),flush=True)
    return out


def main():
    if not __debug__ or sandbox.CACHE != Path.home()/".local/share/swe-mile-scale":
        raise RuntimeError("Use the original scale sandbox and Python assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups",type=Path)
    parser.add_argument("output",type=Path)
    args=parser.parse_args()
    requirements=sha256(ROOT/"requirements-scale.txt")
    assert requirements==read(ROOT/"results/scale-data/summary.json")["dependencies_sha256"]
    results=[]
    for arm in ("full","zero"):
        for g in read(args.groups/f"groups-{arm}.json"):
            for a in g["attempts"]:
                if a["category"]=="unknown" or (arm=="full" and (g["name"],a["slot"]) in {
                        ("train-00-001-more-itertools__more-itertools-412",5),
                        ("train-00-053-wtforms__wtforms-808",2)}):
                    results.append(run_one(arm,g,a))
    edits=[x for r in results for x in r["interrupted"]]
    summary=dict(python=platform.python_version(),requirements=requirements,
                 dependencies=tree(sandbox.CACHE/"deps"),bwrap=sha256(sandbox.CACHE/"usr/bin/bwrap"),
                 categories=dict(Counter(r["category"] for r in results)),states=len(edits),
                 matching_edits=sum(x["same_as_history"] for x in edits),
                 matching_terminals=sum(r["terminal"]["same_as_history"] for r in results),
                 controls=len(results)*2, decisions_changed=0)
    write_once(args.output,dict(summary=summary,rechecks=results))
    print(summary)


if __name__=="__main__":
    main()
