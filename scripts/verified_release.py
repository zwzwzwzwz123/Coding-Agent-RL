"""SWE-MILE v2.1: a write-once, position-preserving correction to the locked v2 schedule."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from next_pool import shard
from pool_freeze import digest
from pool_local import ROOT, read, sha256, write_once
from pretrain_audit import stats as path_stats
from v2_freeze import FINAL, CONFIG, evidence_summary
from v2_local import lock

AUDIT=ROOT/"results/pretrain-audit/v1"
RELEASE=ROOT/"results/pool-v2/v2.1"
SPLIT=CONFIG/"split-pool-v2-1.json"
PARENT="4da7ac458b97f3f8a4c8c02ac56908e2c7d25bbe8d8ec3576d3b7cf98273df2a"
# Identified from issue wording, test contents, and disjoint original reference hunks.
# No held-out score, outcome or checkpoint is used here. Replacements are from v2 reserve only.
REVIEW={
    "xknx__xknx-485":("alteryx__woodwork-1184","unsupported frame vs address formatting"),
    "amaranth-lang__amaranth-814":("pyomo__pyomo-2765","subtraction vs range and slice"),
    "amaranth-lang__amaranth-842":("researchobject__ro-crate-py-162","struct reset vs array accessors"),
    "pvlib__pvlib-python-253":("s-knibbs__dataclasses-jsonschema-135","AC eta_inv_ref vs DC temp_ref"),
    "reata__sqllineage-235":("getmoto__moto-7828","JOIN USING vs parentheses around a table"),
    "stfc__psyclone-2363":("stfc__psyclone-2015","implicit part vs ENTRY"),
    "automl__configspace-382":(None,"printing a Constant vs categorical choices"),
}
COLLISIONS={
    "aws-cloudformation__cfn-lint-3342":"cloudtools__troposphere-2182",
    "aws-cloudformation__cfn-lint-3402":None,
    "aws-cloudformation__cfn-lint-3653":None,
    "aws-cloudformation__cfn-lint-3855":"sdv-dev__rdt-712",
    "aws-cloudformation__cfn-lint-3965":"alteryx__woodwork-666",
    "mondeja__mkdocs-include-markdown-plugin-46":"neogeny__tatsu-35",
}
EXCLUDED={**REVIEW,**{t:(new,"multiple full pytest cases share one F2P key") for t,new in COLLISIONS.items()}}
TARGETS=AUDIT/"target-identities.json"
GUARDED=AUDIT/"guarded-paths.json"
ALTERNATE=AUDIT/"alternate-paths.json"
ORDERS=AUDIT/"alternate-orders.json"


def config_path(arm):
    if arm not in ("full","zero"):
        raise ValueError("unsupported training arm")
    return CONFIG/f"pool-v2-1-{arm}.json"


def check_scope(old):
    evidence=read(AUDIT/"issue-scope.json")
    assert evidence["v2"]==PARENT and set(evidence["tasks"])==set(REVIEW)
    assert evidence["script"]==sha256(ROOT/"scripts/issue_scope.py")
    for task,e in evidence["tasks"].items():
        r=old[task]
        assert e["commit"]==r["base_commit"] and e["env"]==r["environment"]
        assert e["stable"] and e["f2p"]==r["f2p"] and e["p2p"]==r["p2p"]
        probes=e["probes"]
        assert [p["phase"] for p in probes]==["base","issue","extra","all_editable","issue_repeat","extra_repeat","reset"]
        assert all(not p["error"] and not p["missing"] and p["stable"]==r["p2p"] for p in probes)
        for x,y in ((0,6),(1,4),(2,5)):
            assert probes[x]["result_sha256"]==probes[y]["result_sha256"]
        assert probes[0]["fixed"]==0 and probes[3]["fixed"]==r["f2p"]
        assert probes[1]["fixed"]<r["f2p"] and probes[2]["fixed"]>0
        if "example" in probes[0]:
            assert [p["example"]["result"] for p in probes]==[
                "FAILED","PASSED","FAILED","PASSED","PASSED","FAILED","FAILED"]
        else:
            passed=lambda i: {t for t,v in probes[i]["f2p"].items() if v=="PASSED"}
            assert passed(1) and not passed(1)&passed(2)
            assert passed(1)|passed(2)==passed(3)


def updated(old, candidate):
    check_scope(old)
    ids=read(TARGETS)
    assert ids["v2"]==PARENT and set(ids["summary"]["quarantine"])==set(COLLISIONS)
    assert set(ids["verification"])==set(old)-set(COLLISIONS)
    assert all(x["status"]=="pass" for x in ids["verification"].values())
    assert all(sha256(ROOT/p)==h for p,h in ids["source"].items())
    for t in COLLISIONS:
        log=ids["inspected"][t]
        assert log["commit"]==old[t]["base_commit"] and log["ambiguous_f2p"]
        assert all(len(log["aliases"][k])>1 for k in log["ambiguous_f2p"])
    first,second=read(GUARDED),read(ALTERNATE)
    orders=read(ORDERS)
    assert first["v2"]==second["v2"]==PARENT
    assert first["script"]==second["script"]==sha256(ROOT/"scripts/guarded_paths.py")
    assert set(first["tasks"])==set(ids["verification"])
    assert set(orders)==set(second["tasks"])=={t for t,v in first["tasks"].items() if v["status"]!="pass"}
    for t,rec in second["tasks"].items():
        assert rec["status"]=="pass" and rec["order"]==orders[t]
        assert rec["checks"][-1]["solved"] and len(rec["checks"])==len(orders[t])
        assert rec["checks"][-1]["state"]==read(ROOT/old[t]["path_evidence"]["chosen"])["grades"][-1]["state"]
        assert max(rec["tokens"]["prompts"])+768<=10240 and max(rec["tokens"]["replies"])+1<=768
    retained,changes=[],[]
    for pos,t in enumerate(candidate["train"]):
        if t in EXCLUDED:
            new,reason=EXCLUDED[t]
            assert new in candidate["reserve"] and new not in EXCLUDED
            assert not old[t]["updated_in"] and not old[new]["updated_in"]
            changes.append(dict(index=pos,seed=314159+100*pos,removed=t,added=new,why=reason))
            t=new
        retained.append(t)
    reserve=[t for t in candidate["reserve"] if t not in EXCLUDED and t not in retained]
    pool=[t for t in candidate["order"] if t not in EXCLUDED]
    assert set(old)==set(candidate["order"]) and set(retained)|set(reserve)==set(pool)
    assert len(retained)==len(set(retained))==200 and len(changes)==10
    assert len(reserve)==8 and len(set(pool))==208 and not set(reserve)&set(retained)
    assert {old[t]["repo"] for t in pool}=={old[t]["repo"] for t in retained}
    assert max(Counter(old[t]["repo"] for t in retained).values())<=10
    manifest=[]
    for t in retained+reserve:
        r=dict(old[t],v2_role=old[t]["role"],
               verified_aliases=ids["inspected"].get(t,{}).get("aliases",{}),
               verified_path=dict(report=(ALTERNATE if t in orders else GUARDED).relative_to(ROOT).as_posix(),
                                  order=orders.get(t,old[t]["path_evidence"]["order"])))
        if t in retained:
            pos=retained.index(t)
            r.update(role="common-train",index=pos,group_seed=314159+100*pos)
        else:
            assert r["role"]=="training-reserve" and "index" not in r
        manifest.append(r)
    return manifest,dict(order=pool,train=retained,reserve=reserve,changes=changes,
                         excluded={t:d[1] for t,d in EXCLUDED.items()},parent=PARENT,
                         unchanged_slots=len(retained)-len(changes),seed=314159,group_stride=100,
                         order_rule="retain v2 slots and seeds; substitute the listed reserve IDs in place")


def prepare():
    if not __debug__ or sha256(FINAL/"lock.json")!=PARENT:
        raise RuntimeError("immutable parent required")
    parent=read(FINAL/"lock.json")
    for f,h in parent["files"].items():
        assert sha256(ROOT/f)==h,f
    _,retained=shard()
    old={r["task"]:r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"}
    rows,c=updated(old,read(FINAL/"candidates.json"))
    original=read(FINAL/"summary.json")
    checks={r["task"]:r for r in read(AUDIT/"paths.json")}
    assert set(checks)==set(old)
    for t,rec in read(ALTERNATE)["tasks"].items():
        z=checks[t]
        z["regression"]=any(g["stable"]<z["p2p"] for g in rec["checks"])
        z["reordered"]=True
        assert z["partial"]==any(0<g["fixed"]<z["f2p"] for g in rec["checks"])
        assert z["max_prompt"]==max(rec["tokens"]["prompts"])
        assert z["max_action"]==max(rec["tokens"]["replies"])
    data=original["data"]
    rescued=set(data["prior_failed_to_strict"]+data["new_first_failed_to_strict"])
    legacy=set(read(ROOT/"results/pool-local/v1/summary.json")["recovered"])
    def summarize(chosen):
        out=evidence_summary(chosen)
        ids={r["task"] for r in chosen}
        out.update(filternorm=len(ids&retained),v1_recovered=len(ids&legacy),
                   guarded_reorders=len(ids&set(read(ORDERS))),
                   v2_recovered=len(ids&rescued),v2_engineering_recovered=len(ids&set(data["infra_recovered"])),
                   reference=path_stats([checks[t] for t in ids]),
                   grouped_p2p=sum(any(len(members)>1 for members in r["verified_aliases"].values()) for r in chosen),
                   confirmed_aliases=sum(bool(r["verified_aliases"]) for r in chosen),
                   transient_p2p_regression=sum(checks[t]["regression"] for t in ids),
                   sandbox_python=Counter(checks[t]["sandbox_python"] for t in ids),
                   profiles=len({r["environment"] for r in chosen}))
        return out
    info=dict(version="v2.1",parent=PARENT,pool=summarize(rows),training=summarize(rows[:200]),
              reserve=len(c["reserve"]),quarantined=len(EXCLUDED),unchanged_slots=c["unchanged_slots"],
              scope_mismatches=len(REVIEW),ambiguous_f2p=len(COLLISIONS),
              blocked_repos=original["blocked_repos"],held_ids=original["held_ids"],
              sensitivity_only=original["sensitivity_only"],isolated_repositories=sorted(
                  set(original["pool"]["distribution"])-{r["repo"] for r in rows}))
    files={RELEASE/"manifest.json":rows,RELEASE/"candidates.json":c,
           RELEASE/"summary.json":info,SPLIT:dict(train=c["train"],eval=[])}
    for arm in ("full","zero"):
        cfg=read(CONFIG/f"pool-v2-{arm}.json")
        files[config_path(arm)]=dict(cfg,split=SPLIT.relative_to(ROOT).as_posix())
    assert dict(files[config_path("full")],lam=0)==files[config_path("zero")]
    return files


def load_release():
    """Call after v2_controller.verify: old verification covers every promoted reserve."""
    lock_doc=read(RELEASE/"lock.json")
    assert sha256(FINAL/"lock.json")==lock_doc["parent"]==PARENT
    for path,h in lock_doc["files"].items():
        assert sha256(ROOT/path)==h,path
    old={r["task"]:r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"}
    expected,c=updated(old,read(FINAL/"candidates.json"))
    assert c==read(RELEASE/"candidates.json") and expected==read(RELEASE/"manifest.json")
    assert read(SPLIT)==dict(train=c["train"],eval=[])
    assert digest("\n".join(c["train"]))==lock_doc["order"]
    for arm in ("full","zero"):
        assert read(config_path(arm))==dict(read(CONFIG/f"pool-v2-{arm}.json"),split=SPLIT.relative_to(ROOT).as_posix())
    return {r["task"]:r for r in expected if r["role"]=="common-train"}


def main():
    if not __debug__:
        raise RuntimeError("use assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--publish",action="store_true")
    args=p.parse_args()
    with lock("pool-v2"):
        files=prepare()
        if args.publish:
            for path,obj in files.items():
                write_once(path,obj)
            refs=[*files,Path(__file__).resolve(),ROOT/"scripts/pretrain_audit.py",ROOT/"scripts/issue_scope.py",
                  AUDIT/"data-audit.json",AUDIT/"paths.json",AUDIT/"issue-scope.json",TARGETS,
                  ROOT/"scripts/pytest_id_audit.py",ROOT/"scripts/target_contract.py",ROOT/"mile/target_identity.py",
                  ROOT/"scripts/guarded_paths.py",GUARDED,ALTERNATE,ORDERS]
            write_once(RELEASE/"lock.json",dict(parent=PARENT,order=digest("\n".join(files[SPLIT]["train"])),
                files={p.relative_to(ROOT).as_posix():sha256(p) for p in refs}))
        if (RELEASE/"lock.json").exists():
            assert len(load_release())==200
            assert all(read(p)==doc for p,doc in files.items())
        for key in ("pool","training"):
            stats=files[RELEASE/"summary.json"][key]
            print(key,{k:v for k,v in stats.items() if k not in ("distribution","environments","edit_count","per_arm","reference")})


if __name__=="__main__":
    main()
