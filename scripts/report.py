"""Generate a standalone report from real, audited local results. No network requests."""
from __future__ import annotations

import argparse
import csv
import json
from audit import ROOT, read

DEST = ROOT / "results"


def csv_rows(path):
    with path.open(newline="", encoding="utf8") as stream:
        return list(csv.DictReader(stream))


def panel(summary, rows, details):
    valid = []
    for raw in rows:
        task = raw["task"]
        if any(raw[k]=="" for k in summary["metrics"]):
            continue
        t = {"task":task,"issue":read(ROOT/"data/raw"/(task+".json"))["problem_statement"].strip().splitlines()[0][:150],
             "attempts":{}}
        for key, metrics in summary["metrics"].items():
            subset = sorted([r for r in details if r["task"] == task and r["model"] == key],
                            key=lambda r:int(r["attempt"]))
            assert len(subset)==metrics["k"]==4
            assert int(raw[key])==sum(int(r["solved"]) for r in subset)
            t["attempts"][key] = [[int(x[k]) for k in ("solved","fixed","f2p","stable","p2p","turns","edited","missing")]
                                    for x in subset]
        valid.append(t)
    assert len(valid)==summary["common"]
    for key,metrics in summary["metrics"].items():
        assert sum(a[0] for t in valid for a in t["attempts"][key])==metrics["solved_attempts"]
    return {"summary":summary,"tasks":valid}


def standard(folder, suffix=""):
    root = DEST/(folder+suffix)
    s = read(root/"summary.json")
    return panel(s,csv_rows(root/"tasks.csv"),csv_rows(root/"attempts.csv"))


def scale(folder):
    source = DEST/folder
    stats = read(source/"summary.json")
    tasks = csv_rows(source/"tasks.csv")
    details = csv_rows(source/"attempts.csv")
    cfg = read(DEST/"scale-study-long"/"summary.json")["config"]
    result = {}
    for label, part in (("全部 32 题","all"),("新增 10 题","new"),("原有 22 题","original")):
        selected = [r for r in tasks if part=="all" or r["partition"]==part]
        problem = [x for x in stats["environment_errors"] if x["task"] in {r["task"] for r in selected}]
        summary = dict(stats[part],config=cfg,environment_errors=problem)
        result[label]=panel(summary,selected,details)
    return result


def build_report(draft=False):
    datasets = {}
    has_scale = (DEST/"scale-study/summary.json").exists()
    if has_scale:
        datasets["扩展实验 · 长短预算与回传"] = scale("scale-study")
        if (DEST/"scale-matched/summary.json").exists():
            datasets["扩展实验 · 对齐更新次数"] = scale("scale-matched")
        if (DEST/"scale-reserve/summary.json").exists():
            datasets["扩展实验 · 额外仓库"] = {"补充 9 题":standard("scale-reserve")}
    sections = [("paired","首轮 · 原始接口"), ("guided","首轮 · 公开测试接口"),
                ("replicated","首轮 · 第二个种子"), ("matched01","首轮 · 对齐更新次数"),
                ("matched02","第二个种子 · 对齐更新次数")]
    for folder,title in sections:
        if draft and not (DEST/(folder+"-all")/"summary.json").exists():
            continue
        datasets[title] = {text:standard(folder,part) for part,text in [
            ("-all","合并 22 题"),("","主集 12 题"),("-extra","扩展 10 题")]}
    assert datasets
    regression = read(DEST/"pilot01/regression.json")
    train = {}
    names = (["scale-full","scale-zero"] if has_scale else []) + ["full01","noback01","guided01","full02","noback02"]
    for name in names:
        src = DEST/name
        if draft and not (src/"credit-horizon.json").exists():
            continue
        record = read(src/"train-audit.json")["verified"]
        optimizer = read(src/"optimization.json")
        horizon = read(src/"credit-horizon.json")
        assert record["train_tokens"]==optimizer["tokens"]==horizon["tokens"]
        record.update(contributors=optimizer["contributing_tasks"],horizon=horizon,
                      lags=csv_rows(src/"credit-lags.csv"))
        train[name]=record
    data = dict(studies=datasets,training=train,credit=regression["rows"],actions=regression["actions"],
                scale=has_scale,variant="draft" if draft else "final")
    payload = json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    html = (ROOT/"scripts/report_template.html").read_text(encoding="utf8")
    assert html.count("__MILE_RESULTS__")==1
    out = (ROOT/"tmp/report-preview.html") if draft else DEST/"report.html"
    out.parent.mkdir(exist_ok=True,parents=True)
    out.write_text(html.replace("__MILE_RESULTS__",payload),encoding="utf8",newline="\n")
    print(out,out.stat().st_size)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--draft",action="store_true")
    build_report(p.parse_args().draft)
