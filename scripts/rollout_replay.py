"""Read-only scale training replay. No worker, generation, model, or evaluation set."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path

from mile import agent, credit, run, validity
from mile.guided import GuidedAgent
from mile.verified_rollout import adjudicate, validate_steps
from optimization import inspect_update
from pool_local import ROOT, read, sha256, write_once
from scale_manifest import verify
from verified_release import RELEASE, SPLIT, load_release

ARMS = ("full", "zero")
REPORT = ROOT / "results/pretrain-audit/v1"
POLICIES = ("historical", "strict_v2", "complete_only", "intermediate_only",
            "verified", "verified_min4", "verified_min6", "verified_with_identities")


def close(x, y, errors, name, tol=1e-10):
    diff = abs(x-y)
    assert math.isfinite(diff) and diff <= tol, (name, x, y)
    errors[name] = max(diff, errors.get(name, 0.0))


def equations(r, task, relevant, lam, errors):
    """Independent per-test and filename calculation, followed by explicit future sum."""
    exposures = dict.fromkeys(relevant, 0.0)
    p2p = set()
    veri = prev = 0.
    deltas = []
    for s in r["steps"]:
        if s["ok"]:
            for path, behavior in s["exposures"]:
                if path in exposures:
                    exposures[path] = max(exposures[path], 1. if behavior == "read" else .2)
        nav = sum(exposures.values()) / len(exposures)
        if "probe" in s:
            statuses = s["probe"]["results"]
            for t in task["PASS_TO_PASS"]:
                if statuses[t] == "PASSED":
                    p2p.discard(t)
                elif statuses[t] in {"FAILED", "ERROR"}:
                    p2p.add(t)
                else:
                    assert statuses[t] == "MISSING"
            fixed = sum(statuses[t] == "PASSED" for t in task["FAIL_TO_PASS"])
            veri = fixed/len(task["FAIL_TO_PASS"]) - .1*bool(p2p) - .5*len(p2p)/len(task["PASS_TO_PASS"])
        total = .05*nav + .2*veri
        d = total-prev
        deltas.append(d)
        prev = total
        c = s["credit"]
        for k, x in (("nav", nav), ("veri", veri), ("delta", d), ("fmt", 0. if s["valid"] else -1.)):
            close(c[k], x, errors, k)
    close(math.fsum(deltas), prev, errors, "telescope")
    for i, s in enumerate(r["steps"]):
        c = s["credit"]
        back = lam * math.fsum(.9**(j-i)*deltas[j] for j in range(i+1, len(deltas)))
        close(c["backward"], back, errors, "backward")
        close(c["process"], deltas[i]+back+.25*c["fmt"], errors, "process")
    solved = r["final"]["solved"]
    reward = 1. if solved else 0.
    if solved and r["stop"] != "submit":
        first = next(i for i,s in enumerate(r["steps"], 1) if s.get("probe", {}).get("solved"))
        reward = first / len(deltas)
    close(r["reward"], reward, errors, "reward")


def strict_bad(p):
    # Exactly scripts/pool_controller.checked_grade, including its asymmetric rc condition.
    return bool(p["missing"]) or p["rc"] not in (0, 1) or (p["solved"] and p["rc"] != 0)


def stripped(r):
    return {**{k:r[k] for k in ("task", "state", "stop", "final")},
            "steps":[{k:v for k,v in s.items() if k not in ("credit","advantage")} for s in r["steps"]]}


def compare_group(rows, minimum, errors, expected=None):
    """Re-run pinned sampling & RLOO and check the first-epoch actor term."""
    n = len(rows)
    rewards = [r["reward"] for r in rows]
    start = dict(m=n, slots=[r["slot"] for r in rows], resolved=sum(r["solved"] for r in rows),
                 varied=len(set(rewards))>1, binary_varied=len({r["solved"] for r in rows})>1,
                 tokens=sum(len(s["output_ids"]) for r in rows for s in r["steps"]))
    if n < minimum:
        return dict(**start, resolution="insufficient_valid")
    disposition = credit.assign_group(rows)
    assert (disposition == "mixed") == start["varied"]
    if expected is not None:
        assert expected == disposition
    weights, sizes = [], []
    for i,r in enumerate(rows):
        rloo = rewards[i] - math.fsum(rewards[:i]+rewards[i+1:])/(n-1)
        close(r["rloo"], rloo, errors, "rloo")
        for s in r["steps"]:
            close(s["advantage"], rloo + s["credit"]["process"], errors, "advantage")
            sizes.append(len(s["output_ids"]))
            weights.append(s["advantage"])
    close(math.fsum(r["rloo"] for r in rows), 0., errors, "rloo_sum")
    close(math.fsum(s/start["tokens"] for s in sizes), 1., errors, "token_mass")
    actor = -math.fsum(n*a for n,a in zip(sizes, weights, strict=True)) / start["tokens"]
    affected=sum(len(s["output_ids"]) for r in rows for s in r["steps"] if abs(s["credit"]["backward"])>1e-12)
    return dict(**start, resolution=disposition, rloo=[r["rloo"] for r in rows],
                unit_ratio_actor=actor, max_abs_advantage=max(map(abs, weights)), backward_tokens=affected,
                nonzero_tokens=sum(n for n,w in zip(sizes,weights,strict=True) if abs(w)>1e-12))


def group_evidence(row, trace, raw, base, initial, cfg, relevant, errors):
    task = row["task"]
    old = trace["trajectories"]
    assert len(old) == 6 and row["mode"] == "train" and row["summary"] == run.metrics(old)
    assert all(trace[k] == row[k] for k in trace if k != "trajectories")
    validate_steps(old, cfg, row["policy"], row["seed"])
    audited = [stripped(r) for r in old]
    scored = adjudicate(raw, audited, base, initial, "3.10", cfg["lam"])
    per_attempt = []
    for i,(r,q) in enumerate(zip(old,audited,strict=True),1):
        r["slot"] = i
        v = q["validity"]
        bad = [k for k,s in enumerate(r["steps"],1) if "probe" in s and strict_bad(s["probe"])]
        assert r["solved"] == r["final"]["solved"]
        assert r["messages"][1]["content"].endswith(raw["problem_statement"][:4800]+"\nMake the change using tools.")
        assert len(r["messages"]) == 2 + 2*len(r["steps"])
        for k,s in enumerate(r["steps"],1):
            assert r["messages"][2*k] == {"role":"assistant","content":s["text"]}
            assert r["messages"][2*k+1]["content"].startswith(s["observation"])
            if s["changed"]:
                assert s["observation"].startswith("Edited ") and "diagnostic" not in s["observation"]
        equations(r, raw, relevant, cfg["lam"], errors)
        # Replay even the historical labels on isolated rows for comparison only.
        if not v["eligible"]:
            untrusted = stripped(r)
            credit.process_credit(raw, base, untrusted["steps"], cfg["lam"])
            check = untrusted
        else:
            check = q
            close(q["reward"], r["reward"], errors, "retained_reward")
        for s, t in zip(r["steps"],check["steps"],strict=True):
            for k,value in s["credit"].items():
                close(value, t["credit"][k], errors, "upstream_"+k)
        per_attempt.append(dict(slot=i,original_reward=r["reward"], solved=r["solved"],
                                terminal_exit=r["final"]["rc"], strict_bad_turns=bad,
                                strict_bad_final=strict_bad(r["final"]), stop=r["stop"],
                                turns=len(r["steps"]), probes=sum("probe" in s for s in r["steps"]),
                                tokens=sum(len(s["output_ids"]) for s in r["steps"]),
                                **v))
    original_adv = [(r["rloo"], [s["advantage"] for s in r["steps"]]) for r in old]
    old_result = compare_group(old,6,errors,row["resolution"])
    for (a,advantages),r in zip(original_adv, old, strict=True):
        close(a,r["rloo"],errors,"recorded_rloo")
        for adv,s in zip(advantages,r["steps"],strict=True):
            close(adv,s["advantage"],errors,"recorded_advantage")
    strict = [r for r,v in zip(old,per_attempt,strict=True) if not (v["strict_bad_turns"] or v["strict_bad_final"])]
    complete = [r for r in audited if r["validity"]["category"] == "complete"]
    eligible = scored["trajectories"]
    final_complete = [r for r in eligible if r["validity"]["final_kind"] == "complete"]
    variants = dict(historical=old_result,
                    strict_v2=compare_group(strict if len(strict)==6 else [],6,errors),
                    complete_only=compare_group(complete,validity.MIN_VALID,errors),
                    intermediate_only=compare_group(final_complete,validity.MIN_VALID,errors),
                    verified=compare_group(eligible,validity.MIN_VALID,errors,scored["resolution"]),
                    verified_min4=compare_group(eligible,4,errors),
                    verified_min6=compare_group(eligible,6,errors))
    return dict(task=task, name=row["name"], seed=row["seed"], policy=row["policy"],
                observed_update="audit" in row, attempts=per_attempt, variants=variants)


def aggregate(groups):
    attempts = [r for g in groups for r in g["attempts"]]
    all_events = [ev for r in attempts for ev in r["events"] if ev["turn"] != "final"]
    damaged = [r for r in attempts if r["strict_bad_turns"] or r["strict_bad_final"]]
    restored = [r for r in damaged if not r["strict_bad_final"]]
    mixed = {g["name"] for g in groups if g["observed_update"]}
    def selected(policy):
        return {g["name"] for g in groups if g["variants"][policy]["resolution"] == "mixed"}
    strict = selected("strict_v2")
    lost = mixed - strict
    assert selected("historical") == mixed
    totals = {}
    for key in POLICIES:
        col = [g["variants"][key] for g in groups]
        admitted = [r for r in col if r["resolution"] not in ("insufficient_valid","identity_quarantine")]
        updates = [r for r in admitted if r["resolution"] == "mixed"]
        ids = sorted({g["task"] for g in groups if g["name"] in selected(key)})
        totals[key] = dict(available=sum(r["m"] for r in col), admitted=sum(r["m"] for r in admitted),
                           groups=len(admitted), discarded=len(groups)-len(admitted),
                           dispositions=dict(Counter(r["resolution"] for r in col)),
                           sizes=dict(sorted(Counter(str(r["m"]) for r in col).items())),
                           mixed=len(updates), binary_mixed=sum(r["binary_varied"] for r in admitted),
                           independent=len(ids), task_ids=ids,
                           recovered=len(selected(key) & lost) if key!="historical" else None,
                           mixed_attempts=sum(r["m"] for r in updates), mixed_tokens=sum(r["tokens"] for r in updates),
                           mixed_successes=sum(r["resolved"] for r in updates),
                           backward_tokens=sum(r["backward_tokens"] for r in updates),
                           nonzero_tokens=sum(r["nonzero_tokens"] for r in updates),
                           changed_baseline=sum(r["m"]<6 for r in updates),
                           max_abs_advantage=max((r["max_abs_advantage"] for r in updates), default=0))
    return dict(groups=len(groups), tasks=len({g["task"] for g in groups}), attempts=len(attempts),
                steps=sum(r["turns"] for r in attempts), probes=sum(r["probes"] for r in attempts),
                categories={c:sum(r["category"]==c for r in attempts)
                            for c in ("complete","model_syntax","infrastructure","unknown")},
                solved_by_category=dict(Counter(r["category"] for r in attempts if r["solved"])),
                categories_in_historical_mixed=dict(Counter(r["category"] for g in groups if g["observed_update"]
                    for r in g["attempts"])),
                lost_updates_with_only_intermediate_gaps=sum(g["name"] in lost and
                    not any(r["strict_bad_final"] for r in g["attempts"]) for g in groups),
                rejected_successes=sum(r["solved"] and not r["eligible"] for r in attempts),
                rejected_failures=sum(not r["solved"] and not r["eligible"] for r in attempts),
                unknown_with_syntax=sum(r["category"]=="unknown" and any(
                    e["kind"]=="model_syntax" for e in r["events"]) for r in attempts),
                damaged=len(damaged), recovered_collection=len(restored),
                recovered_solved=sum(r["solved"] for r in restored),
                recovered_admitted=sum(r["eligible"] for r in restored),
                recovered_solved_admitted=sum(r["solved"] and r["eligible"] for r in restored),
                syntax_terminal_admitted=sum(r["final_kind"]=="model_syntax" and r["eligible"] for r in attempts),
                bad_probes=len(all_events), exceptions=dict(Counter(e.get("exception","other") for e in all_events)),
                missing_by_evidence=dict(Counter(e["kind"] for e in all_events)),
                affected_updates=len(lost), policies=totals)


def replay_arm(arm, frozen, common, prior, identities, limit):
    root = ROOT/"runs"/("scale-"+arm)
    sources, errors, groups = {}, {}, []
    def bind(path):
        path = Path(path)
        h = sha256(path)
        name = path.relative_to(ROOT).as_posix()
        if name in frozen:
            assert frozen[name] == h, name
        sources[name] = h
        return path
    cfg, split, history = [read(bind(root/(k+".json"))) for k in ("config","split","train")]
    assert cfg["lam"] == (.2 if arm=="full" else 0) and cfg["k"] == 6
    assert len(split["train"]) == len(set(split["train"])) == 60 and len(history)==84
    events = [json.loads(l) for l in bind(root/"events.jsonl").read_text().splitlines()]
    assert not any(e.get("event")=="environment_error" for e in events)
    assert [{k:v for k,v in e.items() if k!="time"} for e in events if "name" in e] == history
    plan=read(bind(root/"retry-plan.manifest"))
    assert plan["train"]==split["train"] and plan["seed"]==cfg["seed"]
    assert [r["task"] for r in history]==split["train"]+plan["tasks"]
    assert len(list(root.glob("train-*.json.gz"))) == len(history)
    policy=history[0]["policy"]
    for index,row in enumerate(history[:limit]):
        task=row["task"]
        assert row["policy"]==policy and row["seed"]==cfg["seed"]+10000*row["epoch"]+100*split["train"].index(task)
        raw=read(bind(ROOT/f"data/raw/{task}.json"))
        check=read(bind(ROOT/f"data/scale/recheck/{task}.json"))
        bind(ROOT/f"data/archives/{task}.tar.gz")
        verify(task,raw,check)
        src=bind(root/(row["name"]+".json.gz"))
        with gzip.open(src,"rt") as f:
            trace=json.load(f)
        assert ("audit" in row)==(row["resolution"]=="mixed")
        if "audit" in row:
            path=ROOT/"artifacts"/root.name/Path(row["checkpoint"]).name/"audit.json"
            a=read(bind(path))
            assert a==row["audit"] and a["weight_delta_l2"]>0 and a["policy_before"]==policy!=a["policy"]
            assert math.isfinite(a["weight_delta_l2"]) and a["max_reload_logp_error"]<=.002
            stats=inspect_update(trace,a,cfg)
            errors["first_epoch_loss"]=max(stats["abs_error"],errors.get("first_epoch_loss",0))
            policy=a["policy"]
        actor=GuidedAgent(raw,turns=cfg["turns"],train=False)
        try:
            rec=group_evidence(row,trace,raw,check["checks"][0],actor.initial,cfg,check["relevant_files"],errors)
        finally:
            actor.close()
        rec.update(sha256=sources[src.relative_to(ROOT).as_posix()],common=task in common,
                   v2_common=task in prior)
        # Test-ID evidence was not stored in old gzip records. Recheck the three
        # affected tasks separately, never repair labels by hindsight.
        variants=rec["variants"]
        variants["verified_with_identities"]=variants["verified"]
        if task in identities:
            witness=identities[task]
            matches=[g for g in witness["groups"] if g["arm"]==arm and g["name"]==rec["name"]]
            assert len(matches)==1 and matches[0]["trace"]==rec["sha256"]
            if witness["ambiguous"]:
                assert task not in common
                variants["verified_with_identities"]=dict(m=0,resolution="identity_quarantine",tokens=0,slots=[])
            else:
                assert all(c in ("pass","aborted") for checks in matches[0]["checks"] for c in checks)
        groups.append(rec)
        if index%10==0:
            print("audited",arm,index+1,task,flush=True)
    totals=aggregate(groups)
    totals.update(optimizer_steps=sum(len(r["audit"]["epochs"]) for r in history[:limit] if "audit" in r),
                  max_abs_error=errors, events_with_environment_error=0)
    return groups, totals, sources, cfg


def main():
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,help="Write-once directory. Omit for console-only verification.")
    p.add_argument("--limit",type=int)
    args=p.parse_args()
    if args.limit is not None and (args.out or not 1<=args.limit<=84):
        p.error("limited runs are console-only")
    locks=read(ROOT/"results/pool-v2/v2/lock.json")["files"]
    prior=set(read(ROOT/"configs/split-pool-v2.json")["train"])
    common=set(load_release())
    identity_report=REPORT/"historical-identities.json"
    ids=read(identity_report)
    assert ids["script"]==sha256(ROOT/"scripts/rollout_identities.py")
    assert ids["guard"]==sha256(ROOT/"mile/target_identity.py")
    by_arm,summary,configs,sources={},{},{},{}
    for name in ARMS:
        g,s,hashes,cfg=replay_arm(name,locks,common,prior,ids["tasks"],args.limit)
        by_arm[name],summary[name],configs[name]=g,s,cfg
        sources.update(hashes)
        print(name, s["categories"],{k:(v["mixed"],v["independent"]) for k,v in s["policies"].items()},flush=True)
    assert dict(configs["full"],lam=0)==configs["zero"]
    assert [(r["name"],r["seed"]) for r in by_arm["full"]]==[(r["name"],r["seed"]) for r in by_arm["zero"]]
    merged=[dict(g,name=arm+"/"+g["name"]) for arm in ARMS for g in by_arm[arm]]
    summary["pooled"]=aggregate(merged)
    summary["common_subset"]=aggregate([g for g in merged if g["common"]])
    summary["v2_common_subset"]=aggregate([g for g in merged if g["v2_common"]])
    summary["protocol"]=dict(version=validity.VERSION,minimum=validity.MIN_VALID,k=validity.ATTEMPTS,
        historical_only=True,model_calls=0,collection_source="logged train probes; verified syntax in isolated Python 3.10",
        v2_lock=sha256(ROOT/"results/pool-v2/v2/lock.json"),release=sha256(RELEASE/"lock.json"),
        common="v2.1",identity_task_exclusions=[t for t,r in ids["tasks"].items() if r["ambiguous"]])
    if args.out:
        for path in (Path(__file__),ROOT/"mile/validity.py",ROOT/"mile/verified_rollout.py",
                     ROOT/"scripts/optimization.py",ROOT/"configs/split-pool-v2.json",SPLIT,
                     ROOT/"scripts/rollout_identities.py",ROOT/"mile/target_identity.py",identity_report,
                     RELEASE/"lock.json",ROOT/"results/pool-v2/v2/lock.json",
                     ROOT/"mile/agent.py",ROOT/"mile/credit.py",ROOT/"mile/worker.py",
                     ROOT/"SWE-MILE/rllm/rewards/milestone_reward.py", ROOT/"SWE-MILE/rllm/trainer/dynamic_sampling.py",
                     ROOT/"SWE-MILE/rllm/trainer/algorithms/rl_algo.py"):
            sources[path.resolve().relative_to(ROOT).as_posix()]=sha256(path)
        for key,records in by_arm.items():
            write_once(args.out/f"groups-{key}.json",records)
        write_once(args.out/"replay-inputs.json",dict(sorted(sources.items())))
        write_once(args.out/"replay.json",summary)
    print("pooled",summary["pooled"]["categories"],"affected",summary["pooled"]["affected_updates"])


if __name__=="__main__":
    main()
