"""Pair the before/after development checks without reading any held-out policy score."""
from __future__ import annotations

import argparse
from audit import ROOT, read, dump
from compare import compare
from aggregate import compare_rows
from scale_plan import BRANCHES


def analyze(stage):
    selected = read(ROOT/"results/scale-dev/selection.json")
    baseline = "dev-" + selected["chosen"]
    cfg = read(ROOT/"configs"/(baseline+".json"))
    split = read(ROOT/"configs/split-scale-dev.json")
    assert len(split["eval"]) == 9
    assert not set(split["eval"]) & set(split["train"])
    studies = [("base",baseline,"base")]
    ids = {"base":selected["policy"]}
    selected_steps = {}
    for run in BRANCHES:
        name = run+"-"+stage
        root = ROOT/"runs"/name
        history = read(ROOT/"runs"/run/"train.json")
        steps = [r for r in history if "audit" in r and (stage=="dev2" or r["epoch"]==0)]
        label = run.removeprefix("scale-")
        ids[label] = steps[-1]["audit"]["policy"]
        selected_steps[label] = dict(checkpoint=steps[-1]["checkpoint"], updates=len(steps),
                                    unique=len({r["task"] for r in steps}),
                                    tokens=sum(r["audit"]["trained_tokens"] for r in steps))
        studies.append((label,name,"post"))
    panels = {}
    for label,name,phase in studies:
        root = ROOT/"runs"/name
        assert read(root/"config.json")==cfg and read(root/"split.json")==split
        entries = read(root/(phase+".json"))
        assert [e["task"] for e in entries]==split["eval"]
        assert all(e.get("policy")==ids[label] for e in entries), "Resolve dev infrastructure first"
        panels[label] = entries
    dest = "scale-" + stage
    compare(studies,dest)
    report = dict(checkpoints=selected_steps, stage=stage, policies=ids,
                  paired={"full_minus_zero":compare_rows(panels["zero"],panels["full"])})
    for branch in ("full","zero"):
        report["paired"][branch+"_minus_base"] = compare_rows(panels["base"],panels[branch])
    dump(ROOT/"results"/dest/"decision-input.json",report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage",choices=("dev1","dev2"))
    analyze(p.parse_args().stage)
