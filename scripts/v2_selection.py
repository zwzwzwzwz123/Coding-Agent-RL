"""V2 eligibility, ranking and progress. Legacy decisions and all original files stay immutable."""
from collections import Counter
from v2_local import ROOT, V1, OUT, STORE, PLANS, read, sha256, write_once, now
import pool_freeze as v1
from pool_freeze import repo, scope, rank, keys, digest, overview, exclusions
from v2_proof import strict, PROOF
from unittest.mock import patch

# Manual issue review, no test-set performance. Line overlap is checked in context.
REJECT={
    "issue-includes-implementation": ("pennylaneai__pennylane-5716 elastic__curator-535 amaranth-lang__amaranth-991 "
                                      "d0c-s4vage__pfp-123 boto__botocore-626 pvlib__pvlib-python-304 "
                                      "tweag__fawltydeps-492 sdv-dev__rdt-661"),
    "scope-risk":"neogeny__tatsu-339 narwhals-dev__narwhals-2106 pybamm-team__pybamm-645 pyjanitor-devs__pyjanitor-1064",
    "issue-truncation-risk":"pybamm-team__pybamm-919 s-knibbs__dataclasses-jsonschema-82 d0c-s4vage__pfp-126 boto__botocore-887",
    "underspecified":"s-knibbs__dataclasses-jsonschema-93",
    "issue-reward-mismatch":"samuelcolvin__pydantic-2055 parquery__icontract-236",
    "incomplete-intermediate-probe":"sdv-dev__rdt-753",
}
SKIP={task:why for why,tasks in REJECT.items() for task in tasks.split()}
CAP=10

def choose(rows,data,blocked,forbidden,cap=CAP):
    keep={r["task"] for r in read(V1/"manifest.json") if r["decision"]=="selected"}
    decisions=Counter()
    seen=set()
    counts=Counter()
    for row in sorted(rows,key=lambda r:(r["task"] not in keep,rank(r))):
        t=row["task"]
        prior=row.get("v1_decision")
        reason=prior if prior not in (None,"selected","repository-cap") else SKIP.get(t)
        sig=keys(data[t])|{("source",row["source_delta_sha256"])}
        if row["repo"] in blocked or sig & forbidden:
            reason="holdout"
        elif row["reachability"] not in {"all-changes-editable","projected-gold-pass"}:
            reason="unreachable"
        elif not reason and sig & seen:
            reason="duplicate"
        elif not reason and counts[row["repo"]]>=cap:
            reason="repository-cap"
        if not reason:
            counts[row["repo"]]+=1
            seen.update(sig)
        row["decision"]=reason or "selected"
        decisions[row["decision"]]+=1
    ids=sorted((r for r in rows if r["decision"]=="selected"),key=lambda r:digest("local-v2/314159/"+r["task"]))
    assert keep-set(SKIP)<={r["task"] for r in ids}
    return ids

def assemble(final=False):
    from next_pool import shard
    source,_=shard()
    held,blocked,forbidden=exclusions(source)
    rows=[dict(r,v1_decision=r["decision"]) for r in read(V1/"manifest.json")]
    histories={r["task"]:r["history"] for r in rows}
    if final:
        from pool_history import history
        histories=history()[0]
    pending=[]
    with patch.object(v1,"PROOF",PROOF):
        for t,b,env,paths in strict():
            if not (PROOF/b/(t+".json")).exists():
                pending.append(t)
                continue
            record=v1.entry(t,b,env,paths,source[t],histories)
            rows.append(record)
    assert not final or not pending
    assert len({r["task"] for r in rows})==len(rows)
    assert not set(read(V1/"summary.json")["sensitivity_only"])&{r["task"] for r in rows}
    selected=choose(rows,source,blocked,forbidden)
    assert not set(r["task"] for r in selected)&held
    return sorted(rows,key=lambda r:r["task"]),selected,pending

def status():
    rows,selected,pending=assemble()
    info=overview(selected)
    print(now(),info["tasks"],info["repos"],info["scope"],info["multi_f2p"],info["multi_file"],"pending",len(pending))
    print(Counter(r["decision"] for r in rows))
    print("v1 additions", [r["task"] for r in selected if r.get("v1_decision")=="repository-cap"])
    print("check",[(r["task"],r["issue_chars"],r["editable_files"]) for r in selected if "v1_decision" not in r and
                   (r["issue_chars"]>4800 or r["issue_chars"]<110 or r["editable_files"]>4)])
    print("new",Counter(r["repo"] for r in selected if "v1_decision" not in r))

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Use assertions")
    status()
