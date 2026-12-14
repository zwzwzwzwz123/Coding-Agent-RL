"""Paired per-task evaluation. Summaries can be regenerated without GPU access."""
from __future__ import annotations
import argparse
import csv
import random
import statistics
from audit import ROOT, read, dump, trace


def score(rows):
    valid = [r for r in rows if "passed" in r]
    if not valid:
        raise RuntimeError("no valid tasks")
    k = len(valid[0]["passed"])
    assert k and all(len(r["passed"]) == k for r in valid)
    successes = sum(sum(r["passed"]) for r in valid)
    first = sum(r["passed"][0] for r in valid)
    any_pass = sum(any(r["passed"]) for r in valid)
    total = len(valid)
    return dict(tasks=total, attempts=k*total, k=k, solved_first=first, first_rate=first/total,
                solved_attempts=successes, avg_rate=successes/(k*total), solved_any=any_pass,
                any_rate=any_pass/total, seconds=sum(r["seconds"] for r in valid),
                generated=sum(r["summary"]["generated"] for r in valid),
                turns=sum(r["summary"]["turns"] for r in valid),
                edits=sum(r["summary"]["edits"] for r in valid),
                invalid=sum(r["summary"]["invalid"] for r in valid),
                tool_errors=sum(r["summary"]["tool_errors"] for r in valid),
                context_stops=sum(r["summary"]["stops"].get("context",0) for r in valid),
                submits=sum(r["summary"]["stops"].get("submit",0) for r in valid))


def paired(before, after):
    """Paired task bootstrap. The four attempts on each task stay together."""
    assert len(before) == len(after) and before
    assert [r["task"] for r in before] == [r["task"] for r in after]
    x = [statistics.fmean(b["passed"])-statistics.fmean(a["passed"]) for a,b in zip(before, after)]
    rng = random.Random(42)
    n = len(x)
    d = sorted(sum(rng.choices(x, k=n))/n for _ in range(20000))
    return dict(delta_avg=statistics.fmean(x), paired_interval=[d[500],d[19499]],
                more=sum(v>0 for v in x), less=sum(v<0 for v in x), tied=sum(v==0 for v in x),
                gain_any=[a["task"] for a,b in zip(before,after) if not any(a["passed"]) and any(b["passed"])],
                lost_any=[a["task"] for a,b in zip(before,after) if any(a["passed"]) and not any(b["passed"])])


def check_group(group, row, cfg, expected_policy):
    assert group["mode"] == "eval" and group["policy"] == expected_policy
    assert group["seed"] == row["seed"] and group["task"] == row["task"]
    assert len(group["trajectories"]) == len(row["passed"]) == cfg["eval_k"]
    task = read(ROOT / "data/raw" / (row["task"] + ".json"))
    target = set(task["FAIL_TO_PASS"] + task["PASS_TO_PASS"])
    attempts = []
    initial_prompt = group["trajectories"][0]["messages"][:2]
    for j, t in enumerate(group["trajectories"]):
        assert t["task"] == row["task"] and t["messages"][:2] == initial_prompt
        assert len(t["messages"]) == 2+len(t["steps"])*2
        grades = t["final"]["results"]
        assert set(grades) == target
        passed = all(v == "PASSED" for v in grades.values())
        assert passed == t["solved"] == bool(row["passed"][j])
        assert t["solved"] == bool(t["reward"])
        assert t["steps"] and len(t["steps"]) <= cfg["turns"]
        for turn, s in enumerate(t["steps"]):
            assert not ({"advantage","probe","credit"} & s.keys())
            assert s["policy"] == expected_policy
            assert len(s["prompt_ids"]) + len(s["output_ids"]) <= cfg["context"]
            assert len(s["output_ids"]) <= cfg["max_new"]
            assert s["sample_seed"] == row["seed"] + turn
            assert t["messages"][2+turn*2]["content"] == s["text"]
            assert t["messages"][3+turn*2]["content"].startswith(s["observation"])
        assert t["messages"][0]["role"] == "system"
        assert t["messages"][1]["role"] == "user"
        assert task["test_patch"] not in t["messages"][1]["content"]
        assert task["patch"] not in t["messages"][1]["content"]
        summary = dict(task=row["task"],attempt=j+1,solved=int(passed), fixed=t["final"]["fixed"],
                       f2p=t["final"]["f2p"],stable=t["final"]["stable"],p2p=t["final"]["p2p"],
                       missing=len(t["final"]["missing"]), stop=t["stop"],turns=len(t["steps"]),
                       edited=int(bool(t["patch"])),invalid=sum(not s["valid"] for s in t["steps"]),
                       tokens=sum(len(s["output_ids"]) for s in t["steps"]), state=t["state"],
                       seed=group["seed"], policy=expected_policy)
        attempts.append(summary)
    return attempts, initial_prompt


def write_csv(dst, rows):
    with dst.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def compare(studies, output):
    if len({s[0] for s in studies}) != len(studies):
        raise ValueError("Each policy needs a unique label")
    dest = ROOT / "results" / output
    dest.mkdir(exist_ok=True, parents=True)
    all_rows, details, initial_prompts, problems, policies = {}, [], {}, [], {}
    eval_settings = None
    order = []
    for label, run, phase in studies:
        src = ROOT / "runs" / run
        cfg, split = read(src / "config.json"), read(src / "split.json")
        eval_cfg = {k:cfg.get(k) for k in ("eval_k","turns","context","max_new","eval_temperature","eval_seed")}
        eval_cfg["scaffold"] = cfg.get("scaffold", "original")
        for key in ("stable_test_timings", "scale_recheck", "stable_repr"):
            if cfg.get(key):
                eval_cfg[key] = True
        eval_settings = eval_settings or eval_cfg
        if eval_settings != eval_cfg:
            raise RuntimeError("nonmatching evaluation budget")
        assert not set(split["train"]) & set(split["eval"])
        rows = read(src / (phase + ".json"))
        if [r["task"] for r in rows] != split["eval"]:
            raise RuntimeError(f"incomplete or reordered evaluation: {run} {phase}")
        if not order:
            order = split["eval"]
        assert order == split["eval"]
        valid = {}
        for i, r in enumerate(rows):
            if "environment_error" in r:
                problems.append({"label":label, **r})
                continue
            if label not in policies:
                policies[label] = r["policy"]
            assert r["policy"] == policies[label]
            assert r["seed"] == cfg.get("eval_seed", 908321) + i*100
            g = trace(src / (r["name"] + ".json.gz"))
            attempts, prompts = check_group(g, r, cfg, policies[label])
            assert prompts == initial_prompts.setdefault(r["task"], prompts)
            details.extend(dict(model=label, **a) for a in attempts)
            valid[r["task"]] = r
        all_rows[label] = valid
    common = [t for t in order if all(t in table for table in all_rows.values())]
    groups = {k:[v[i] for i in common] for k,v in all_rows.items()}
    summaries = {k:score(v) for k,v in groups.items()}
    named = list(groups)
    deltas = {f"{b}_minus_{a}":paired(groups[a],groups[b]) for i,a in enumerate(named) for b in named[i+1:]}
    by_task = []
    for task in common:
        row = {"task":task}
        for k, data in all_rows.items():
            row[k] = sum(data[task]["passed"])
            row[k+"_attempts"] = " ".join(str(x) for x in data[task]["passed"])
        by_task.append(row)
    assert len(set(policies.values())) == len(policies), "expected distinct checkpoints"
    assert len(policies) == len(studies)
    dump(dest/"summary.json",dict(config=eval_settings,policies=policies,
        intended=len(order),common=len(common),environment_errors=problems,metrics=summaries,paired=deltas))
    write_csv(dest/"tasks.csv",by_task)
    write_csv(dest/"attempts.csv",details)
    for k,v in summaries.items():
        print(k,"first",v["solved_first"],"any",v["solved_any"],"/",v["tasks"],"avg",v["solved_attempts"],"/",v["attempts"])
    print("environment errors",len(problems))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--study", action="append", nargs=3, required=True, metavar=("LABEL","RUN","PHASE"))
    p.add_argument("--output", default="paired")
    args = p.parse_args()
    compare(args.study, args.output)
