"""Estimate serial 6000D wall time from complete runs. Never read held-out grades."""
from datetime import datetime
import json,statistics
from v2_local import ROOT,OUT,read,sha256,write_once

def observed():
    raw={}
    events={}
    for name in ("scale-full","scale-zero","scale-repeat"):
        path=ROOT/"runs"/name/"events.jsonl"
        raw[path.relative_to(ROOT).as_posix()]=sha256(path)
        spans=[]
        start=None
        for line in path.read_text().splitlines():
            row=json.loads(line)
            if "event" not in row:continue
            if row["event"]=="start":
                assert start is None
                start=row
            elif row["event"]=="completed":
                assert row["mode"]==start["mode"]
                sec=(datetime.fromisoformat(row["time"])-datetime.fromisoformat(start["time"])).total_seconds()
                assert sec>0
                spans.append(dict(mode=row["mode"],label=row.get("label"),seconds=sec,start=start["time"],end=row["time"]))
                start=None
        assert start is None
        events[name]=spans
    estimates={}
    for name in ("scale-full","scale-zero"):
        path=ROOT/"runs"/name/"train.json"
        raw[path.relative_to(ROOT).as_posix()]=sha256(path)
        groups=read(path)
        seconds=[e["seconds"] for e in events[name] if e["mode"]=="train"]
        first=[g for g in groups if g["epoch"]==0]
        assert len(first)==60 and len(groups)==84 and len(seconds)==2
        measured=[g["seconds"] for g in first]
        estimates[name]=dict(first_groups=60,all_groups=84,first_wall_seconds=seconds[0],all_wall_seconds=sum(seconds),
            first_seconds_per_group=round(seconds[0]/60,3),all_seconds_per_group=round(sum(seconds)/84,3),
            rollout_group_median_seconds=round(statistics.median(measured),3),
            rollout_group_p90_seconds=round(statistics.quantiles(measured,n=10,method="inclusive")[8],3),
            count_updated_first=sum("audit" in g for g in first),distinct_updated_first=len({g["task"] for g in first if "audit" in g}),
            time_estimate_basis="first-pass wall time including controller, tests and optimizer")
    main=sum(e["seconds"] for key in ("scale-full","scale-zero") for e in events[key] if e["mode"] in ("base","post"))
    repeat=sum(e["seconds"] for e in events["scale-repeat"])
    for conf,n in (("split-scale",32),("split-scale-repeat",10)):
        assert len(read(ROOT/"configs"/(conf+".json"))["eval"])==n
    return raw,events,estimates,main,repeat

def budget(pool):
    raw,events,est,main,repeat=observed()
    scenarios={}
    for count in dict.fromkeys((180,200,pool)):
        full,zero=[v["first_wall_seconds"]*count/60 for v in est.values()]
        wall=full+zero+main+repeat
        scenarios[str(count)]=dict(groups_per_arm=count,rollouts_per_arm=count*6,
                full_h=round(full/3600,3),zero_h=round(zero/3600,3),
                main_base_full_zero_h=round(main/3600,3),second_seed_10_base_full_zero_h=round(repeat/3600,3),
                total_with_repeat_h=round(wall/3600,3),planning_plus_25pct_h=round(1.25*wall/3600,3))
    return dict(hardware="one RTX 6000D",source_sha256=raw,events=events,training=est,
                eval_scope="32 main tasks and a separate second-seed pass over 10 tasks, k=4, base + both arms, serial",
                limitations="No provisioning, transfer, retries, extra dev/ablation runs or new rollouts measured. 25% is a planning allowance, not a confidence interval.",
                scenarios=scenarios)

if __name__=="__main__":
    print(json.dumps(budget(200)["scenarios"],indent=2))
