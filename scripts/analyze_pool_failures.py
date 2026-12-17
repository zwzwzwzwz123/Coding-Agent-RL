"""Offline train-only review. No eval splits, external calls or generation."""
from collections import Counter
import gzip
import json
from pool_local import ROOT, OUT, read, sha256, write_once


def summarize(arm):
    run = ROOT/"runs"/arm
    counts = Counter()
    groups = []
    updated = set()
    order = read(ROOT/"configs/split-scale.json")["train"]
    for r in read(run/"train.json"):
        t = r["task"]
        assert t in order and r["mode"] == "train"
        path = run/(r["name"]+".json.gz")
        with gzip.open(path,"rt",encoding="utf8") as f:
            obj = json.load(f)
        assert obj["task"] == t and obj["summary"] == r["summary"]
        trajectories = obj["trajectories"]
        assert [item["reward"] for item in trajectories] == r["summary"]["reward"]
        refs = set(read(ROOT/"data/scale/recheck"/(t+".json"))["relevant_files"])
        local = Counter()
        for item in trajectories:
            steps = item["steps"]
            probes = [s["probe"] for s in steps if s.get("probe")]
            observed = [x for x in probes+[item["final"]] if x["rc"] in (0,1) and not x["missing"]]
            local["read_related"] += int(any(p in refs and k=="read" for s in steps for p,k in s["exposures"]))
            local["edited_related"] += int(any(p in refs for s in steps for p in s["changed"]))
            local["edited_any"] += int(any(s["changed"] for s in steps))
            local["partial"] += int(any(0 < v["fixed"] < v["f2p"] for v in observed))
            local["progress"] += int(any(v["fixed"] > 0 for v in observed))
            local["incomplete"] += int(len(observed) != len(probes)+1)
            local["budget_stop"] += int(item["stop"]=="turns")
        if "audit" in r:
            counts["new_update_tasks_pass_"+str(r["epoch"])] += int(t not in updated)
            updated.add(t)
        if not r["summary"]["solved"]:
            counts["all_failed_groups"] += 1
            counts["all_failed_rollouts"] += len(trajectories)
            counts["multi_f2p_groups"] += int(trajectories[0]["final"]["f2p"]>1)
            for key, value in local.items():
                counts["groups_"+key] += int(value>0)
                counts["rollouts_"+key] += value
        groups.append(dict(task=t,pass_index=r["epoch"],path=path.relative_to(ROOT).as_posix(),
                           sha256=sha256(path),solved=r["summary"]["solved"],updated="audit" in r,**local))
    print(arm,counts)
    return dict(all_failed_and_update_counts=counts,groups=groups)


def collection_review(arm,summary):
    # Apply the proposed completeness gate offline. Never call missing tests a policy loss.
    affected, unaffected, kinds = [], set(), Counter()
    for row in summary["groups"]:
        if not row["updated"]:
            continue
        events = []
        with gzip.open(ROOT/row["path"],"rt",encoding="utf8") as f:
            trajectories = json.load(f)["trajectories"]
        for i,tr in enumerate(trajectories):
            checks = [(j,s["probe"]) for j,s in enumerate(tr["steps"]) if s.get("probe")]
            for step,check in checks+[("final",tr["final"])]:
                if not check["missing"] and check["rc"] in (0,1) and not (check["solved"] and check["rc"]):
                    continue
                label = next((key for key in ("SyntaxError","IndentationError","NameError","ImportError",
                                              "TypeError","AttributeError","ValueError")
                              if key in check.get("diagnostic","")),"other")
                kinds[label] += 1
                events.append(dict(trajectory=i,step=step,rc=check["rc"],missing=len(check["missing"]),
                                   diagnostic=label,log_sha256=check["log_sha256"]))
        if events:
            affected.append(dict(group=row["path"],task=row["task"],events=events))
        else:
            unaffected.add(row["task"])
    print(arm,"incomplete groups",len(affected),"unaffected unique",len(unaffected),kinds)
    return dict(incomplete_groups=affected,complete_update_tasks=sorted(unaffected),event_types=kinds)


if __name__=="__main__":
    review = {name:summarize(name) for name in ("scale-full","scale-zero")}
    write_once(OUT/"history-traces.json",review)
    write_once(OUT/"history-collection.json",{name:collection_review(name,doc) for name,doc in review.items()})
