"""Read training logs and the train-side pilot only. No held-out scores."""
from collections import Counter, defaultdict
from pathlib import Path
from next_diagnostics import classify
from pool_local import ROOT, OLD, OUT, STORE, read, sha256
from pool_proof import csv_rows

TRAIN = ("full01", "full02", "guided01", "noback01", "noback02", "pilot01", "scale-full", "scale-zero")
PILOT = "next-pilot-a"


def history():
    by_task = defaultdict(dict)
    fingerprints = {}
    counts = {}
    train_ids = set(read(ROOT/"configs/split-scale.json")["train"])
    for name in (*TRAIN, PILOT):
        pilot = name == PILOT
        log = ROOT/"runs"/name/("base.json" if pilot else "train.json")
        fingerprints[log.relative_to(ROOT).as_posix()] = sha256(log)
        touched, updated = set(), set()
        total = Counter()
        for rec in read(log):
            task = rec["task"]
            assert pilot or task in train_ids
            stats = by_task[task].setdefault(name, Counter())
            if "environment_error" in rec:
                stats["errors"] += 1
                total["errors"] += 1
                continue
            touched.add(task)
            s = rec["summary"]
            n, solved = s["n"], s["solved"]
            mixed = len(set(s["reward"])) > 1
            assert len(s["reward"]) == n and sum(v > 0 for v in s["reward"]) == solved
            record = Counter(groups=1, rollouts=n, solved=solved, mixed=int(mixed),
                             success_variation=int(0 < solved < n),
                             all_failed=int(solved == 0), all_solved=int(solved == n),
                             edits=s["edits"], generated=s["generated"])
            if not pilot:
                assert ("audit" in rec) == mixed
            if "audit" in rec:
                a = rec["audit"]
                assert rec["checkpoint"] and a["policy_before"] == rec["policy"] != a["policy"]
                assert a["trained_tokens"] > 0 and a["weight_delta_l2"] > 0 and a["epochs"]
                assert any(e["grad_norm"] > 0 for e in a["epochs"])
                evidence = ROOT/"artifacts"/name/Path(rec["checkpoint"]).name/"audit.json"
                saved = read(evidence)
                assert all(saved[key] == a[key] for key in
                           ("policy_before","policy","trained_tokens","weight_delta_l2","epochs"))
                fingerprints[evidence.relative_to(ROOT).as_posix()] = sha256(evidence)
                record.update(updates=1, steps=len(a["epochs"]), trained_tokens=a["trained_tokens"])
                updated.add(task)
            total.update(record)
            stats.update(record)
        counts[name] = dict(total, sampled_tasks=len(touched), updated_tasks=len(updated))
    features = ROOT/"results/next-pilot-a/task-features.csv"
    fingerprints[features.relative_to(ROOT).as_posix()] = sha256(features)
    for row in csv_rows(features):
        s = by_task[row["task"]][PILOT]
        assert s["rollouts"] == int(row["trajectories"] or 0)
        assert s["mixed"] == int(row["terminal_reward_difference"] or 0)
        for key in ("any_reference_read", "any_reference_modified", "any_partial_f2p"):
            if row[key]:
                s[key] = int(row[key])
    return by_task, counts, fingerprints


def attempts():
    """Keep every attempt while counting a retried task only once."""
    rows = defaultdict(list)
    sensitivity = set(read(ROOT/"data/next/a-target-check/summary.json")["tasks"])
    for label in "ab":
        for r in csv_rows(OLD/f"{label}-qualification.csv"):
            t = r["task"]
            status = "strict" if r["eligible"] == "1" else r["reason"]
            first = ROOT/"data/next"/label/"first"/(t+".json")
            second = ROOT/"data/next"/label/"recheck"/(t+".json")
            assert sha256(first) == r["first_sha256"]
            diag = classify(read(first), read(second) if second.exists() else None, r, t in sensitivity)
            rows[t].append(dict(batch=label, result=status,
                                diagnosis=diag["classification"], modules=diag["modules"],
                                evidence=f"results/next-pool/{label}-qualification.csv"))
    for file in sorted((OLD/"dependency-repair").glob("*-qualification.csv")):
        for r in csv_rows(file):
            label = "repair-"+r["repaired_environment"]
            rows[r["task"]].append(dict(batch=label, result="strict" if
                r["eligible_for_candidate_pool"] == "1" else r["reason"],
                evidence=file.relative_to(ROOT).as_posix()))
    # Timestamp order matters only for reporting original failures and recovery.
    runs = sorted((OUT/"runs").glob("*.json"),
                  key=lambda x:(ROOT/f"logs/pool-{x.stem}-screen.log").read_text().split()[0])
    batches = {}
    for run in runs:
        label = run.stem
        lines = (ROOT/f"logs/pool-{label}-screen.log").read_text().splitlines()
        elapsed = sum(float(l.split()[1]) for l in lines if l.startswith("elapsed "))
        count = Counter()
        for f in sorted((STORE/label/"summary").glob("*.json")):
            s = read(f)
            t = s["task"]
            count["screened"] += 1
            if s["status"] == "strict":
                count["strict"] += 1
                count["rescued"] += int(bool(rows[t]))
            rows[t].append(dict(batch=label, result=s["reason"] or s["status"],
                                diagnosis=s["diagnosis"]["classification"],
                                modules=s["diagnosis"]["modules"], evidence=f.relative_to(ROOT).as_posix()))
        batches[label] = dict(count, seconds=round(elapsed,3),
                              strict_per_minute=round(60*count["strict"]/elapsed,2) if elapsed else None)
    return rows, batches
