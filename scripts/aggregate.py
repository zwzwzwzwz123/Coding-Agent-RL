"""Combine two frozen panels with equal task weights, retaining the two strata."""
from __future__ import annotations

import argparse
import collections
import csv
import itertools
import math
import statistics
from audit import ROOT, read, dump
from compare import paired, write_csv


def sign_test(more, less):
    """Descriptive two-sided exact sign test on discordant task means."""
    n = more + less
    return min(1., 2 * sum(math.comb(n, k) for k in range(min(more,less)+1)) / (2 ** n))


def read_csv(path):
    with path.open(newline="", encoding="utf8") as f:
        return list(csv.DictReader(f))


def reduce_panel(rows):
    k = len(rows[0]["passed"])
    n = len(rows)
    assert k and all(len(r["passed"]) == k for r in rows)
    first = sum(r["passed"][0] for r in rows)
    total = sum(sum(r["passed"]) for r in rows)
    any_pass = sum(any(r["passed"]) for r in rows)
    return dict(tasks=n, attempts=n*k, k=k, solved_first=first, first_rate=first/n,
                solved_attempts=total, avg_rate=total/(n*k), solved_any=any_pass, any_rate=any_pass/n)


def compare_rows(before, after):
    p = paired(before, after)
    p["sign_test_two_sided"] = sign_test(p["more"],p["less"])
    # Sensitivity to the largest repository, leaving all tasks of a repo out together.
    deltas = collections.defaultdict(list)
    for a,b in zip(before,after):
        repo = a["task"].rsplit("-",1)[0]
        deltas[repo].append(statistics.fmean(b["passed"]) - statistics.fmean(a["passed"]))
    p["num_repos"] = len(deltas)
    p["repo_macro_delta"] = statistics.fmean(statistics.fmean(v) for v in deltas.values())
    if len(deltas)>1:
        p["leave_one_repo_out"] = {r:statistics.fmean(x for k,v in deltas.items() if k != r for x in v)
                                    for r in deltas}
    return p


def aggregate(study):
    dest = ROOT / "results" / (study+"-all")
    dest.mkdir(exist_ok=True, parents=True)
    rows, attempts, errors, policies, settings = [], [], [], None, None
    intended = 0
    for suffix, part in [("", "main"), ("-extra", "extra")]:
        src = ROOT / "results" / (study+suffix)
        summary = read(src / "summary.json")
        policies = policies or summary["policies"]
        settings = settings or summary["config"]
        assert policies == summary["policies"] and settings == summary["config"]
        intended += summary["intended"]
        errors.extend(dict(partition=part, **e) for e in summary["environment_errors"])
        block = read_csv(src / "tasks.csv")
        assert len(block) == summary["common"]
        for row in block:
            row["partition"] = part
            rows.append(row)
        for row in read_csv(src / "attempts.csv"):
            row["partition"] = part
            assert row["policy"] == policies[row["model"]]
            attempts.append(row)
    assert len(set(r["task"] for r in rows)) == len(rows)
    panels = {}
    for model in policies:
        panel = [dict(task=r["task"], passed=list(map(int, r[model+"_attempts"].split()))) for r in rows]
        for record in panel:
            observed = [int(x["solved"]) for x in attempts if x["task"] == record["task"] and x["model"] == model]
            assert observed == record["passed"] and len(observed) == settings["eval_k"]
        panels[model] = panel
    metrics = {k:reduce_panel(p) for k,p in panels.items()}
    for name, info in metrics.items():
        for key in ("seconds","generated","turns","edits","invalid","tool_errors","context_stops","submits"):
            info[key] = sum(read(ROOT / "results" / (study+s) / "summary.json")["metrics"][name][key]
                            for s in ("","-extra"))
    pairs = {f"{b}_minus_{a}":compare_rows(panels[a],panels[b]) for a,b in itertools.combinations(panels,2)}
    if "noback" in panels:
        pairs["full_minus_noback"] = compare_rows(panels["noback"],panels["full"])
    dump(dest/"summary.json",dict(config=settings, policies=policies,intended=intended,
        common=len(rows),environment_errors=errors,metrics=metrics,paired=pairs))
    write_csv(dest/"tasks.csv",rows)
    write_csv(dest/"attempts.csv",attempts)
    repo_rows = []
    for repo, items in itertools.groupby(sorted(rows, key=lambda x:x["task"].rsplit("-",1)[0]),
                                          key=lambda x:x["task"].rsplit("-",1)[0]):
        tasks = {r["task"] for r in items}
        for name, panel in panels.items():
            repo_rows.append(dict(repo=repo,model=name,**reduce_panel([r for r in panel if r["task"] in tasks])))
    write_csv(dest/"repositories.csv",repo_rows)
    for name, info in metrics.items():
        print(study, name, info["solved_attempts"], "/", info["attempts"], "any",info["solved_any"],"/",info["tasks"])
    return panels, policies, settings


def cross_scaffold():
    a, pa, ca = aggregate("paired")
    b, pb, cb = aggregate("guided")
    assert ca.pop("scaffold") == "original" and cb.pop("scaffold") == "guided" and ca == cb
    results = {}
    for k in ("base", "full"):
        assert pa[k] == pb[k]
        tasks = {r["task"] for r in a[k]} & {r["task"] for r in b[k]}
        x = [r for r in a[k] if r["task"] in tasks]
        y = [r for r in b[k] if r["task"] in tasks]
        results[k] = dict(checkpoint=pa[k],original=reduce_panel(x),guided=reduce_panel(y),
                          guided_minus_original=compare_rows(x,y))
    dump(ROOT/"results"/"scaffolds.json",results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study",choices=["paired","guided","replicated","both"])
    study = parser.parse_args().study
    if study=="both":
        cross_scaffold()
    else:
        aggregate(study)
