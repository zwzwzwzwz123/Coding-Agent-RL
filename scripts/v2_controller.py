"""Validate a frozen local v2 release. The default path never starts a policy worker."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import os
from pathlib import Path
import sys

from mile import agent, run, sandbox
from mile.guided import GuidedAgent
from next_pool import shard
from pool_controller import checked_grade, check_file
from pool_freeze import CONFIG, PARTS, digest, exclusions, keys, repo
from pool_profile import profile as legacy
from pool_proof import audit
from v2_fingerprint import check
from v2_profile import profile
from v2_freeze import (FINAL, OVERLAY, SIZE, CAP, LEGACY_LOCK, verify_legacy, configs, arm_order,
                       evidence_summary, task_budget, path_evidence)
from v2_local import ROOT, ARCH, read, sha256, lock

def adapter(row):
    assert row["adapter"]==("v1" if "v1_decision" in row else "v2")
    return legacy if row["adapter"]=="v1" else profile

def enter(row):
    return adapter(row)(row["environment"],OVERLAY)

def smoke_one(row):
    with enter(row):
        raw=agent.load_task(row["task"])
        inst=GuidedAgent(raw,turns=15,train=False)
        try:
            assert len(inst.messages)==2 and raw["problem_statement"][:4800] in inst.messages[1]["content"]
            assert set(read(ROOT/row["proof"])["editable"])<=set(inst.source_paths)
            grade=checked_grade(raw,inst.repo)
            assert grade["rc"]==1 and grade["results"]==read(ROOT/row["inputs"][2]["path"])["checks"][0]["results"]
            print("base-contract",row["adapter"],row["environment"],row["task"],flush=True)
        finally:
            inst.close()

def verify_row(r,source,blocked,forbidden):
    t=r["task"]
    with enter(r):
        inputs=[OVERLAY/"data"/part/(t+".json") for part in PARTS]
        for path,record in zip(inputs,r["inputs"],strict=True):
            check_file(path,record["sha256"])
            check_file(ROOT/record["path"],record["sha256"])
        check_file(ROOT/r["proof"],r["proof_sha256"])
        check_file(ARCH/(t+".tar.gz"),r["archive_sha256"])
        check_file(ROOT/r["fingerprint"]["path"],r["fingerprint"]["sha256"])
        assert task_budget(r)==r["tool_budget"]
        assert path_evidence(r,r["tool_budget"])==r["path_evidence"]
        info=read(ROOT/r["proof"])
        assert info["task"]==t and info["archive_sha256"]==r["archive_sha256"]
        assert info["status"]==r["reachability"] and r["reachability"] in ("all-changes-editable","projected-gold-pass")
        assert info["records"]==[z["sha256"] for z in r["inputs"][1:]]
        raw=agent.load_task(t)
        assert raw==read(ROOT/r["inputs"][0]["path"]) and all(raw[k]==v for k,v in source[t].items())
        assert raw["base_commit"]==r["base_commit"] and repo(raw)==r["repo"] and repo(raw) not in blocked
        assert digest(raw["problem_statement"])==r["issue_sha256"] and raw["install_config"]["test_cmd"]==r["test_command"]
        sig=keys(raw)|{("source",info["source_delta_sha256"])}
        assert not sig&forbidden,t
        forbidden.update(sig)
        _,mean=audit(t,inputs[1:])
        assert mean==r["mean_seconds"] and mean<=8
        assert all(read(p)["eligible"] and read(p)["commit"]==raw["base_commit"] for p in inputs[1:])

def validate_schedule(candidates,manifest,frozen):
    train=candidates["train"]
    pool=candidates["order"]
    assert len(train)==len(set(train))==frozen["count"]==SIZE
    assert len(pool)==len(set(pool))==frozen["pool"]>=SIZE
    assert set(pool)==set(manifest) and set(train)<=set(pool)
    assert digest("\n".join(train))==frozen["order_sha256"]
    assert digest("\n".join(pool))==frozen["pool_order_sha256"]
    assert pool==sorted(pool,key=lambda t:digest("local-v2/314159/"+t))
    assert candidates["reserve"]==[t for t in pool if t not in train]
    assert train==[r["task"] for r in arm_order([manifest[t] for t in pool])]
    expected=configs(train)
    split=read(CONFIG/"split-pool-v2.json")
    assert split==expected["split-pool-v2.json"] and split["eval"]==[]
    for arm in ("full","zero"):
        path=f"pool-v2-{arm}.json"
        cfg=read(CONFIG/path)
        assert cfg==expected[path]
        assert run.training_rounds(cfg,split,OVERLAY)==[list(enumerate(train))]
        for i,t in enumerate(train):
            r=manifest[t]
            assert r["role"]=="common-train" and r["index"]==i and r["group_seed"]==cfg["seed"]+100*i
    assert all(manifest[t]["role"]=="training-reserve" for t in candidates["reserve"])

def verify(deep=False,smoke=False):
    verify_legacy()
    frozen=read(FINAL/"lock.json")
    assert frozen["legacy"]==LEGACY_LOCK
    for name,h in frozen["files"].items():
        check_file(ROOT/name,h)
    source,_=shard()
    held,blocked,forbidden=exclusions(source)
    summary=read(FINAL/"summary.json")
    candidates=read(FINAL/"candidates.json")
    all_rows=read(FINAL/"manifest.json")
    assert len(all_rows)==len({r["task"] for r in all_rows})==summary["data"]["strict_total"]
    by_id={r["task"]:r for r in all_rows if r["decision"]=="selected"}
    validate_schedule(candidates,by_id,frozen)
    pool=[by_id[t] for t in candidates["order"]]
    training=[by_id[t] for t in candidates["train"]]
    assert summary["blocked_repos"]==sorted(blocked) and summary["held_ids"]==len(held)
    assert not set(by_id)&(held|set(summary["sensitivity_only"]))
    for label,rows in (("pool",pool),("training",training)):
        assert evidence_summary(rows)==summary[label]
        assert max(Counter(r["repo"] for r in rows).values())<=CAP
    assert {r["repo"] for r in pool}=={r["repo"] for r in training}
    if deep:
        for entry in read(FINAL/"screening.json"):
            for trial in entry["attempts"]:
                for record in (trial["summary"],*trial["first_and_recheck"]):
                    check_file(ROOT/record["path"],record["sha256"])
        for r in all_rows:
            check_file(ROOT/r["proof"],r["proof_sha256"])
            for record in r["inputs"]:
                check_file(ROOT/record["path"],record["sha256"])
    chosen={}
    for r in pool:
        verify_row(r,source,blocked,forbidden)
        chosen.setdefault((r["adapter"],r["environment"]),r)
    envs={r["environment"] for r in (all_rows if deep else pool)}
    with ThreadPoolExecutor(2) as workers:
        list(workers.map(lambda name:check(name,deep=deep),sorted(envs)))
    if smoke:
        with ProcessPoolExecutor(2) as workers:
            list(workers.map(smoke_one,chosen.values()))
    print("verified",len(pool),"pool",len(training),"common",len(chosen),"adapter/environment pairs",
          len(envs),"fingerprints",len(blocked),"blocked repos","deep",deep,"smoke",smoke,
          "lock",sha256(FINAL/"lock.json"),flush=True)
    return {r["task"]:r for r in training}

def group_for(manifest,expected):
    def group(remote,task_id,k,train,config,seed,progress=None):
        if not train or task_id not in manifest:
            raise ValueError("Only the frozen v2 training set is supported")
        row=manifest[task_id]
        if k!=expected["k"] or seed!=row["group_seed"] or config!=expected:
            raise ValueError("V2 seed or configuration differs from the frozen schedule")
        with enter(row):
            return agent.roll_group(remote,task_id,k,train,config,seed,progress)
    return group

def launch(arm,manifest):
    if arm not in ("full","zero") or not os.environ.get("MILE_WORKER") or not os.environ.get("MILE_STOP_AT"):
        raise RuntimeError("Explicit arm, authorized worker and new deadline required")
    run.budget()
    path=CONFIG/f"pool-v2-{arm}.json"
    cfg=read(path)
    assert list(manifest)==read(CONFIG/"split-pool-v2.json")["train"]
    prior=run.roll_group,agent.grade,sys.argv
    try:
        run.roll_group=group_for(manifest,cfg)
        agent.grade=checked_grade
        sys.argv=["mile.run","--run","pool-v2-"+arm,"--config",str(path),"--mode","train"]
        run.run_main()
    finally:
        run.roll_group,agent.grade,sys.argv=prior

def main():
    if not __debug__:raise RuntimeError("Use assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["verify","train"],default="verify",nargs="?")
    p.add_argument("--arm",choices=["full","zero"])
    p.add_argument("--deep",action="store_true")
    p.add_argument("--smoke",action="store_true")
    args=p.parse_args()
    if (args.action=="train")!=bool(args.arm):p.error("train requires exactly one explicit arm")
    with lock("pool-v2"):
        manifest=verify(args.deep or args.action=="train",args.smoke)
        if args.action=="train":launch(args.arm,manifest)

if __name__=="__main__":main()
