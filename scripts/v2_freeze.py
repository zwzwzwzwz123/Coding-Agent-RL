"""Freeze CPU-verified training candidates and a common 200-task training order once."""
import argparse
from collections import Counter
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile

from next_pool import shard
from pool_freeze import CONFIG, PARTS, keys, digest, overview, exclusions
from pool_history import history
from v2_local import ROOT, V1, STOCK, OUT, STORE, read, sha256, lock, write_once
from v2_selection import assemble, CAP
from v2_fingerprint import FP
from v2_limits import REPLAYS, fits
from v2_screening import collect, rel, item
from v2_budget import budget

FINAL=OUT/"v2"
OVERLAY=STORE/"frozen-v2"
LEGACY_LOCK="ac479f13a5f76a41604d7568e2992b25ac7d2f92aca46a3e281a39804bedf2d7"
SIZE=200

def verify_legacy():
    path=V1/"lock.json"
    assert sha256(path)==read(STOCK)["v1"]==LEGACY_LOCK
    doc=read(path)
    for name,h in doc["files"].items():
        assert sha256(ROOT/name)==h,name
    assert doc["count"]==105 and len(doc["files"])==114
    return doc

def configs(ids):
    assert len(ids)==len(set(ids))==SIZE
    split="split-pool-v2.json"
    out={split:dict(train=ids,eval=[])}
    for arm in ("full","zero"):
        original=read(CONFIG/f"pool-local-{arm}.json")
        out[f"pool-v2-{arm}.json"]=dict(original,split="configs/"+split,max_updates=len(ids))
    full,zero=(out[f"pool-v2-{a}.json"] for a in ("full","zero"))
    assert full["lam"]==.2 and zero["lam"]==0 and dict(full,lam=0)==zero
    assert tuple(full[k] for k in ("k","seed","passes","turns","context","max_new"))==(6,314159,1,15,10240,768)
    return out

@lru_cache(maxsize=4)
def tokenizer_hash(filename):
    return sha256(ROOT/"models/Qwen3.5-4B"/filename)

def task_budget(row):
    """Check a proof chain independent of filenames or a summary count."""
    name=row["task"]+".json"
    primary=REPLAYS/"primary"/name
    p=read(primary)
    assert p["task"]==row["task"] and p["proof"]==row["proof_sha256"] and p["env"]==row["environment"]
    assert p["status"]=="pass" and p["actions"]
    expected=read(ROOT/row["inputs"][2]["path"])["checks"]
    for ix,key in enumerate(("base","edited")):
        g=p[key]
        assert g["results"]==expected[ix]["results"] and g["rc"]==1-ix and not g["missing"]
        assert bool(g["solved"])==bool(ix)
    paths=[REPLAYS/"limits"/name]+sorted(REPLAYS.glob("compact*/"+name))
    trials=[]
    passed=[]
    for path in paths:
        q=read(path)
        assert q["task"]==row["task"] and q["primary"]==sha256(primary)
        trials.append(dict(item(path),status=q["status"]))
        if path.parent.name=="limits":
            assert q["action_hashes"]==[a["sha256"] for a in p["actions"]]
        if q["status"]!="pass":continue
        assert fits(q) and q["edits"]==len(q["action_hashes"])
        if q["scope"]:
            assert q["edited"]["solved"] and q["edited"]["rc"]==0 and not q["edited"]["missing"]
            assert q["edited"]["results"]==p["edited"]["results"]
        for file,h in q["tokenizer"]["inputs"].items():
            assert file in {"tokenizer.json","chat_template.jinja"} and tokenizer_hash(file)==h
        passed.append((q["edits"],max(q["tokens"]["replies"]),path,q))
    assert passed,"No budget proof: "+row["task"]
    edits,peak,path,q=min(passed)
    return dict(primary=item(primary),attempts=trials,chosen=rel(path),edits=edits,initial_edits=len(p["actions"]),
                max_action_tokens=peak,max_prompt_tokens=max(q["tokens"]["prompts"]),
                scoped_reference=bool(q["scope"]),turns=edits+3,environment_only=True)

def path_evidence(row,plan):
    """Require a complete collection at every edit, including at the final state."""
    paths=[REPLAYS/v/(row["task"]+".json") for v in ("path1","path2","path3")]
    assert paths[0].exists()
    attempts=[]
    original=read(ROOT/plan["chosen"])
    expected=read(ROOT/row["inputs"][2]["path"])["checks"][1]["results"]
    for path in paths:
        if not path.is_file():continue
        record=read(path)
        assert record["task"]==row["task"] and record["plan"]==sha256(ROOT/plan["chosen"])
        attempts.append(dict(item(path),status=record["status"]))
        if record["status"]!="pass":continue
        order=record["order"]
        checks=record["grades"]
        assert sorted(order)==list(range(plan["edits"])) and len(checks)==len(order)
        if path==paths[0]:
            assert order==sorted(order)
        else:
            assert record["initial_failure"]==sha256(paths[0]) and fits(record)
            assert record["tokenizer"]==original["tokenizer"]
        assert all(g["rc"] in (0,1) and g["f2p"]==row["f2p"] and g["p2p"]==row["p2p"] for g in checks)
        assert checks[-1]["solved"] and checks[-1]["rc"]==0
        assert checks[-1]["results_sha256"]==digest(json.dumps(expected,sort_keys=True))
        tokens=record.get("tokens",original["tokens"])
        return dict(attempts=attempts,order=order,chosen=rel(path),collected=len(checks),
                    max_action_tokens=max(tokens["replies"]),max_prompt_tokens=max(tokens["prompts"]),
                    partial_f2p_in_reference=any(0<g["fixed"]<g["f2p"] for g in checks))
    raise ValueError("Incomplete edit path: "+row["task"])

def arm_order(pool,size=SIZE):
    """Thin over-represented groups, keeping every repository and observed variation."""
    by_task={r["task"]:r for r in pool}
    assert len(by_task)==len(pool)>=size
    reps=Counter(r["repo"] for r in pool)
    scopes=Counter(r["scope"] for r in pool)
    targets={"compact":round(.28*size),"broad":round(.10*size)}
    targets["medium"]=size-sum(targets.values())
    while len(by_task)>size:
        choices=[r for r in by_task.values() if reps[r["repo"]]>1 and not r["updated_in"]
                 and not any(s.get("mixed") for s in r["history"].values())]
        def priority(r):
            # Remove the largest scope surplus first. Within a stratum keep
            # broader repository coverage and tests capable of partial progress.
            return (scopes[r["scope"]]-targets[r["scope"]],r["f2p"]==1,
                    reps[r["repo"]],r["tool_budget"]["edits"],r["mean_seconds"],
                    digest("reserve/"+r["task"]))
        drop=max(choices,key=priority)
        by_task.pop(drop["task"])
        reps[drop["repo"]]-=1
        scopes[drop["scope"]]-=1
    return [r for r in pool if r["task"] in by_task]

def evidence_summary(rows):
    envs={(r["adapter"],r["environment"]) for r in rows}
    stats=overview(rows)
    stats.update(max_per_repo=max(stats["distribution"].values()),adapters=len(envs),
                 v1_selected=sum(r.get("v1_decision")=="selected" for r in rows),
                 v1_reserve=sum(r.get("v1_decision")=="repository-cap" for r in rows),
                 v2_qualified=sum("v1_decision" not in r for r in rows),
                 historical_update_ids_with_complete_collection=sum(bool(r["complete_update_in"]) for r in rows),
                 max_action_tokens=max(r["path_evidence"]["max_action_tokens"] for r in rows),
                 max_prompt_tokens=max(r["path_evidence"]["max_prompt_tokens"] for r in rows),
                 reordered=sum(len(r["path_evidence"]["attempts"])>1 for r in rows),
                 checked_edits=sum(r["path_evidence"]["collected"] for r in rows),
                 offline_partial=sum(r["path_evidence"]["partial_f2p_in_reference"] for r in rows),
                 edit_count=Counter(str(r["tool_budget"]["edits"]) for r in rows),
                 scoped=sum(r["tool_budget"]["scoped_reference"] for r in rows),
                 history_status=Counter(r["history_status"] for r in rows),
                 primary_budget=Counter(r["tool_budget"]["attempts"][0]["status"] for r in rows),
                 per_arm={})
    for arm in ("scale-full","scale-zero"):
        logs=[r["history"][arm] for r in rows if arm in r["history"]]
        stats["per_arm"][arm]=dict(sampled=sum(s.get("rollouts",0)>0 for s in logs),
                                  updated_ids=sum(s.get("updates",0)>0 for s in logs),
                                  **{k:sum(s.get(k,0) for s in logs)
                                     for k in ("groups","rollouts","updates","steps","trained_tokens","all_failed")})
    return stats

def history_status(r):
    if r["updated_in"]:return "prior-update"
    if any(s.get("mixed") for s in r["history"].values()):return "prior-reward-variation-no-update"
    if any(s.get("rollouts") for s in r["history"].values()):return "prior-rollouts-no-variation"
    return "no-valid-model-observation"

def stage(rows):
    for r in rows:
        for part,obj in zip(PARTS,r["inputs"],strict=True):
            src=ROOT/obj["path"]
            assert sha256(src)==obj["sha256"]
            path=OVERLAY/"data"/part/(r["task"]+".json")
            if not path.exists():
                path.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
                    f.write(src.read_bytes())
                try:
                    os.link(f.name,path)
                finally:
                    Path(f.name).unlink()
            if sha256(path)!=obj["sha256"]:raise ValueError(f"Overlay conflict at {path}")

def prepare():
    verify_legacy()
    source,_=shard()
    held,blocked,forbidden=exclusions(source)
    past,metrics,logs=history()
    assert logs==read(V1/"summary.json")["history_sha256"]
    rows,pool,_=assemble(final=True)
    assert len(rows)==len({r["task"] for r in rows})
    prior_collection=read(V1.parent/"history-collection.json")
    for r in rows:
        assert r["history"]==past.get(r["task"],{}),r["task"]
        r["adapter"]="v1" if "v1_decision" in r else "v2"
        r["history_status"]=history_status(r)
        r["complete_update_in"]=[name for name,log in prior_collection.items()
                                 if r["task"] in log["complete_update_tasks"]]
        assert set(r["complete_update_in"])<=set(r["updated_in"])
        r["fingerprint"]=item(FP/(r["environment"]+".json"))
        r["role"]="excluded"
    for r in pool:
        t=r["task"]
        obj=source[t]
        assert t not in held and r["repo"] not in blocked
        signature=keys(obj)|{("source",r["source_delta_sha256"])}
        assert not signature&forbidden,t
        forbidden.update(signature)
        r["tool_budget"]=task_budget(r)
        r["path_evidence"]=path_evidence(r,r["tool_budget"])
        r["test_command"]=obj["install_config"]["test_cmd"]
        r["issue_sha256"]=digest(obj["problem_statement"])
        r["role"]="training-reserve"
    active=arm_order(pool)
    for index,r in enumerate(active):
        r.update(role="common-train",index=index,group_seed=314159+100*index)
    ids=[r["task"] for r in active]
    assert {r["repo"] for r in active}=={r["repo"] for r in pool}
    assert max(Counter(r["repo"] for r in active).values())<=CAP
    assert not set(ids)&set(read(V1/"summary.json")["sensitivity_only"])
    cfg=configs(ids)
    report,batches,counts=collect(rows,source)
    timing=budget(len(pool))
    full_ids=[r["task"] for r in pool]
    excluded={r["task"]:r["decision"] for r in rows if r.get("v1_decision")=="selected" and r["decision"]!="selected"}
    stats=dict(data=counts,source=read(STOCK)["source"],upstream=read(STOCK)["upstream"],
               held_ids=len(held),blocked_repos=sorted(blocked),sensitivity_only=read(V1/"summary.json")["sensitivity_only"],
               v1_unchanged=LEGACY_LOCK,v1_not_in_v2=excluded,cap=CAP,
               strict_decisions=Counter(r["decision"] for r in rows),
               pool=evidence_summary(pool),training=evidence_summary(active),
               reserve=len(pool)-len(active),historical_runs=metrics,history_sha256=logs)
    candidates=dict(order=full_ids,train=ids,reserve=[r["task"] for r in pool if r["role"]=="training-reserve"],
                    order_rule="SHA256(local-v2/314159/<task>), shared subsequence after stratified reserve removal",
                    seed=314159,group_stride=100,training_only=True)
    files={CONFIG/k:v for k,v in cfg.items()}
    for name,doc in dict(manifest=rows,candidates=candidates,screening=report,batches=batches,
                         summary=stats,budget=timing).items():
        files[FINAL/(name+".json")]=doc
    return files,pool,active

def publish(files,pool,active):
    frozen=FINAL/"lock.json"
    if frozen.exists():raise FileExistsError(f"Already published {frozen}")
    for path,doc in files.items():
        if path.exists() and read(path)!=doc:raise FileExistsError(str(path))
    stage(pool)
    for path,doc in files.items():write_once(path,doc)
    inputs={*files,V1/"lock.json",V1.parent/"history-collection.json",V1.parent/"history-traces.json",
            ROOT/"scripts/analyze_pool_failures.py",STOCK,ROOT/"scripts/next_pool.py",ROOT/"scripts/next_dep_repair.py",
            ROOT/"scripts/next_diagnostics.py",ROOT/"scripts/scale_manifest.py",ROOT/"scripts/checkpoints.py",
            ROOT/"scripts/audit.py",ROOT/"scripts/next_archives.py",ROOT/"tests/test_pool_v2.py",
            *sorted((ROOT/"scripts").glob("v2_*.py")),*sorted((ROOT/"scripts/v2_sandbox").glob("*")),
            *sorted(OUT.glob("runtime*.json"))}
    for folder in ("plans","runs","queues","env","profiles","fingerprints","distributions"):
        inputs.update((OUT/folder).glob("*.json"))
    inputs.update((ROOT/"models/Qwen3.5-4B"/n for n in ("tokenizer.json","chat_template.jinja","tokenizer_config.json","config.json")))
    inputs.update(REPLAYS.glob("*/*.json"))
    inputs.update(ROOT/k for k in files[FINAL/"budget.json"]["source_sha256"])
    inputs.update(ROOT/k for k in files[FINAL/"summary.json"]["history_sha256"])
    # Immutable evidence is transitively covered by the manifest and screening report.
    hashes={rel(p):sha256(p) for p in sorted(inputs)}
    doc=dict(files=hashes,legacy=LEGACY_LOCK,source=read(STOCK)["source"],upstream=read(STOCK)["upstream"],
             order_sha256=digest("\n".join(r["task"] for r in active)),
             pool_order_sha256=digest("\n".join(r["task"] for r in pool)),count=len(active),pool=len(pool))
    write_once(frozen,doc)
    print("published",rel(frozen),sha256(frozen),len(hashes),"direct locks",flush=True)

def main():
    if not __debug__:raise RuntimeError("Use Python assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze",action="store_true")
    args=parser.parse_args()
    with lock("pool-v2"):
        files,pool,active=prepare()
        s=files[FINAL/"summary.json"]
        for key in ("pool","training"):
            print(key,{k:v for k,v in s[key].items() if k not in ("distribution","environments")},flush=True)
        print("review",{k:(len(v) if isinstance(v,list) else v) for k,v in s["data"].items()},flush=True)
        print("decisions",s["strict_decisions"],"old excluded",s["v1_not_in_v2"],flush=True)
        if args.freeze:publish(files,pool,active)

if __name__=="__main__":main()
