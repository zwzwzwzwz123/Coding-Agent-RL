"""Reconcile v1 screening, v2 plans and completed trials without counting retries as tasks."""
from collections import Counter, defaultdict
import re
from v2_local import ROOT, V1, OUT, STORE, PLANS, STOCK, read, sha256
from pool_freeze import repo

INFRA={"missing-dependency","collection-or-import-failure","sandbox-or-permission-failure",
       "setup-or-resource-error","archive-acquisition-failure"}
def rel(path):
    return path.relative_to(ROOT).as_posix()

def item(path):
    return dict(path=rel(path),sha256=sha256(path))

def timing(name,kind):
    path=ROOT/f"logs/v2-{name}-{kind}.log"
    if not path.is_file():return None,0
    text=path.read_bytes().replace(b"\0",b"").decode(errors="replace")
    starts=re.findall(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+08:00",text)
    times=re.findall(r"(?m)^elapsed ([\d.]+)\s*$",text)
    return (starts[0] if starts else None),round(sum(map(float,times)),3)

def collect(rows,source):
    stock=read(STOCK)
    old={r["task"]:r for r in read(V1/"screening.json")}
    original=read(V1/"summary.json")
    assert len(old)==original["total_reviewed"]==600
    strict={r["task"] for r in rows}
    eligible={r["task"] for r in rows if r["decision"]=="selected"}
    decisions={r["task"]:r["decision"] for r in rows}
    prior_strict={r["task"] for r in read(V1/"manifest.json")}
    trials=defaultdict(list)
    plans=defaultdict(list)
    batches={}
    for path in sorted(PLANS.glob("*.json")):
        p=read(path)
        label=path.stem
        meta=OUT/"runs"/path.name
        assert label==p["label"] and p["source"]==stock["source"] and p["upstream"]==stock["upstream"]
        started,elapsed=timing(label,"screen")
        fetched,download=timing(label,"fetch")
        assert not meta.exists() or (read(meta)["plan"]==sha256(path) and elapsed>0 and started)
        assert len(p["rows"])==len({r["id"] for r in p["rows"]})
        counts=Counter()
        outcomes=Counter()
        seconds=0
        selected=0
        for request in p["rows"]:
            t=request["id"]
            assert request["base_commit"]==source[t]["base_commit"] and request["repo"]==source[t]["repo"]
            plans[t].append(label)
            summary=STORE/label/"summary"/(t+".json")
            if not summary.is_file():
                counts["archive-only" if label=="prep1" else "no-screen-run" if not meta.exists()
                       else "archive-unavailable"]+=1
                continue
            assert meta.exists()
            rec=read(summary)
            assert rec["task"]==t
            result=rec["status"]
            counts[result]+=1
            if result=="strict":selected+=int(t in eligible)
            diag=rec["diagnosis"]["classification"]
            outcomes[diag]+=1
            seconds+=rec["seconds"]
            inputs=[STORE/label/s/summary.name for s in ("first","recheck")]
            proofs=[item(i) for i in inputs if i.is_file()]
            assert [z["sha256"] for z in proofs]==rec["records"]
            record=dict(batch=label,started=started,env=p["environment"],result=rec["reason"] or result,
                        diagnosis=diag,modules=rec["diagnosis"]["modules"],seconds=rec["seconds"],
                        first_and_recheck=proofs,summary=item(summary))
            trials[t].append(record)
        duration=elapsed+download
        batches[label]=dict(start=started or fetched,manifest=item(path),run=item(meta) if meta.exists() else None,
                            env=p["environment"],planned=len(p["rows"]),statuses=counts,diagnoses=outcomes,
                            qualified_in_v2_pool=selected,fetch_seconds=download,screen_seconds=elapsed,
                            worker_seconds=round(seconds,3),strict_per_screen_min=round(counts["strict"]*60/elapsed,3)
                            if elapsed else None,selected_per_fetch_screen_hour=round(selected*3600/duration,3)
                            if duration else None)
    assert {f.stem for f in (OUT/"runs").glob("*.json")}=={b for b,d in batches.items() if d["run"]}
    total_attempts=sum(map(len,trials.values()))
    assert total_attempts==len(list(STORE.glob("*/summary/*.json")))
    for records in trials.values():
        records.sort(key=lambda rec:(rec["started"],rec["batch"]))
    passed={t for t,v in trials.items() if any(z["result"]=="strict" for z in v)}
    assert not passed&prior_strict and strict==passed|prior_strict
    assert not set(original["sensitivity_only"])&set(plans)
    first_failure={}
    for t in sorted(passed):
        entries=old.get(t,{}).get("attempts",[])+trials[t]
        if entries[0]["result"]!="strict":first_failure[t]=entries[0]["diagnosis"]
    confirmed={t for t,d in first_failure.items() if d in INFRA}
    legacy_fail=passed&set(old)
    retried_new=set(first_failure)-legacy_fail
    assert legacy_fail<=set(first_failure)
    screened=set(old)|set(trials)
    report=[]
    archive_later=set()
    for t in sorted(screened|set(plans)):
        entry=old.get(t,{})
        prev=entry.get("attempts",[])
        attempts=trials.get(t,[])
        ordered=sorted(plans.get(t,[]),key=lambda b:(batches[b]["start"] or "",b))
        missing=[b for b in ordered if b!="prep1" and not any(a["batch"]==b for a in attempts)]
        if attempts and any((batches[b]["start"] or "z")<attempts[0]["started"] for b in missing):
            archive_later.add(t)
        status=decisions.get(t,entry.get("decision","not-qualified" if attempts else "no-test-record"))
        report.append(dict(task=t,repo=repo(source[t]),commit=source[t]["base_commit"],v1=entry or None,
                           v2_batches=ordered,unexecuted=missing,attempts=attempts,
                           screened=t in screened,strict=t in strict,decision=status,
                           first_failure_before_v2_pass=first_failure.get(t),prior_infra_evidence=t in confirmed))
    count=Counter()
    for v in batches.values():count.update(v["statuses"])
    timings=[v for values in trials.values() for v in values]
    metrics=dict(initial_inventory=len(stock["rows"]),v1_reviewed=len(old),v1_strict=len(prior_strict),
        v1_attempts=original["attempts"],v1_original_recovered=len(original["recovered"]),
        planned_unique=len(plans),planned_rows=sum(len(v) for v in plans.values()),
        v2_screened=len(trials),new_ids=len(set(trials)-set(old)),legacy_retested=len(set(trials)&set(old)),
        untested_inventory=len(set(stock["rows"])-set(trials)),reviewed_total=len(screened),
        planned_never_tested_in_v2=sorted(set(plans)-set(trials)),
        plan_statuses=count,v2_test_attempts=total_attempts,v2_strict=len(passed),
        first_diagnoses=Counter(v[0]["diagnosis"] for v in trials.values()),
        latest_diagnoses=Counter(v[-1]["diagnosis"] for v in trials.values()),
        attempt_diagnoses=Counter(a["diagnosis"] for a in timings),
        strict_total=len(strict),newly_selected=len(eligible&passed),
        prior_failed_to_strict=sorted(legacy_fail),new_first_failed_to_strict=sorted(retried_new),
        recovered_first_failure=Counter(first_failure.values()),recovered=len(first_failure),
        recovered_selected=len(eligible&set(first_failure)),infra_recovered=sorted(confirmed),
        infra_recovered_selected=len(confirmed&eligible),later_archive_or_launch=sorted(archive_later),
        later_archive_or_launch_strict=len(passed&archive_later),
        v2_completed_rechecks=sum(len(a["first_and_recheck"])==2 for a in timings),
        v2_first_qualified_tasks=len({t for t,q in trials.items() if any(len(a["first_and_recheck"])==2 for a in q)}),
        screener_worker_seconds=round(sum(a["seconds"] for a in timings),3),
        batch_wall_screen_sum=round(sum(v["screen_seconds"] for v in batches.values()),3),
        batch_wall_fetch_sum=round(sum(v["fetch_seconds"] for v in batches.values()),3),
        cpu_only=True,model_rollouts=0,updates=0,
        notes="Sum of batch wall times includes overlap. First-failure classes are evidence, not a causal estimate. Archive-only plans are not qualifications.")
    return report,batches,metrics
