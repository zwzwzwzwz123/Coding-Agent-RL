"""Assess evidence absent from legacy trace summaries, with the original scale sandboxes.

Check full pytest names for tasks with ambiguous upstream keys. Never infer an
unlogged historical verdict from the replay or change a historical advantage.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from mile import sandbox, target_identity as identity
from mile.guided import GuidedAgent
from pool_local import ROOT, read, sha256, write_once
from pytest_id_audit import suspect
from scale_manifest import verify


def log_for(task, repo, gold=False):
    with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
        dest=Path(tmp)/"repo"
        shutil.copytree(repo,dest)
        if gold:
            sandbox.apply_patch(dest,task["patch"])
        sandbox.apply_patch(dest,task["test_patch"])
        rc,log,_=sandbox.run_tests(dest,sandbox.test_args(task))
        return rc,log


def check_one(task, check):
    keys=task["FAIL_TO_PASS"]+task["PASS_TO_PASS"]
    t=task["instance_id"]
    original=GuidedAgent(task,turns=15,train=False)
    try:
        rc,log=log_for(task,original.repo,True)
        assert rc==0
        names={k:sorted(l.removeprefix("PASSED ") for l in v) for k,v in identity.reported(log,set(keys)).items()}
        assert set(keys)==set(names)
        aliases={k:v for k,v in names.items() if v!=[k]}
        ambiguous={k:len(v) for k,v in aliases.items() if k in task["FAIL_TO_PASS"] and len(v)>1}
        states={}
        def compare(actor,historical):
            if actor.state not in states:
                rc,log=log_for(task,actor.repo)
                observed=sandbox.grader.parse_log_pytest(log)
                try:
                    identity.verify_log(log,task,aliases)
                    verdict="pass"
                except ValueError as exc:
                    verdict=str(exc) if rc in (0,1) else "aborted"
                states[actor.state]=dict(rc=rc,sha256=hashlib.sha256(log.encode()).hexdigest(),
                    guard=verdict,results={k:observed.get(k,"MISSING") for k in keys})
            current=states[actor.state]
            assert current["rc"]==historical["rc"] and current["results"]==historical["results"],(t,actor.state)
            return current["guard"]
        base=compare(original,check["checks"][0])
    finally:
        original.close()
    groups=[]
    for arm in ("full","zero"):
        root=ROOT/"runs"/("scale-"+arm)
        for event in read(root/"train.json"):
            if event["task"]!=t:
                continue
            trace=root/(event["name"]+".json.gz")
            with gzip.open(trace,"rt") as f:
                group=json.load(f)
            attempts=[]
            for tr in group["trajectories"]:
                a=GuidedAgent(task, turns=15,train=False)
                seen=[]
                try:
                    for s in tr["steps"]:
                        assert a.state==s["before"]
                        if s["changed"]:
                            assert a.act(s["text"])["ok"] and a.state==s["after"]
                            seen.append(compare(a,s["probe"]))
                    assert a.state==tr["state"]
                    seen.append(compare(a,tr["final"]))
                finally:
                    a.close()
                attempts.append(seen)
            groups.append(dict(name=event["name"],arm=arm,trace=sha256(trace),
                               updated="audit" in event,checks=attempts))
    print(t,base,len(states),Counter(s["guard"] for s in states.values()),flush=True)
    return dict(commit=task["base_commit"],archive=check["sha256"],base=base,ambiguous=ambiguous,
                grouped_p2p=sum(len(v)>1 for k,v in aliases.items() if k in task["PASS_TO_PASS"]),
                groups=groups,states={k:{x:y for x,y in v.items() if x!="results"} for k,v in states.items()})


def main():
    if not __debug__ or sandbox.CACHE!=Path.home()/".local/share/swe-mile-scale":
        raise RuntimeError("Requires isolated original scale sandbox and assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    checks={}
    for t in read(ROOT/"runs/scale-full/split.json")["train"]:
        task=read(ROOT/f"data/raw/{t}.json")
        if any(suspect(k) for k in task["FAIL_TO_PASS"]+task["PASS_TO_PASS"]):
            q=read(ROOT/f"data/scale/recheck/{t}.json")
            verify(t,task,q)
            checks[t]=check_one(task,q)
    write_once(args.out,dict(tasks=checks,script=sha256(Path(__file__)),guard=sha256(ROOT/"mile/target_identity.py")))


if __name__=="__main__":
    main()
