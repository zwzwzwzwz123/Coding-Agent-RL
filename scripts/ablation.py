"""Verify paired training settings and attribute credit changes on identical recorded traces."""
from __future__ import annotations

import argparse
import collections
import json
import math
import re
import statistics
from audit import ROOT, read, trace, dump
from compare import write_csv
from optimization import credit_sign


def check_pair(full, other, partial=False):
    left, right = [ROOT/"runs"/name for name in (full,other)]
    a,b = read(left/"config.json"), read(right/"config.json")
    assert a["lam"] == .2 and b == dict(a,lam=0)
    assert read(left/"split.json") == read(right/"split.json")
    x,y = read(left/"train.json"),read(right/"train.json")
    assert x[0]["policy"] == y[0]["policy"]
    if not partial:
        for root in (left, right):
            events = [json.loads(line) for line in (root/"events.jsonl").read_text().splitlines()]
            assert any(e.get("event")=="completed" and e["mode"] in ("train","all") for e in events)
    first_full = next(r for r in x if "checkpoint" in r)
    first_zero = next(r for r in y if "checkpoint" in r)
    assert first_full["name"] == first_zero["name"] and first_full["seed"] == first_zero["seed"]
    aa,bb = [trace(root/(r["name"]+".json.gz")) for root,r in [(left,first_full),(right,first_zero)]]
    assert aa["policy"] == bb["policy"] and aa["task"] == bb["task"]
    rows, counts = [],collections.Counter()
    for i,(p,q) in enumerate(zip(aa["trajectories"],bb["trajectories"],strict=True),1):
        assert p["reward"] == q["reward"] and p["rloo"] == q["rloo"]
        assert p["state"] == q["state"] and p["final"]["results"] == q["final"]["results"]
        for j,(s,t) in enumerate(zip(p["steps"],q["steps"],strict=True),1):
            same_input = s["prompt_ids"] == t["prompt_ids"]
            same_output = s["output_ids"] == t["output_ids"]
            assert same_output and s["after"]==t["after"]
            assert s["credit"]["delta"] == t["credit"]["delta"]
            assert s["credit"]["fmt"] == t["credit"]["fmt"]
            assert t["credit"]["backward"] == 0.
            back = s["credit"]["backward"]
            assert math.isclose(s["advantage"]-t["advantage"], back, abs_tol=1e-10)
            without_time = lambda z: re.sub(r" in \d+\.\d+s", "", z["observation"])
            assert without_time(s) == without_time(t)
            counts["input_matches"] += int(same_input)
            counts["output_matches"] += int(same_output)
            counts["steps"] += 1
            counts["nonzero_backward"] += int(bool(credit_sign(back)))
            counts["changed_sign"] += int(credit_sign(s["advantage"])*credit_sign(t["advantage"]) < 0)
            counts["observation_timing_differences"] += int(s["observation"] != t["observation"])
            rows.append(dict(sample=i,turn=j,tool=s["tool"],same_input=int(same_input),
                same_output=int(same_output),rloo=p["rloo"],delta=s["credit"]["delta"],
                format_term=s["credit"]["fmt"]*.25,backward=back,full=s["advantage"],noback=t["advantage"]))
    assert counts["nonzero_backward"] > 0
    if a.get("stable_train_timings") or a.get("stable_test_timings"):
        assert counts["input_matches"] == counts["steps"]
    assert first_full["audit"]["policy"]!=first_zero["audit"]["policy"]
    data = {"config_delta":{"lam":[a["lam"],b["lam"]]},"initial":x[0]["policy"],"seed":a["seed"],
        "first_update":dict(task=first_full["task"],seed=first_full["seed"], **dict(counts),
            mean_abs_backward=statistics.fmean(abs(r["backward"]) for r in rows),
            max_abs_backward=max(abs(r["backward"]) for r in rows),
            full_after=first_full["audit"]["policy"],noback_after=first_zero["audit"]["policy"])}
    for name,history in ((full,x),(other,y)):
        accepted=[r for r in history if "checkpoint" in r]
        data[name]=dict(groups=len(history),updates=len(accepted),
            optimization_tokens=sum(r["audit"]["trained_tokens"] for r in accepted),
            sampled_attempts=sum(r["summary"]["n"] for r in history),
            sampled_tokens=sum(r["summary"]["generated"] for r in history),
            accepted=[r["name"] for r in accepted],last=accepted[-1]["audit"]["policy"])
    data["common_update_groups"] = sorted(set(data[full]["accepted"]) & set(data[other]["accepted"]))
    dest = ROOT/"results"/("ablation-"+full)
    if not partial:
        dest.mkdir(exist_ok=True,parents=True)
        write_csv(dest/"first-update.csv",rows)
        dump(dest/"comparison.json",data)
    print(full, other, dict(counts), "updates",data[full]["updates"],data[other]["updates"])
    return data


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("full")
    parser.add_argument("noback")
    parser.add_argument("--partial",action="store_true")
    options = parser.parse_args()
    check_pair(options.full, options.noback, options.partial)
