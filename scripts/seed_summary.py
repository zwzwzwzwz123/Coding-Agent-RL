"""Average over the same two trained policies per arm, then resample unique tasks."""
from __future__ import annotations

import statistics

from audit import ROOT, read, dump
from compare import write_csv
from aggregate import read_csv, compare_rows
from scale_eval import cluster


def summarize(aligned=False):
    names = ("matched01-all", "matched02-all") if aligned else ("paired-all", "replicated-all")
    studies = [ROOT/"results"/name for name in names]
    meta = [read(p/"summary.json") for p in studies]
    assert meta[0]["policies"]["base"] == meta[1]["policies"]["base"]
    assert meta[0]["config"] == meta[1]["config"]
    assert len({s["policies"][k] for s in meta for k in ("full","noback")}) == 4
    panels = [{r["task"]:r for r in read_csv(p/"tasks.csv")} for p in studies]
    tasks = [task for task in panels[0] if task in panels[1]]
    rows, groups = [], {m:[] for m in ("base","full","noback")}
    for task in tasks:
        a,b = [p[task] for p in panels]
        assert a["base_attempts"] == b["base_attempts"]
        out = {"task":task,"partition":a["partition"]}
        for m in groups:
            values = [int(s[m])/4 for s in (a,b)]
            if m!="base":
                out[m+"_seed1"],out[m+"_seed2"] = values
            out[m] = statistics.fmean(values)
            groups[m].append({"task":task,"passed":[out[m]]})
        out["full_minus_noback"] = out["full"]-out["noback"]
        out["full_minus_base"] = out["full"]-out["base"]
        rows.append(out)
    result = {"tasks":len(tasks), "seeds":[271828,161803], "attempts_per_model_per_task":4,
              "base_reused":True, "mean_rates":{m:statistics.fmean(r[m] for r in rows) for m in groups}}
    for a,b in (("full","base"),("noback","base"),("full","noback")):
        result[a+"_minus_"+b] = compare_rows(groups[b],groups[a])
        result[a+"_minus_"+b]["repo_cluster_interval"] = cluster(groups[b],groups[a])
    for name in ("full_minus_base","noback_minus_base","full_minus_noback"):
        result[name].pop("gain_any")
        result[name].pop("lost_any")
    dest = ROOT/"results"/("two-seeds-matched" if aligned else "two-seeds")
    dest.mkdir(exist_ok=True,parents=True)
    dump(dest/"summary.json",result)
    write_csv(dest/"tasks.csv",rows)
    print(len(tasks),result["mean_rates"])


if __name__=="__main__":
    summarize()
    if (ROOT/"results/matched02-all/summary.json").is_file():
        summarize(aligned=True)
