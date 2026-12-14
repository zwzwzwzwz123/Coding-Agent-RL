"""Reconcile predictions, replays, policy digests and timings for completed runs."""
from __future__ import annotations

import argparse
from collections import Counter
import datetime as dt
import json
import math
import re

from audit import ROOT, read, dump, trace
from compare import write_csv


def interruptions(src, events):
    """Locate aborted launches, including logs from before error events were added."""
    starts = [i for i,e in enumerate(events) if e.get("event") == "start"]
    result = []
    for i, j in zip(starts, starts[1:]):
        current = events[i]
        if any(e.get("event") == "completed" for e in events[i:j]):
            continue
        recorded = [e for e in events[i:j] if e.get("event") == "environment_error"]
        row = dict(run=src.name, start=current["time"], next_start=events[j]["time"],
                   mode=current["mode"], environment_error=bool(recorded),
                   task=recorded[-1]["task"] if recorded else None,
                   reason=recorded[-1]["reason"] if recorded else None)
        if not recorded:
            log = ROOT/"logs"/f"{src.name}-{current['mode']}.log"
            if log.is_file():
                lines = log.read_text(encoding="utf8",errors="replace").splitlines()
                in_window = False
                for line in lines:
                    if re.match(r"^\d{4}-\d\d-\d\dT",line):
                        in_window = current["time"] <= line.split()[0] < events[j]["time"]
                    if not in_window:
                        continue
                    if " begin train-" in line:
                        row["task"] = line.split()[3]
                    if line.startswith("mile.sandbox.EnvironmentError:"):
                        row.update(environment_error=True,reason=line)
                        break
                    if line.startswith("RuntimeError: Worker exit 255"):
                        row.update(reason="SSH worker transport exited with code 255 during the controller request")
                        break
        result.append(row)
    return result


def verify_phase(src, phase, expected, cfg, split):
    dst = ROOT/"results"/src.name
    entries = read(src/(phase+".json"))
    replay = read(dst/(phase+"-replay.json"))
    tokens = read(dst/(phase+"-tokens.json"))
    tool_stats = read(dst/(phase+"-diagnostics.json"))["total"]
    data = Counter()
    seen = set()
    policies = set()
    solved_tasks = set()
    if phase!="train":
        assert [r["task"] for r in entries] == split["eval"]
    for e in entries:
        if "environment_error" in e:
            data["environment_errors"] += 1
            continue
        key = e["name"]+".json.gz"
        assert key not in seen
        seen.add(key)
        g = trace(src/key)
        assert g["policy"] == e["policy"] and g["summary"] == e["summary"]
        policies.add(e["policy"])
        if phase != "train":
            assert e["policy"] == expected
        n = cfg["k"] if phase=="train" else cfg["eval_k"]
        assert len(replay[key]) == len(g["trajectories"]) == n
        for i,(t,rep) in enumerate(zip(g["trajectories"],replay[key],strict=True)):
            assert t["solved"] == rep["solved"] and rep["matched"] and rep["state"] == t["state"]
            assert rep["fixed"] == t["final"]["fixed"] and rep["stable"] == t["final"]["stable"]
            assert rep["missing"] == len(t["final"]["missing"])
            assert [p["turn"] for p in rep["probes"]] == [j for j,s in enumerate(t["steps"],1) if s.get("probe")]
            assert all(p["matched"] for p in rep["probes"])
            if phase!="train":
                assert bool(e["passed"][i]) == t["solved"] and not rep["probes"]
            data["replayed_probes"] += len(rep["probes"])
            data["replayed_finals"] += 1
            data["solved"] += int(t["solved"])
            if t["solved"]:
                solved_tasks.add(e["task"])
            if t["final"]["missing"]:
                data["missing_terminal_tests"] += 1
        data["groups"] += 1
        data["rollout_s"] += g["seconds"]
        data["update_s"] += e.get("audit",{}).get("seconds",0.)
        data["updates"] += int("audit" in e)
        data["optimizer_steps"] += len(e.get("audit",{}).get("epochs",[]))
        data["trained_tokens"] += e.get("audit",{}).get("trained_tokens",0)
        data["masked_tokens"] += e.get("audit",{}).get("masked_prompt_tokens",0)
        data["turns"] += g["summary"]["turns"]
        data["generated"] += g["summary"]["generated"]
    assert seen == set(replay)
    assert data["groups"] == tokens["groups"]
    assert data["generated"] == tokens["generated_tokens"] == tool_stats["generated"]
    assert data["turns"] == tokens["turns"] == tool_stats["turns"]
    assert data["replayed_finals"] == tool_stats["n"] and data["solved"] == tool_stats["solved"]
    assert data["replayed_probes"] == tool_stats["probes"]
    assert data["trained_tokens"] == tokens.get("update_reply_tokens",0)
    assert data["masked_tokens"] == tokens.get("update_masked_tokens",0)
    if phase == "train":
        audit = read(dst/"train-audit.json")
        assert audit["last"] == expected and audit["initial"] == entries[0]["policy"]
        assert audit["verified"]["policy_changes"] == data["updates"]
        assert math.isclose(audit["verified"]["update_s"],data["update_s"])
        final = read(ROOT/"artifacts"/src.name/f"step-{data['updates']:03d}"/"audit.json")
        assert final["policy"] == expected
        if src.name != "pilot01":
            assert read(dst/"peft-load.json")["policy"] == expected
    return dict(run=src.name,phase=phase,groups=data["groups"],attempts=data["replayed_finals"],
        solved=data["solved"],solved_unique=len(solved_tasks),turns=data["turns"],generated=data["generated"],
        edits=tool_stats["edits"],ran_public_tests=tool_stats["tests_ran"],test_requests=tool_stats["tests_requested"],
        invalid=tool_stats["invalid"],context_stops=tool_stats["stop"].get("context",0),
        env_errors=data["environment_errors"],missing_attempts=data["missing_terminal_tests"],
        probes=data["replayed_probes"],updates=data["updates"],optimizer_steps=data["optimizer_steps"],
        trained_tokens=data["trained_tokens"],masked_tokens=data["masked_tokens"],
        sample_env_s=round(data["rollout_s"],3),update_s=round(data["update_s"],3),
        policy=expected)


def completed_seconds(events):
    """Sum non-overlapping completed launches within a run, excluding gaps and aborted launches."""
    elapsed = 0
    start = None
    for event in events:
        if event.get("event")=="start":
            start = dt.datetime.fromisoformat(event["time"])
        elif event.get("event")=="completed":
            end = dt.datetime.fromisoformat(event["time"])
            assert start is not None and end >= start
            elapsed += int((end-start).total_seconds())
            start = None
    return elapsed


def audit_all(runs, output="evidence"):
    results, timing, incidents = [],[],[]
    def trained(name):
        return read(ROOT/"results"/name/"train-audit.json")["last"]
    primary = "scale-full" if "scale-full" in runs else "full01"
    base = read(ROOT/"results"/primary/"train-audit.json")["initial"]
    for name in runs:
        src=ROOT/"runs"/name
        cfg, split = read(src/"config.json"),read(src/"split.json")
        events = [json.loads(line) for line in (src/"events.jsonl").read_text(encoding="utf8").splitlines()]
        assert events and events[-1].get("event") == "completed"
        start = dt.datetime.fromisoformat(events[0]["time"])
        finish = dt.datetime.fromisoformat(events[-1]["time"])
        attempts = [r for r in events if r.get("event")=="start"]
        failures = [r for r in events if r.get("event")=="environment_error"]
        aborted = interruptions(src, events)
        incidents.extend(aborted)
        # A launch can fail before any error event is persisted. Count that case once.
        unrecorded = sum(1 for a in aborted if a["environment_error"] and a["mode"] in ("train","all")
                         and not any(a["start"] <= r["time"] < a["next_start"] for r in failures))
        phases=[p.stem for p in sorted(src.glob("*.json")) if p.stem not in ("config","split")]
        if "train" in phases:
            assert read(ROOT/"results"/name/"train-audit.json")["initial"] == base
        for phase in phases:
            saved = {r["checkpoint"] for r in attempts
                     if r.get("checkpoint") and r.get("label","post")==phase}
            if phase=="base":
                checkpoint=base
            elif saved:
                assert len(saved)==1
                key, = saved
                run_name, step_name = key.split("/")[1:]
                record, = [e for e in read(ROOT/"runs"/run_name/"train.json") if e.get("checkpoint")==key]
                checkpoint=record["audit"]["policy"]
                assert read(ROOT/"artifacts"/run_name/step_name/"audit.json")["policy"]==checkpoint
            elif phase in {"full","noback"}:
                checkpoint=trained(phase+("02" if name=="extra02" else "01"))
            elif phase=="post" and name=="guidedextra01":
                checkpoint=trained("guided01")
            elif phase=="aligned":
                plan=read(ROOT/"results"/("matched"+name[-2:]+"-all")/"plan.json")
                checkpoint, = [r["policy"] for r in plan["arms"].values() if r["updates"]>plan["updates"]]
            else:
                checkpoint=trained(name)
            results.append(verify_phase(src,phase,checkpoint,cfg,split))
        selected=[row for row in results if row["run"]==name]
        seconds=round(sum(r["sample_env_s"]+r["update_s"] for r in selected),3)
        timing.append(dict(run=name,start=start.isoformat(),finish=finish.isoformat(),
            wall_seconds=int((finish-start).total_seconds()),recorded_seconds=seconds,
            completed_launch_seconds=completed_seconds(events),
            worker_starts=len(attempts),interrupted_launches=len(aborted),train_environment_errors=len(failures)+unrecorded,
            evaluation_environment_errors=sum(r["env_errors"] for r in selected),actual_gpu_count=1))
    dest=ROOT/"results"/output
    dest.mkdir(parents=True,exist_ok=True)
    write_csv(dest/"phases.csv",results)
    write_csv(dest/"timing.csv",timing)
    dump(dest/"interruptions.json",incidents)
    summary = {k:sum(r[k] for r in results) for k in ("attempts","turns","generated","probes","updates",
        "optimizer_steps","trained_tokens","masked_tokens","sample_env_s","update_s","env_errors","missing_attempts")}
    summary["train_attempts"]=sum(r["attempts"] for r in results if r["phase"]=="train")
    summary["eval_attempts"]=summary["attempts"]-summary["train_attempts"]
    summary["train_environment_errors"]=sum(r["train_environment_errors"] for r in timing)
    summary["interrupted_launches"]=len(incidents)
    summary["run_elapsed_s"]=sum(r["wall_seconds"] for r in timing)
    summary["completed_launch_seconds"]=sum(r["completed_launch_seconds"] for r in timing)
    summary["runs"]=runs
    dump(dest/"summary.json",summary)
    print(summary)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("runs",nargs="+")
    p.add_argument("--output",default="evidence")
    opts=p.parse_args()
    audit_all(opts.runs,opts.output)
