"""Recover the full parameterized identities, then exercise the hidden-only guard on real tasks."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import tempfile

from mile import agent, sandbox, target_identity as identity, validity
from mile.guided import GuidedAgent
from pool_local import ROOT, read, sha256, write_once
from pytest_id_audit import suspect
from v2_controller import enter, FINAL
from v2_pathcheck import calls_for


def examine(row, folder):
    task = read(ROOT/row["inputs"][0]["path"])
    keys = task["FAIL_TO_PASS"] + task["PASS_TO_PASS"]
    if not any(suspect(k) for k in keys):
        return None
    path = folder/(row["task"]+".json")
    observation = read(path)
    aliases, failures = {}, {}
    for phase, state in observation.items():
        assert set(state["lines"]) == set(keys) and state["rc"] == int(phase != "gold")
    for key in keys:
        names = sorted(l.removeprefix("PASSED ") for l in observation["gold"]["lines"][key])
        a, b, c = [identity.identify(observation[phase]["lines"][key],names)
                   for phase in ("base","gold","reset")]
        assert a == c and set(b.values()) == {"PASSED"}
        assert ("FAILED" in a.values()) == (key in task["FAIL_TO_PASS"])
        if names != [key]:
            aliases[key] = names
        if key in task["FAIL_TO_PASS"] and len(names)>1:
            failures[key] = [n for n,v in a.items() if v == "FAILED"]
    assert aliases
    if not failures:
        for phase in observation.values():
            log = "\n".join(s for lines in phase["lines"].values() for s in lines)
            identity.verify_log(log, task, aliases)
    return dict(aliases=aliases, ambiguous_f2p=failures, commit=row["base_commit"],
                reports=sha256(path), logs={k:v["sha256"] for k,v in observation.items()})


def verify(inputs):
    r, record, dest, orders = inputs
    task = read(ROOT/r["inputs"][0]["path"])
    t = r["task"]
    aliases = record["aliases"] if record else {}
    if record and record["ambiguous_f2p"]:
        return t, dict(status="quarantine")
    with enter(r), identity.hidden_only(task,aliases), tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
        a = GuidedAgent(task, turns=15, train=False)
        stages = []
        try:
            expected = read(ROOT/r["inputs"][2]["path"])["checks"][0]
            base = sandbox.grade(task,a.repo)
            validity.require_base(task,base,expected)
            stages.append(base["log_sha256"])
            if record:
                path = ROOT/r["tool_budget"]["chosen"]
                calls = calls_for(r,a,read(path),path,tmp)
                track = read(ROOT/r["path_evidence"]["chosen"])
                order=orders.get(t,track["order"])
                assert sorted(order)==list(range(len(calls)))
                for idx,prev in zip(order,track["grades"],strict=True):
                    a.consume(dict(text=calls[idx]))
                    assert a.steps[-1]["ok"] and a.steps[-1]["changed"]
                    grade = sandbox.grade(task,a.repo)
                    if t not in orders:
                        assert a.state==prev["state"]
                        assert all(grade[k]==prev[k] for k in ("fixed","stable","rc","solved"))
                    assert not validity.contract_error(task,grade)
                    stages.append(grade["log_sha256"])
                assert grade["solved"] and a.state==track["grades"][-1]["state"]
            result = dict(status="pass",base=stages[0],checked_edits=stages[1:])
        except Exception as exc:
            result = dict(status="failed",phase=len(stages),kind=type(exc).__name__,message=str(exc)[:300])
            print(t,result,flush=True)
        finally:
            a.close()
    if t in orders:
        result["order"]=orders[t]
    write_once(dest/(t+".json"),result)
    return t,result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True,help="Output of pytest_id_audit.py")
    parser.add_argument("--checks",type=Path,help="Directory for the per-task CPU controls")
    parser.add_argument("--out",type=Path,help="Publish the verified report only after all controls")
    parser.add_argument("--reuse",action="store_true",help="Read prior local checks from --checks")
    parser.add_argument("--orders",type=Path,help="Recheck only earlier failed paths in a separate directory")
    args=parser.parse_args()
    if not __debug__ or (args.out and not args.checks):
        raise RuntimeError("Assertions and real CPU checks are required")
    rows=[r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"]
    inspected={r["task"]:entry for r in rows if (entry:=examine(r,args.source))}
    rejected=sorted(t for t,x in inspected.items() if x["ambiguous_f2p"])
    print("aliases",len(inspected),"excluded",rejected,flush=True)
    if not args.checks:
        return
    if args.reuse:
        results={r["task"]:read(args.checks/(r["task"]+".json")) for r in rows if r["task"] not in rejected}
    else:
        with ProcessPoolExecutor(2) as workers:
            inputs=[(r,inspected.get(r["task"]),args.checks,{}) for r in rows]
            results={}
            for i,(t,res) in enumerate(workers.map(verify,inputs),1):
                if t not in rejected:
                    results[t]=res
                if i%20==0:
                    print("checked",i,flush=True)
    counts=Counter(r["status"] for r in results.values())
    print(counts,flush=True)
    if args.orders:
        orders=read(args.orders)
        for row in rows:
            t=row["task"]
            if t not in results or results[t]["status"]=="pass":
                continue
            assert t in orders and t in inspected
            initial=results[t]
            alt=args.checks/"alternate"
            if args.reuse and (alt/(t+".json")).exists():
                fresh=read(alt/(t+".json"))
                assert fresh["order"]==orders[t]
            else:
                _,fresh=verify((row,inspected[t],alt,orders))
            results[t]=dict(fresh,prior=initial)
        counts=Counter(r["status"] for r in results.values())
        print("after order recheck",counts,flush=True)
    assert counts=={"pass":len(rows)-len(rejected)}
    for task,data in results.items():
        assert len(data["base"])==64
        if task in inspected:
            row=next(r for r in rows if r["task"]==task)
            assert len(data["checked_edits"])==row["path_evidence"]["collected"]
    summary=dict(aliases=len(inspected),quarantine=rejected,verified=len(results),
                 guarded_edits=sum(len(x["checked_edits"]) for x in results.values()),
                 grouped_p2p_tasks=[t for t,x in inspected.items() if t not in rejected
                                     and any(len(ms)>1 for ms in x["aliases"].values())])
    print(summary,flush=True)
    if args.out:
        scripts=[Path(__file__).resolve(),ROOT/"scripts/pytest_id_audit.py",ROOT/"mile/target_identity.py"]
        write_once(args.out,dict(v2=sha256(FINAL/"lock.json"),summary=summary,inspected=inspected,
                                verification=results,source={p.relative_to(ROOT).as_posix():sha256(p) for p in scripts}))


if __name__=="__main__":
    main()
