"""Training-only test of whether early rollout evidence predicts a useful RL group."""
from __future__ import annotations
from collections import Counter
from audit import ROOT, dump, read, trace
from aggregate import read_csv
from compare import write_csv
from scale_plan import BRANCHES


def trajectory_features(t):
    probes = [s["probe"] for s in t["steps"] if s.get("probe")]
    rates = [p["fixed"]/p["f2p"] for p in probes]
    green = any(s["ok"] and s["observation"].startswith("pytest exit 0\n") for s in t["steps"])
    return dict(solved=int(t["solved"]), ever_fixed=int(any(p["fixed"] for p in probes)),
                max_f2p=max(rates, default=0.0), public_green=int(green),
                edits=int(any(s["changed"] for s in t["steps"])),
                attempts=len(probes))


def analyze():
    first, retry = {}, {}
    history_by_run = {}
    pilot_groups = []
    for run in BRANCHES:
        rows = read(ROOT/"runs"/run/"train.json")
        assert len(rows)>=60 and all(r["mode"]=="train" for r in rows)
        history_by_run[run] = rows
        first[run] = [r for r in rows if r["epoch"]==0]
        retry[run] = {r["task"]:r for r in rows if r["epoch"]==1}
        initial_policy = first[run][0]["policy"]
        for index, row in enumerate(first[run]):
            group=trace(ROOT/"runs"/run/(row["name"]+".json.gz"))
            ts=group["trajectories"]
            assert len(ts)==6
            f=[trajectory_features(t) for t in ts]
            updated=int("audit" in row)
            assert updated==int(len(set(row["summary"]["reward"]))>1)
            detail=dict(run=run,task=row["task"],index=index,policy_is_initial=int(row["policy"]==initial_policy),
                        prior_updates=sum("audit" in x for x in first[run][:index]),
                        group_update=updated,reward_spread=int(len(set(row["summary"]["reward"]))>1),
                        solved=sum(x["solved"] for x in f),partial=sum(x["ever_fixed"] for x in f),
                        public_green=sum(x["public_green"] for x in f),edited=sum(x["edits"] for x in f),
                        best_f2p=max(x["max_f2p"] for x in f))
            for n in range(2,7):
                prefix=len({x["solved"] for x in f[:n]})>1
                detail[f"first_{n}_outcomes_mixed"] = int(prefix)
                detail[f"first_{n}_hit"] = int(prefix and updated)
                detail[f"first_{n}_false_positive"] = int(prefix and not updated)
                detail[f"first_{n}_false_negative"] = int(not prefix and updated)
            pilot_groups.append(detail)
    # Group statistics for prefix heterogeneity. This tests a sufficient signal only.
    prefix, features = [], []
    for run in BRANCHES:
        for row in first[run]:
            group=trace(ROOT/"runs"/run/(row["name"]+".json.gz"))
            f=[trajectory_features(t) for t in group["trajectories"]]
            y=int("audit" in row)
            for n in range(2,7):
                sig=int(len({x["solved"] for x in f[:n]})>1)
                prefix.append((n,sig,y))
            features.append(dict(run=run,task=row["task"],updated=y,
                partial=int(any(x["ever_fixed"] for x in f)),green=int(any(x["public_green"] for x in f)),
                edited=int(any(x["edits"] for x in f)),solved=int(any(x["solved"] for x in f))))
    tables=[]
    for n in range(2,7):
        obs=[x for x in prefix if x[0]==n]
        tp=sum(sig and y for _,sig,y in obs); fp=sum(sig and not y for _,sig,y in obs)
        fn=sum(not sig and y for _,sig,y in obs); tn=sum(not sig and not y for _,sig,y in obs)
        tables.append(dict(method=f"first_{n}_solved_outcomes_differ",groups=len(obs),tp=tp,fp=fp,fn=fn,tn=tn,
            precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,
            coverage=(tp+fp)/len(obs),full_group_updates=sum(y for _,_,y in obs)))
    for key in ("partial","green","edited","solved"):
        tp=sum(x[key] and x["updated"] for x in features); fp=sum(x[key] and not x["updated"] for x in features)
        fn=sum(not x[key] and x["updated"] for x in features);tn=sum(not x[key] and not x["updated"] for x in features)
        tables.append(dict(method=f"any_{key}_across_6",groups=len(features),tp=tp,fp=fp,fn=fn,tn=tn,
            precision=tp/(tp+fp) if tp+fp else None,recall=tp/(tp+fn) if tp+fn else None,
            coverage=(tp+fp)/len(features),full_group_updates=sum(x["updated"] for x in features)))
    retry_stats=[]
    chosen=read(ROOT/"configs/scale-retries.json")["tasks"]
    retry_order={r["task"]:r for r in read_csv(ROOT/"results/scale-dev/retry-order.csv")}
    for task in chosen:
        row = retry_order[task]
        for run in BRANCHES:
            first_row=next(r for r in first[run] if r["task"]==task)
            later=retry[run][task]
            g=trace(ROOT/"runs"/run/(first_row["name"]+".json.gz"))
            feats=[trajectory_features(t) for t in g["trajectories"]]
            retry_stats.append(dict(task=task,run=run,tier=row["tier"],first_updated=int("audit" in first_row),
                first_partial=int(any(x["ever_fixed"] for x in feats)),first_best_f2p=max(x["max_f2p"] for x in feats),
                first_solved=sum(x["solved"] for x in feats),retry_updated=int("audit" in later),
                retry_solved=later["summary"]["solved"],retry_resolution=later["resolution"]))
    write_csv(ROOT/"results/next-pool/retry-transition.csv",retry_stats)
    write_csv(ROOT/"results/next-pool/pilot-prediction.csv",tables)
    write_csv(ROOT/"results/next-pool/pilot-groups.csv",pilot_groups)
    initial = {run:{r["task"] for r in rows if r["epoch"]==0 and "audit" in r}
               for run,rows in history_by_run.items()}
    final = {run:{r["task"] for r in rows if "audit" in r} for run,rows in history_by_run.items()}
    full, zero = BRANCHES
    transition = dict(initial={"scale-full":sorted(initial[full]),"scale-zero":sorted(initial[zero]),
                               "intersection":sorted(initial[full]&initial[zero]),
                               "union":sorted(initial[full]|initial[zero])},
                      after_retries={"scale-full":sorted(final[full]),"scale-zero":sorted(final[zero]),
                                     "intersection":sorted(final[full]&final[zero]),
                                     "union":sorted(final[full]|final[zero])},
                      retry_new_full=sorted(final[full]-initial[full]),
                      retry_new_zero=sorted(final[zero]-initial[zero]),
                      retry_new_already_seen_opposite={"scale-full":sorted((final[full]-initial[full])&initial[zero]),
                                                       "scale-zero":sorted((final[zero]-initial[zero])&initial[full])})
    dump(ROOT/"results/next-pool/unique-task-transition.json",transition)
    print("Training-only pilot predictor",tables,flush=True)
    c=Counter((r["tier"],r["retry_updated"]) for r in retry_stats)
    print("Retry transition tier x update",dict(c),flush=True)


if __name__=="__main__":
    analyze()
