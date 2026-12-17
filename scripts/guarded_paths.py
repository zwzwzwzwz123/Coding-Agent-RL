"""Verify whether locked v2 edit paths are still usable under the new, narrower evidence rule.

For a plain, unambiguous target, a SHA256 match to a binary status vector proves
that the old event contained no ERROR, XPASS, etc. Otherwise replay in an isolated
copy. Orders supplied explicitly must use exactly the same locked edit calls.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import itertools
import json
import math
from pathlib import Path
import tempfile

from mile import sandbox, target_identity, validity
from mile.guided import GuidedAgent
from pool_local import ROOT, read, sha256, write_once
from target_contract import examine
from v2_controller import enter, FINAL
from v2_limits import tokenizer, fits
from v2_pathcheck import calls_for


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def binary(raw,g):
    f,p=raw["FAIL_TO_PASS"],raw["PASS_TO_PASS"]
    if math.comb(len(f),g["fixed"])*math.comb(len(p),g["stable"])>600:
        return False
    fs=itertools.combinations(f,g["fixed"])
    ps=itertools.combinations(p,g["stable"])
    for a,b in itertools.product(fs,ps):
        ok=set(a+b)
        if digest({k:"PASSED" if k in ok else "FAILED" for k in f+p})==g["results_sha256"]:
            return True
    return False


def confirm(job):
    r,identities,orders=job
    t=r["task"]
    raw=read(ROOT/r["inputs"][0]["path"])
    record=read(ROOT/r["path_evidence"]["chosen"])
    path=ROOT/r["tool_budget"]["chosen"]
    plan=read(path)
    order=orders.get(t,record["order"])
    assert sorted(order)==list(range(len(record["grades"])))
    required=[i for i,g in enumerate(record["grades"]) if t in orders or not binary(raw,g)]
    result=dict(status="pass",task=t,order=order,original=sha256(ROOT/r["path_evidence"]["chosen"]),
                inputs=sha256(path),live=required,checks=[])
    if not required:
        return result
    with enter(r),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
        a=GuidedAgent(raw,turns=15,train=False)
        try:
            calls=calls_for(r,a,plan,path,tmp)
            first=json.loads(calls[0])
            content=a.files[first["path"]]
            line=content[:content.index(first["old"])].count("\n")+1
            a.consume(dict(text=json.dumps(dict(tool="search",query=Path(first["path"]).name))))
            a.consume(dict(text=json.dumps(dict(tool="read_file",path=first["path"],start=max(1,line-3),end=line+6))))
            assert a.steps[1]["ok"]
            for i,idx in enumerate(order):
                a.consume(dict(text=calls[idx]))
                s=a.steps[-1]
                if not (s["valid"] and s["ok"] and s["changed"]):
                    return dict(result,status="order-conflict",at=i)
                g=record["grades"][i]
                if t not in orders:
                    assert a.state==g["state"]
                if i not in required:
                    continue
                with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as dest:
                    import shutil
                    shadow=Path(dest)/"repo"
                    shutil.copytree(a.repo,shadow)
                    sandbox.apply_patch(shadow,raw["test_patch"])
                    rc,log,_=sandbox.run_tests(shadow,sandbox.test_args(raw))
                obs=sandbox.grader.parse_log_pytest(log)
                f,p=raw["FAIL_TO_PASS"],raw["PASS_TO_PASS"]
                observed={k:obs.get(k,"MISSING") for k in f+p}
                fixed=sum(observed[k]=="PASSED" for k in f)
                stable=sum(observed[k]=="PASSED" for k in p)
                solved=fixed==len(f) and stable==len(p)
                result["checks"].append(dict(index=i,state=a.state,rc=rc,results_sha256=digest(observed),
                    log_sha256=hashlib.sha256(log.encode()).hexdigest(),statuses=Counter(observed.values()),
                    solved=solved,fixed=fixed,stable=stable))
                if t not in orders and (digest(observed)!=g["results_sha256"] or rc!=g["rc"]):
                    return dict(result,status="drift",at=i)
                try:
                    target_identity.verify_log(log,raw,identities)
                except ValueError as exc:
                    return dict(result,status=str(exc),at=i)
                if rc!=int(not solved):
                    return dict(result,status="rc_mismatch",at=i)
            assert a.state==record["grades"][-1]["state"]
            a.consume(dict(text='{"tool":"submit"}'))
            assert a.stop=="submit"
            if t in orders:
                with tokenizer() as (meta,measure):
                    assert meta==plan["tokenizer"]
                    tokens=measure(a.messages)
                    assert fits(dict(edits=len(calls),tokens=tokens))
                    result["tokens"]=tokens
                assert result["checks"][-1]["solved"]
        finally:
            a.close()
    return result


def main():
    if not __debug__:
        raise RuntimeError("requires assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",required=True,type=Path)
    p.add_argument("--orders",type=Path)
    p.add_argument("--out",required=True,type=Path)
    args=p.parse_args()
    orders=read(args.orders) if args.orders else {}
    rows=[r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"]
    jobs=[]
    for r in rows:
        if orders and r["task"] not in orders:
            continue
        item=examine(r,args.source)
        if item and item["ambiguous_f2p"]:
            continue
        jobs.append((r,item["aliases"] if item else {},orders))
    if orders:
        assert len(jobs)==len(orders)
    results={}
    with ProcessPoolExecutor(2) as pool:
        for r in pool.map(confirm,jobs):
            if r["status"]!="pass" or orders:
                print(r["task"],r["status"],r.get("at"),[x["statuses"] for x in r["checks"]][-1:],flush=True)
            results[r["task"]]=r
    summary=dict(tasks=len(results),actual_checks=sum(len(v["checks"]) for v in results.values()),
        statuses=Counter(r["status"] for r in results.values()),
        vector_matches=sum(len(v["order"])-len(v["live"]) for v in results.values()))
    write_once(args.out,dict(script=sha256(Path(__file__)),v2=sha256(FINAL/"lock.json"),summary=summary,tasks=results))
    print(summary)


if __name__=="__main__":
    main()
