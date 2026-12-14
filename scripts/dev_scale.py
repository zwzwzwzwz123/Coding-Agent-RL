"""Choose the public interface from the nine development issues only."""
from __future__ import annotations
import argparse

from audit import ROOT, dump, read, trace
from compare import check_group, score, write_csv
from aggregate import compare_rows

INTERFACES = ["original", "focused", "guided"]


def ranking(stats):
    return (stats["solved_attempts"], stats["solved_any"],
            stats["edited_complete_verdict"], -stats["generated"])


def select(arms):
    dev = read(ROOT/"configs/split-scale-dev.json")
    target = read(ROOT/"configs/split-scale.json")
    assert dev["train"] == target["train"]
    assert not set(dev["eval"]) & set(target["eval"] + dev["train"])
    assert len(dev["eval"]) == 9
    for history in (ROOT/"runs").glob("*/train.json"):
        assert not set(dev["eval"]) & {r["task"] for r in read(history)}
    detail, metrics, panels = [], {}, {}
    policy, identity = None, None
    for name in arms:
        run = "dev-" + name
        root = ROOT/"runs"/run
        cfg = read(root/"config.json")
        assert cfg == read(ROOT/"configs"/(run+".json"))
        assert read(root/"split.json") == dev
        assert cfg["scaffold"] == name
        shared = {k:v for k,v in cfg.items() if k!="scaffold"}
        identity = identity or shared
        assert shared == identity
        entries = read(root/"base.json")
        assert [r["task"] for r in entries] == dev["eval"]
        assert all("passed" in r for r in entries), "Resolve infrastructure errors before selecting"
        panels[name] = entries
        stats = score(entries)
        clean, issued = 0, 0
        for i,r in enumerate(entries):
            policy = policy or r["policy"]
            assert r["seed"] == cfg["eval_seed"] + 100*i and r["policy"] == policy
            group = trace(root/(r["name"]+".json.gz"))
            attempts, _ = check_group(group, r, cfg, policy)
            clean += sum(a["edited"] and not a["missing"] for a in attempts)
            issued += sum(s["tool"] == "execute_bash" and s["ok"] for t in group["trajectories"] for s in t["steps"])
            detail.extend(dict(scaffold=name,**attempt) for attempt in attempts)
        stats.update(edited_complete_verdict=clean,public_test_executions=issued)
        metrics[name] = stats
    winner = max(arms, key=lambda key: ranking(metrics[key]))
    paired = {k+"_minus_original":compare_rows(panels["original"],v)
              for k,v in panels.items() if k!="original"}
    dest = ROOT/"results/scale-dev"
    dest.mkdir(exist_ok=True,parents=True)
    dump(dest/"selection.json",dict(chosen=winner, arms=arms,policy=policy,common=identity,
                                     metrics=metrics,paired=paired))
    write_csv(dest/"attempts.csv",detail)
    for name,stats in metrics.items():
        print(name,ranking(stats),stats["attempts"],"attempts",round(stats["seconds"],1),"seconds")
    print("Selected development interface",winner)
    return winner


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--arms",nargs="+",choices=INTERFACES,default=INTERFACES)
    args = parser.parse_args()
    assert "original" in args.arms and len(set(args.arms)) == len(args.arms) >= 2
    select(args.arms)
