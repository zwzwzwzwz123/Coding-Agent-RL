"""Create the self-contained, offline project report from audited experiment tables."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from audit import ROOT, read


def csv_rows(path):
    with path.open(newline="", encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def build_report(draft=False):
    dest = ROOT/"results"
    datasets = {}
    sections = [("paired","原始接口 · 主实验"), ("guided","公开测试接口复测"), ("replicated","原始接口 · 第二个种子")]
    if draft:
        sections = [("before-after","原始接口 · 首批两模型")]
    for folder,title in sections:
        panels = {}
        for suffix,subtitle in ([("","主集")] if draft else [("-all","合并"),("","主集"),("-extra","扩展")]):
            p = dest/(folder+suffix)
            summary = read(p/"summary.json")
            tasks = csv_rows(p/"tasks.csv")
            assert len(tasks) == summary["common"]
            details = csv_rows(p/"attempts.csv")
            for t in tasks:
                t["issue"] = read(ROOT/"data/raw"/(t["task"]+".json"))["problem_statement"].strip().splitlines()[0][:150]
                t["attempts"] = {}
                for key in summary["metrics"]:
                    subset = [r for r in details if r["task"] == t["task"] and r["model"] == key]
                    assert len(subset) == summary["config"]["eval_k"]
                    t["attempts"][key] = [[int(x[k]) for k in ("solved","fixed","f2p","stable","p2p","turns","edited","missing")]
                                              for x in subset]
            panels[subtitle] = {"summary":summary,"tasks":tasks}
        datasets[title] = panels
    regression = read(dest/"pilot01/regression.json")
    train = {name:read(dest/name/"train-audit.json")["verified"]
             for name in (["full01"] if draft else ["full01","noback01","guided01","full02","noback02"])}
    data = dict(studies=datasets, training=train, credit=regression["rows"],
                actions=regression["actions"], variant="draft" if draft else "final")
    payload = json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    html = (ROOT/"scripts/report_template.html").read_text(encoding="utf8")
    assert html.count("__MILE_RESULTS__")==1
    out = (ROOT/"tmp/report-preview.html") if draft else dest/"report.html"
    out.parent.mkdir(exist_ok=True,parents=True)
    out.write_text(html.replace("__MILE_RESULTS__",payload),encoding="utf8",newline="\n")
    print(out, out.stat().st_size)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--draft",action="store_true")
    build_report(p.parse_args().draft)
