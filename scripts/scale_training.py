"""Account for repeated tasks, token concentration and milestones without opening held-out outcomes."""
from __future__ import annotations
from collections import Counter
import math
from aggregate import read_csv
from audit import ROOT, dump, read, trace
from compare import write_csv
from scale_plan import BRANCHES

OUT = ROOT/"results/scale-training"


def tier_stats(rows, previous):
    accepted = [row for row in rows if "audit" in row]
    eligible = {r["task"] for r in rows} - previous
    newly = {r["task"] for r in accepted} - previous
    seconds = math.fsum(r["seconds"]+r.get("audit",{}).get("seconds",0) for r in rows)
    return dict(groups=len(rows), attempts=sum(r["summary"]["n"] for r in rows),
                updated=len(accepted), possible_new=len(eligible), new_tasks=len(newly),
                solved=sum(r["summary"]["solved"] for r in rows),
                trained=sum(r["audit"]["trained_tokens"] for r in accepted), seconds=round(seconds,3))


def paths(t, updated):
    steps = t["steps"]
    edits = [(i,s["probe"]) for i,s in enumerate(steps,1) if s.get("probe")]
    first = next((i for i,p in edits if p["solved"]),0)
    green = [i for i,s in enumerate(steps,1) if s["ok"] and s["observation"].startswith("pytest exit 0\n")]
    long_edits = [i for i,s in enumerate(steps,1) if s.get("changed") and len(s["output_ids"])>384]
    if edits:
        assert bool(edits[-1][1]["solved"]) == t["solved"]
    assert not t["solved"] or first
    post = [(i, p["solved"]) for i,p in edits if first and i>first]
    return dict(updated=int(updated),solved=int(t["solved"]),ever_solved=int(bool(first)),
                lost=int(bool(first) and not t["solved"]),
                changed_again=int(bool(post)),regressed_after_first=int(any(not x for _,x in post)),
                recovered=int(t["solved"] and any(not x for _,x in post)),
                first_solved_late=int(first>10),late_still_solved=int(first>10 and t["solved"]),
                success_with_long_edit=int(bool(long_edits) and t["solved"]),long_edits=len(long_edits),
                public_green=int(bool(green)), green_unsolved=int(bool(green) and not t["solved"]),
                first_edit_late=int(bool(edits) and edits[0][0]>10), edited=int(bool(edits)),
                before_first_edit_public_green=int(bool(green) and bool(edits) and green[0]<edits[0][0]),
                no_probe_progress=int(bool(edits) and not any(p["fixed"] for _,p in edits)))


def summarize():
    OUT.mkdir(parents=True,exist_ok=True)
    plan = read(ROOT/"configs/scale-retries.json")
    input_order = read_csv(ROOT/"results/scale-dev/retry-order.csv")
    tiers = {r["task"]:int(r["tier"]) for r in input_order if int(r["chosen"])}
    assert list(tiers) == plan["tasks"]
    summary, colors, records, overlap = {}, [], [], []
    for name in BRANCHES:
        src = ROOT/"runs"/name
        hist = read(src/"train.json")
        first = [r for r in hist if r["epoch"]==0]
        second = [r for r in hist if r["epoch"]==1]
        assert [r["task"] for r in first] == plan["train"]
        assert [r["task"] for r in second] == plan["tasks"]
        accepted = {r["task"] for r in first if "audit" in r}
        used = {r["task"] for r in hist if "audit" in r}
        colors.append(used)
        parts = [dict(run=name,stage="first",**tier_stats(first,set()))]
        for tier in sorted(set(tiers.values())):
            rows = [r for r in second if tiers[r["task"]]==tier]
            parts.append(dict(run=name,stage="retry-"+str(tier),**tier_stats(rows,accepted)))
        records.extend(parts)
        assert sum(p["new_tasks"] for p in parts)==len(used)
        actions, credit = Counter(),Counter()
        tokens, net = 0,0.
        for row in hist:
            assert row["mode"] == "train"
            group = trace(src/(row["name"]+".json.gz"))
            for t in group["trajectories"]:
                actions.update(paths(t,"audit" in row))
                if "audit" not in row:
                    continue
                for s in t["steps"]:
                    n = len(s["output_ids"])
                    c = s["credit"]
                    values = dict(rloo=t["rloo"],instant=c["delta"],format=.25*c["fmt"],future=c["backward"])
                    assert math.isclose(math.fsum(values.values()),s["advantage"],abs_tol=1e-10)
                    for key, value in values.items():
                        credit[key] += n*abs(value)
                    tokens += n
                    net += n*abs(s["advantage"])
        cov = read(ROOT/"results"/name/"coverage.json")
        assert set(cov["contributors"])==used
        assert actions["updated"]==cov["all"]["updated"]*6
        assert actions["solved"]==cov["all"]["solved"]
        assert actions["first_solved_late"]==cov["all"]["first_repair_late"]
        assert actions["green_unsolved"]==cov["all"]["public_passed_but_unsolved"]
        assert actions["lost"]==cov["all"]["lost_repair"]
        assert tokens == cov["all"]["trained"]
        actor = read(ROOT/"results"/name/"optimization.json")
        assert math.isclose(net/tokens,actor["mean_abs_advantage"])
        assert math.isclose(credit["future"]/tokens,actor["mean_abs_backward"])
        summary[name] = dict(rollouts=dict(actions),tokens=tokens,
            mean_abs_per_reply_token={k:v/tokens for k,v in credit.items()},
            abs_advantage_average=net/tokens,absolute_future_to_total=credit["future"]/net)
    a,b = colors
    for t in plan["train"]:
        overlap.append(dict(task=t, full=int(t in a),noback=int(t in b),
                            retry_tier=tiers.get(t,"")))
    summary["both"] = sorted(a&b)
    summary["full_only"] = sorted(a-b)
    summary["noback_only"] = sorted(b-a)
    summary["neither"] = sorted(set(plan["train"])-a-b)
    dump(OUT/"summary.json",summary)
    write_csv(OUT/"contribution.csv",overlap)
    write_csv(OUT/"tiers.csv",records)
    print("Both, full only, no backward only, neither",len(a&b),len(a-b),len(b-a),len(summary["neither"]))


if __name__ == "__main__":
    summarize()
