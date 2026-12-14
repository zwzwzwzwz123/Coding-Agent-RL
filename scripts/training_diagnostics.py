"""Explain tool failures using training data alone, without opening evaluation rollouts."""
import argparse
from collections import Counter
import json

from audit import ROOT, dump, read, trace
from compare import write_csv


def extra_brace(text):
    value = text.strip()
    if not value.endswith("}"):
        return ""
    try:
        obj = json.loads(value[:-1])
    except ValueError:
        return ""
    return obj.get("tool", "") if isinstance(obj, dict) else ""


def measure(group):
    stats = Counter()
    for t in group["trajectories"]:
        steps = t["steps"]
        stats["attempts"] += 1
        stats["turns"] += len(steps)
        stats["solved"] += int(t["solved"])
        stats["unedited"] += int(not t["patch"])
        stats["repeated_exact_actions"] += len(steps) - len({s["text"] for s in steps})
        tried = any("edit_file" in s["text"] for s in steps)
        stats["no_edit_request_at_limit"] += int(not tried and t["stop"] == "turns")
        green = any(s["observation"].startswith("pytest exit 0\n") for s in steps)
        stats["public_green_and_edited_unsolved"] += int(green and bool(t["patch"]) and not t["solved"])
        for s in steps:
            stats["invalid"] += int(not s["valid"])
            stats["search_brace"] += int(not s["valid"] and extra_brace(s["text"]) == "search")
            stats["truncated"] += int(s["truncated"])
            stats["edit_truncated"] += int(s["truncated"] and "edit_file" in s["text"][:120])
            stats["zero_match"] += int(s["tool"] == "edit_file" and "Found 0 matches." in s["observation"])
            stats["probes"] += int("probe" in s)
            stats["missing_probes"] += int(bool(s.get("probe", {}).get("missing")))
        for s, nxt in zip(steps, steps[1:]):
            prefix = s["prompt_ids"] + s["output_ids"]
            current = nxt["prompt_ids"]
            common = next((i for i, (x, y) in enumerate(zip(prefix, current)) if x != y),
                          min(len(prefix), len(current)))
            stats["adjacent_turns"] += 1
            stats["prefix_exact"] += int(common == len(prefix))
            stats["diverged_four_earlier"] += int(common == len(s["prompt_ids"]) - 4)
    return stats


def inspect(run):
    root = ROOT / "runs" / run
    history = read(root / "train.json")
    counts, rows = Counter(), []
    for r in history:
        group = trace(root / (r["name"] + ".json.gz"))
        assert group["mode"] == "train"
        stats = measure(group)
        counts.update(stats)
        rows.append(dict(group=r["name"], task=r["task"], updated=int("audit" in r), **stats))
    counts["unique_updated_tasks"] = len({r["task"] for r in history if "audit" in r})
    dest = ROOT / "results" / run
    dest.mkdir(exist_ok=True, parents=True)
    dump(dest / "training-behavior.json", dict(counts))
    write_csv(dest / "training-behavior.csv", rows)
    print(run, counts["attempts"], "attempts,", counts["unique_updated_tasks"], "unique updated tasks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+")
    for name in parser.parse_args().runs:
        inspect(name)
