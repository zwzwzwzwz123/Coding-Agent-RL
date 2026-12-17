"""CPU-only independent checks of the selected v2 tasks. No grading or model calls."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import combinations
import json
import re
import statistics
import tempfile
from pathlib import Path

import pyarrow.parquet as pq

from mile import agent, sandbox, upstream
from mile.guided import GuidedAgent
from mile.validity import contract_error
from next_pool import shard, ROOT_INPUT, LEGACY, SPLITS
from pool_freeze import CONFIG, keys, repo, digest
from pool_history import history
from pool_local import ROOT, read, sha256, write_once
from v2_controller import enter
from v2_freeze import FINAL, OVERLAY, PARTS, verify_legacy
from v2_limits import tokenizer, fits
from v2_pathcheck import calls_for


def screen(whole, chosen):
    """Reconstruct both passes, keeping selection, tri-state, and retry counts separate."""
    records = read(FINAL/"screening.json")
    assert len(records)==len({r["task"] for r in records})
    old={r["task"] for r in records if r["v1"]}
    new={r["task"] for r in records if r["attempts"]}
    all_ids=old|new
    oldpass={r["task"] for r in whole if "v1_decision" in r}
    trials=[t for r in records for t in r["attempts"]]
    passed={r["task"] for r in records if any(z["result"]=="strict" for z in r["attempts"])}
    selected={r["task"] for r in chosen}
    active={r["task"] for r in chosen if r["role"]=="common-train"}
    assert not oldpass & passed and oldpass|passed=={r["task"] for r in whole}
    assert all_ids=={r["task"] for r in records if r["screened"]}
    assert selected=={r["task"] for r in records if r["decision"]=="selected"}
    assert all(z["strict"]==(z["task"] in (oldpass|passed)) for z in records)
    recovered=set()
    infrastructure=set()
    for r in records:
        t=r["task"]
        if t not in passed:
            continue
        previous=(r["v1"] or {}).get("attempts",[])+r["attempts"]
        if previous[0]["result"]!="strict":
            recovered.add(t)
            if previous[0]["diagnosis"] in ("missing-dependency","collection-or-import-failure",
                                             "archive-acquisition-failure"):
                infrastructure.add(t)
        assert (t in infrastructure)==r["prior_infra_evidence"]
    legacy=read(ROOT/"results/pool-local/v1/summary.json")
    originals=set(legacy["recovered"])
    assert not recovered & originals
    data=read(FINAL/"summary.json")["data"]
    counts=dict(v1_reviewed=len(old),v1_strict=len(oldpass),reviewed_total=len(all_ids),
                legacy_retested=len(old&new),new_ids=len(new-old),v2_screened=len(new),
                v2_test_attempts=len(trials),v2_strict=len(passed),
                v2_completed_rechecks=sum(len(x["first_and_recheck"])==2 for x in trials),
                recovered=len(recovered),recovered_selected=len(recovered&selected),
                infra_recovered_selected=len(infrastructure&selected))
    assert all(v==data[k] for k,v in counts.items())
    assert sorted(infrastructure)==data["infra_recovered"]
    latest=Counter(r["attempts"][-1]["diagnosis"] for r in records if r["attempts"])
    assert latest==data["latest_diagnoses"]
    return dict(**counts,v2_recovered_train=len(recovered&active),v2_infra_recovered=len(infrastructure),
                v2_infra_train=len(infrastructure&active),v1_recovered=len(originals),
                v1_recovered_in_pool=len(originals&selected),v1_recovered_in_train=len(originals&active),
                last_diagnoses=latest,
                strict_decisions=Counter(r["decision"] for r in whole))


def inspect_tool_path(row, raw, measure, meta):
    """Reconstruct actual actions, public conversation, byte hashes and token lengths."""
    chosen=ROOT/row["tool_budget"]["chosen"]
    plan=read(chosen)
    record=read(ROOT/row["path_evidence"]["chosen"])
    assert plan["tokenizer"]==meta and plan["status"]=="pass" and fits(plan)
    assert record["status"]=="pass" and record["plan"]==sha256(chosen)
    with enter(row),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as temp:
        assert agent.ROOT==OVERLAY and agent.CACHE==sandbox.CACHE and sandbox.CACHE.name==row["environment"]
        assert agent.run_tests is sandbox.run_tests
        assert agent.load_task(row["task"])==raw
        a=GuidedAgent(raw,turns=15,train=False)
        try:
            reference=read(ROOT/row["tool_budget"]["primary"]["path"])
            assert a.state==reference["state"]
            calls=calls_for(row,a,plan,chosen,temp)
            order=record["order"]
            assert sorted(order)==list(range(len(calls)))
            first=json.loads(calls[0])
            pos=a.files[first["path"]].index(first["old"])
            line=1+a.files[first["path"]][:pos].count("\n")
            a.consume(dict(text=json.dumps(dict(tool="search",query=Path(first["path"]).name))))
            a.consume(dict(text=json.dumps(dict(tool="read_file",path=first["path"],
                                                start=max(1,line-3),end=line+6))))
            assert a.steps[0]["valid"] and a.steps[1]["ok"]
            for idx,g in zip(order,record["grades"],strict=True):
                a.consume(dict(text=calls[idx]))
                s=a.steps[-1]
                assert s["valid"] and s["ok"] and s["changed"] and a.state==g["state"] and not a.stop
                assert g["rc"] in (0,1) and 0<=g["fixed"]<=g["f2p"]==row["f2p"]
                assert 0<=g["stable"]<=g["p2p"]==row["p2p"]
                assert g["solved"]==(g["fixed"]==row["f2p"] and g["stable"]==row["p2p"])
                assert g["solved"]==(g["rc"]==0), (row["task"],idx)
            assert record["grades"][-1]["solved"]
            assert record["grades"][-1]["results_sha256"]==digest(json.dumps(reference["edited"]["results"],sort_keys=True))
            a.consume(dict(text='{"tool":"submit"}'))
            assert a.stop=="submit" and len(a.steps)<=15
            tokens=measure(a.messages)
            expected=record.get("tokens",plan["tokens"])
            assert tokens==expected and fits(dict(edits=len(calls),tokens=tokens)),row["task"]
            return dict(turns=len(a.steps),edits=len(calls),max_action=max(tokens["replies"]),
                        max_prompt=max(tokens["prompts"]),reordered=order!=sorted(order),
                        partial=any(0<g["fixed"]<g["f2p"] for g in record["grades"]),
                        regression=any(g["stable"]<g["p2p"] for g in record["grades"]))
        finally:
            a.close()


def inspect_record(row, source, historical, measure, meta):
    t=row["task"]
    raw,first,second=[read(ROOT/p["path"]) for p in row["inputs"]]
    assert all(raw[k]==v for k,v in source[t].items()) and raw["instance_id"]==t
    assert raw["base_commit"]==row["base_commit"] and repo(raw)==row["repo"]
    assert re.fullmatch("[0-9a-f]{40}",raw["base_commit"])
    assert row["history"]==historical.get(t,{})
    assert first["sha256"]==second["sha256"]==row["archive_sha256"]==sha256(ROOT/f"data/archives/{t}.tar.gz")
    assert row["inputs"][1]["sha256"]!=row["inputs"][2]["sha256"]
    for record,part in zip(row["inputs"],PARTS,strict=True):
        assert sha256(ROOT/record["path"])==record["sha256"]==sha256(OVERLAY/"data"/part/(t+".json"))
    f,p=raw["FAIL_TO_PASS"],raw["PASS_TO_PASS"]
    assert len(set(f+p))==len(f)+len(p)>0 and f and p
    assert first["checks"]!=second["checks"]
    for rec in (first,second):
        assert rec["id"]==t and rec["eligible"] and rec["commit"]==raw["base_commit"]
        assert [z["phase"] for z in rec["checks"]]==["base","gold","reset"]
        for i,g in enumerate(rec["checks"]):
            assert not contract_error(raw,g),(t,contract_error(raw,g))
            assert g["results"]=={**dict.fromkeys(f,"PASSED" if i==1 else "FAILED"),**dict.fromkeys(p,"PASSED")}
    durations=[c["duration"] for r in (first,second) for c in r["checks"]]
    assert sum(durations)/6<=8 and round(sum(durations)/6,4)==row["mean_seconds"]
    proof=read(ROOT/row["proof"])
    assert row["source_delta_sha256"]==proof["source_delta_sha256"]
    assert proof["records"]==[x["sha256"] for x in row["inputs"][1:]]
    reachable=set(proof["editable"])
    relevant=set(upstream.metadata(raw)["relevant_files"])
    assert relevant and relevant & reachable,t
    if row["reachability"]=="projected-gold-pass":
        assert not contract_error(raw,proof["projection"]) and proof["projection"]["solved"]
    else:
        assert row["reachability"]=="all-changes-editable"
    path=inspect_tool_path(row,raw,measure,meta)
    assert path["partial"]==row["path_evidence"]["partial_f2p_in_reference"]
    assert path["max_action"]==row["path_evidence"]["max_action_tokens"]
    assert path["max_prompt"]==row["path_evidence"]["max_prompt_tokens"]
    return dict(task=t,role=row["role"],repo=row["repo"],scope=row["scope"],
                f2p=len(f),p2p=len(p),changed_lines=row["changed_lines"],editable=len(reachable),
                relevant=len(relevant),relevant_editable=len(relevant & reachable),mean_seconds=row["mean_seconds"],
                sandbox_python=read(ROOT/row["fingerprint"]["path"])["python"],**path)


def audit_leaks(chosen,source,retained):
    """Screen for review. A match can be a traceback, example, or interface request."""
    held=set()
    for name in (*LEGACY,*("split-"+s for s in SPLITS)):
        d=read(CONFIG/(name+".json"))
        held.update(d["eval"])
        if name=="candidates-extra":
            held.update(d["train"])
    blocked={repo(source[t]) for t in held}
    signatures={x for t in held for x in keys(source[t])}
    alerts={}
    topics={}
    exact=set()
    for r in chosen:
        t=r["task"]
        data=source[t]
        assert t not in held and repo(data) not in blocked
        sig=keys(data)|{("source",r["source_delta_sha256"])}
        assert not sig & signatures,t
        signatures.update(sig)
        assert data["base_commit"] not in exact
        exact.add(data["base_commit"])
        issue=data["problem_statement"]
        norm=lambda x:re.sub(r"\s+","",x).lower()
        add={norm(line[1:]) for line in data["patch"].splitlines() if line.startswith("+")
             and not line.startswith(("+++","+#")) and len(norm(line))>=13}
        overlaps={line for line in add if line in norm(issue)}
        diff=bool(re.search(r"(?im)^\s*(diff --git|@@ -\d|\+\+\+ b/)",issue))
        hint=bool(re.search(r"(?i)(suggested (fix|solution)|proposed (fix|solution)|the solution is|the fix is|i fixed it|patch below)",issue))
        if overlaps or diff or hint or len(issue)>4800 or len(issue)<100:
            alerts[t]=dict(chars=len(issue),overlapping_lines=len(overlaps),diff=diff,hint=hint)
        topics[t]=set(re.findall(r"\w+",issue.lower()))
    matches=[]
    for a,b in combinations(topics,2):
        ratio=len(topics[a]&topics[b])/len(topics[a]|topics[b])
        if ratio>=.7:
            matches.append([a,b,round(ratio,4)])
    return dict(held_ids=len(held),blocked_repos=len(blocked),held_overlap=0,exact_key_collisions=0,
                unique_commits=len(exact),pair_review_at_0_7=matches,text_review=alerts,
                pool_filternorm=sum(r["task"] in retained for r in chosen),
                training_filternorm=sum(r["task"] in retained for r in chosen if r["role"]=="common-train"))


def stats(rows):
    distributions={}
    for field in ("mean_seconds","changed_lines","editable","f2p","p2p","turns","edits","max_action","max_prompt"):
        values=[r[field] for r in rows]
        distributions[field]=dict(min=min(values),median=statistics.median(values),max=max(values))
    by_repo=Counter(r["repo"] for r in rows)
    return dict(tasks=len(rows),repositories=len(by_repo),max_per_repo=max(by_repo.values()),
                one_task_repositories=sum(v==1 for v in by_repo.values()),coverage=distributions,
                edits=sum(x["edits"] for x in rows),partial=sum(x["partial"] for x in rows),
                transient_p2p_regression=sum(x["regression"] for x in rows),
                sandbox_python=Counter(x["sandbox_python"] for x in rows),
                relevant_partially_editable=sum(r["relevant_editable"]!=r["relevant"] for r in rows),
                scopes=Counter(x["scope"] for x in rows),multi_f2p=sum(x["f2p"]>1 for x in rows),
                multi_file=sum(x["editable"]>1 for x in rows))


def main():
    if not __debug__:
        raise RuntimeError("Use Python assertions")
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    source,retained=shard()
    frozen=read(FINAL/"lock.json")
    legacy=verify_legacy()
    manifest=read(FINAL/"manifest.json")
    chosen=[r for r in manifest if r["decision"]=="selected"]
    assert len(chosen)==len({r["task"] for r in chosen})==frozen["pool"]==221
    summary=read(FINAL/"summary.json")
    assert not {r["task"] for r in chosen} & set(summary["sensitivity_only"])
    old,metrics,hashes=history()
    assert hashes==summary["history_sha256"] and metrics==summary["historical_runs"]
    data=screen(manifest,chosen)
    leakage=audit_leaks(chosen,source,retained)
    rows=[]
    with tokenizer() as (meta,measure):
        for i,r in enumerate(chosen,1):
            rows.append(inspect_record(r,source,old,measure,meta))
            if i%20==0:print("verified",i,r["task"],flush=True)
    active=[r for r in rows if r["role"]=="common-train"]
    info=dict(v2_lock=sha256(FINAL/"lock.json"),v1_lock=frozen["legacy"],v1_entries=len(legacy["files"]),
              v2_entries=len(frozen["files"]),source=sha256(ROOT_INPUT),revision=upstream.builder.DEFAULT_HF_REVISION,
              upstream=upstream.REVISION,parquet=pq.ParquetFile(ROOT_INPUT).metadata.num_rows,
              python=len(source),filternorm=len(retained),funnel=data,isolation=leakage,
              pool=stats(rows),training=stats(active),tokenizer=meta,tri_state_grades=len(rows)*6,
              model_calls=0,checks="archive, two independent contracts, recorded probes, live public edit replay + tokenizer")
    for label in ("pool","training"):
        assert info[label]["tasks"]==summary[label]["tasks"] and info[label]["repositories"]==summary[label]["repos"]
        assert info[label]["edits"]==summary[label]["checked_edits"]
        assert info[label]["partial"]==summary[label]["offline_partial"]
    if args.out:
        write_once(args.out/"data-audit.json",info)
        write_once(args.out/"paths.json",rows)
    print(info["pool"],info["training"])


if __name__=="__main__":
    main()
