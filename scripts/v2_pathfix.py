"""Try a dependency-aware order for failing offline intermediate checks.
No edit is changed. Each failed state is discarded before the next attempt.
"""
from collections import Counter
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import time
from mile import sandbox
from mile.guided import GuidedAgent
from pool_controller import checked_grade
from pool_profile import profile as legacy
from v2_local import ROOT, read, lock, write_once, sha256
from v2_limits import REPLAYS, tokenizer, fits
from v2_pathcheck import calls_for
from v2_profile import profile
from v2_selection import assemble
from v2_freeze import task_budget

def retry(row,meta,measure,label):
    t=row["task"]
    budget=task_budget(row)
    tested=ROOT/budget["chosen"]
    plan=read(tested)
    path=REPLAYS/label/(t+".json")
    original=REPLAYS/"path1"/path.name
    with lock("replay-"+t):
        assert read(original)["status"]!="pass" and read(original)["plan"]==sha256(tested)
        if path.exists():
            previous=read(path)
            assert previous["plan"]==sha256(tested)
            return previous["status"]
        expected=read(ROOT/budget["primary"]["path"])["edited"]["results"]
        rec=dict(task=t,attempts=[],order=[],status="error",plan=sha256(tested),tokenizer=meta,
                 edits=plan["edits"],grades=[],initial_failure=sha256(original))
        start=time.monotonic()
        raw=read(ROOT/row["inputs"][0]["path"])
        try:
            assert plan["tokenizer"]==meta
            adapter=legacy if row.get("v1_decision") else profile
            with adapter(row["environment"]),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as d:
                a=GuidedAgent(raw,turns=15,train=False)
                try:
                    calls=calls_for(row,a,plan,tested,d)
                    todo=list(range(len(calls)))
                    if label=="path3":todo.reverse()
                    first=json.loads(calls[0])
                    pos=a.files[first["path"]].index(first["old"])
                    line=1+a.files[first["path"]][:pos].count("\n")
                    a.consume(dict(text=json.dumps(dict(tool="search",query=Path(first["path"]).name))))
                    a.consume(dict(text=json.dumps(dict(tool="read_file",path=first["path"],
                                                        start=max(1,line-3),end=line+6))))
                    while todo:
                        for idx in todo:
                            call=calls[idx]
                            filename=json.loads(call)["path"]
                            saved=(a.files[filename],a.state,len(a.steps),len(a.messages),a.stop)
                            a.consume(dict(text=call))
                            try:
                                if not a.steps[-1]["ok"] or not a.steps[-1]["changed"]:
                                    raise ValueError("exact replacement no longer unique")
                                grade=checked_grade(raw,a.repo)
                            except (sandbox.EnvironmentError,ValueError) as e:
                                rec["attempts"].append(dict(prefix=rec["order"].copy(),index=idx,error=str(e)[:190]))
                                a.files[filename],a.state,steps,messages,a.stop=saved
                                (a.repo/filename).write_bytes(a.files[filename].encode())
                                del a.steps[steps:]
                                del a.messages[messages:]
                                continue
                            rec["grades"].append(dict(state=a.state,rc=grade["rc"],solved=grade["solved"],
                                fixed=grade["fixed"],f2p=grade["f2p"],stable=grade["stable"],p2p=grade["p2p"],
                                log_sha256=grade["log_sha256"],duration=grade["duration"],
                                results_sha256=hashlib.sha256(json.dumps(grade["results"],sort_keys=True).encode()).hexdigest()))
                            rec["order"].append(idx)
                            todo.remove(idx)
                            break
                        else:raise ValueError("No remaining original edit can run next while preserving collection")
                    for name in read(ROOT/row["proof"])["editable"]:
                        assert (Path(d)/"gold"/name).read_bytes()==(a.repo/name).read_bytes()
                    assert grade["solved"] and grade["results"]==expected
                    a.consume(dict(text='{"tool":"submit"}'))
                    rec["tokens"]=measure(a.messages)
                    assert fits(rec)
                    rec["status"]="pass"
                finally:
                    a.close()
        except Exception as exc:
            rec["error"]=type(exc).__name__+": "+str(exc)[:235]
        rec["seconds"]=round(time.monotonic()-start,3)
        write_once(path,rec)
        print(t,rec["status"],rec["order"],rec.get("error",""),flush=True)
        return rec["status"]

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Use assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("--label",choices=("path2","path3"),default="path2")
    label=parser.parse_args().label
    with lock("v2-pathfix"):
        _,pool,_=assemble()
        prev="path1" if label=="path2" else "path2"
        failed={p.stem for p in (REPLAYS/prev).glob("*.json") if read(p)["status"]!="pass"}
        with tokenizer() as (meta,measure):
            print(Counter(retry(r,meta,measure,label) for r in pool if r["task"] in failed))
