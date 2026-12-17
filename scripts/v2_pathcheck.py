"""Can the frozen grading wrapper collect every intermediate source state?
No model, rollouts or optimization. Public observations are not used for grading.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import time
from mile import sandbox
from mile.guided import GuidedAgent
from pool_controller import checked_grade
from pool_profile import profile as legacy
from v2_local import ROOT, STORE, read, lock, write_once, sha256
from v2_profile import profile
from v2_replay import edit_sequence
from v2_limits import REPLAYS, list_insertion, subset
from v2_selection import assemble
from v2_freeze import task_budget

def calls_for(row,a,q,path,d):
    ref=Path(d)/"gold"
    shutil.copytree(a.repo,ref)
    raw=read(ROOT/row["inputs"][0]["path"])
    plan=q["scope"]
    sandbox.apply_patch(ref,subset(raw["patch"],plan) if plan else raw["patch"])
    seq=[]
    for name in read(ROOT/row["proof"])["editable"]:
        method=list_insertion if path.parent.name=="compact5" and name.endswith("/schema.py") else edit_sequence
        seq.extend(method(name,a.files[name],(ref/name).read_bytes().decode(),q["merge"]))
    assert [hashlib.sha256(s.encode()).hexdigest() for s in seq]==q["action_hashes"]
    return seq

def replay(job):
    row,label,order=job
    t=row["task"]
    budget=task_budget(row)
    tested=ROOT/budget["chosen"]
    plan=read(tested)
    path=REPLAYS/label/(t+".json")
    with lock("replay-"+t):
        if path.is_file():
            previous=read(path)
            assert previous["plan"]==sha256(tested) and (order is None or previous["order"]==order)
            return previous["status"]
        seq=list(range(plan["edits"])) if order is None else order
        assert sorted(seq)==list(range(plan["edits"]))
        primary=read(ROOT/budget["primary"]["path"])
        data=dict(task=t,status="error",plan=sha256(tested),order=seq,grades=[])
        start=time.monotonic()
        try:
            adapter=legacy if row.get("v1_decision") else profile
            raw=read(ROOT/row["inputs"][0]["path"])
            with adapter(row["environment"]),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as d:
                a=GuidedAgent(raw,turns=15,train=False)
                try:
                    calls=calls_for(row,a,plan,tested,d)
                    for idx in seq:
                        call=calls[idx]
                        response=a.act(call)
                        assert response["valid"] and response["ok"] and response["changed"],"invalid edit"
                        grade=checked_grade(raw,a.repo)
                        data["grades"].append(dict(state=a.state,rc=grade["rc"],solved=grade["solved"],
                            fixed=grade["fixed"],f2p=grade["f2p"],stable=grade["stable"],p2p=grade["p2p"],
                            log_sha256=grade["log_sha256"],duration=grade["duration"],
                            results_sha256=hashlib.sha256(json.dumps(grade["results"],sort_keys=True).encode()).hexdigest()))
                    assert grade["solved"] and grade["results"]==primary["edited"]["results"]
                    data["status"]="pass"
                finally:
                    a.close()
        except Exception as exc:
            data["error"]=type(exc).__name__+": "+str(exc)[:240]
        data["seconds"]=round(time.monotonic()-start,3)
        write_once(path,data)
        print(t,data["status"],len(data["grades"]),len(seq),data.get("error",""),flush=True)
        return data["status"]

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Use assertions")
    import re
    ap=argparse.ArgumentParser()
    ap.add_argument("--workers",type=int,choices=(1,2,3),default=2)
    ap.add_argument("--limit",type=int)
    ap.add_argument("--label",default="path1")
    ap.add_argument("--orders",type=Path)
    args=ap.parse_args()
    assert re.fullmatch("path[0-9]+",args.label)
    orders=read(args.orders) if args.orders else {}
    with lock("v2-pathcheck"):
        _,pool,_=assemble()
        jobs=[(r,args.label,orders.get(r["task"])) for r in pool if not orders or r["task"] in orders]
        if orders:assert len(jobs)==len(orders)
        jobs=jobs[:args.limit]
        with ProcessPoolExecutor(args.workers) as workers:
            print(Counter(workers.map(replay,jobs)))
