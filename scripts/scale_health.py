"""Training-only live telemetry and cost. Never open a formal evaluation result."""
from __future__ import annotations
import argparse
from collections import Counter
import statistics as stats
from audit import ROOT, read, dump
from scale_plan import BRANCHES, fingerprint


def summarize(rows):
    if not rows:
        return {"groups": 0}
    updates = [r for r in rows if "audit" in r]
    costs = [r["seconds"] + r.get("audit", {}).get("seconds", 0) for r in rows]
    samples = [r["summary"] for r in rows]
    def total(key):
        return sum(s[key] for s in samples)
    epochs = [e for u in updates for e in u["audit"]["epochs"]]
    return dict(groups=len(rows), attempts=total("n"), solved=total("solved"),
                edited_groups=sum(s["edits"]>0 for s in samples),
                updated_groups=len(updates), unique_tasks=len({u["task"] for u in updates}),
                unique_repos=len({u["task"].rsplit("-",1)[0] for u in updates}),
                optimizer_steps=len(epochs), trained_tokens=sum(u["audit"]["trained_tokens"] for u in updates),
                generated_tokens=total("generated"), invalid=total("invalid"), turns=total("turns"),
                invalid_rate=total("invalid")/total("turns"), truncations=total("action_truncations"),
                stops=dict(sum((Counter(s["stops"]) for s in samples), Counter())),
                resolution=dict(Counter(r["resolution"] for r in rows)),
                mean_s=stats.fmean(costs), median_s=stats.median(costs), max_s=max(costs),
                max_peak_gib=max((u["audit"]["peak_gib"] for u in updates), default=None),
                last_kl=updates[-1]["audit"]["epochs"][0]["kl"] if updates else None,
                max_kl=max((e["kl"] for e in epochs),default=None),
                max_clipped_fraction=max((e["clipped_fraction"] for e in epochs),default=None))


def inspect(run):
    path = ROOT/"runs"/run/"train.json"
    if not path.exists():
        return None
    rows = read(path)
    cfg = read(path.parent/"config.json")
    tasks = read(path.parent/"split.json")["train"]
    first = [r for r in rows if not r["epoch"]]
    retry = [r for r in rows if r["epoch"]]
    assert all(r["task"] in tasks for r in rows)
    assert len({(r["task"], r["epoch"]) for r in rows}) == len(rows)
    for i, r in enumerate(rows):
        assert r["seed"] == cfg["seed"] + tasks.index(r["task"])*100 + r["epoch"]*10000
        assert r["summary"]["n"] == cfg["k"]
        if i:
            prev = rows[i-1]
            assert r["policy"] == prev.get("audit",prev)["policy"]
    return dict(fingerprint=fingerprint(rows), first=summarize(first), retry=summarize(retry),
                all=summarize(rows), last_ten=summarize(rows[-10:]),
                missing_first=sorted(set(tasks)-{r["task"] for r in first}))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--save", choices=("first", "final"))
    args = p.parse_args()
    results = {}
    for run in BRANCHES:
        info = inspect(run)
        if not info:
            continue
        results[run] = info
        for part in ("all", "last_ten"):
            s = info[part]
            print(run, part, f'{s["groups"]} groups {s["solved"]}/{s["attempts"]} solved '
                  f'{s["unique_tasks"]} contributing tasks {s["updated_groups"]} updates '
                  f'{s["trained_tokens"]} tokens {s["mean_s"]:.1f}s/group '
                  f'{s["invalid_rate"]:.1%} invalid {s["truncations"]} truncated KL {s["last_kl"]}')
    if args.save:
        assert len(results)==2 and not any(i["missing_first"] for i in results.values())
        dest = ROOT/"results/scale-dev"/(args.save+"-health.json")
        if args.save == "first":
            assert all(not i["retry"]["groups"] for i in results.values())
        if dest.exists():
            assert read(dest)==results, "Saved health snapshot changed"
        else:
            dump(dest,results)


if __name__ == "__main__":
    main()
