"""Offline independent audit of actual rollouts, token masking and adapter state transitions."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]


def read(file):
    return json.loads(file.read_text(encoding="utf8"))


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf8")


def digest_adapter(path):
    """Match the worker hash without loading any executable checkpoint objects."""
    with path.open("rb") as f:
        n, = struct.unpack("<Q", f.read(8))
        assert 0 < n < 10**7
        tensors = json.loads(f.read(n))
        tensors.pop("__metadata__", None)
        h = hashlib.sha256()
        size = 0
        for name, spec in sorted(tensors.items()):
            a, b = spec["data_offsets"]
            assert spec["dtype"] == "F32" and (b - a) == math.prod(spec["shape"]) * 4
            size += math.prod(spec["shape"])
            f.seek(8 + n + a)
            h.update(name.encode() + f.read(b - a))
        return h.hexdigest(), size


def trace(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        return json.load(f)


def close(a, b):
    assert math.isclose(a, b, abs_tol=1e-9, rel_tol=1e-9), (a, b)


def verify_trajectory(t, group, lam, relevant, contract):
    """Evaluate paper equations from raw primary evidence and per-test outcomes."""
    p, v = 0., 0.
    progress = dict.fromkeys(relevant, 0.)
    assert progress
    delta, rows = [], []
    f, stable = 0, t["final"]["p2p"]
    confirmed = {k: True for k in contract["PASS_TO_PASS"]}
    target = set(confirmed) | set(contract["FAIL_TO_PASS"])
    first = None
    last = None
    for i, step in enumerate(t["steps"], 1):
        assert step["policy"] == group["policy"]
        if i > 1:
            assert step["before"] == t["steps"][i - 2]["after"]
        assert bool(step.get("probe")) == bool(step["changed"]) == (step["before"] != step["after"])
        if step["ok"]:
            for path, kind in step["exposures"]:
                assert path in step["observation"]
                if path in progress:
                    progress[path] = max(progress[path], 1. if kind == "read" else 0.2)
        nav = sum(progress.values()) / len(progress)
        if step.get("probe"):
            last = step["probe"]
            assert set(last["results"]) == target
            f = sum(last["results"][k] == "PASSED" for k in contract["FAIL_TO_PASS"])
            assert f == last["fixed"]
            for k in confirmed:
                status = last["results"][k]
                if status in {"PASSED","FAILED","ERROR","ERRORED"}:
                    confirmed[k] = status == "PASSED"
            stable = sum(confirmed.values())
            b = (len(confirmed) - stable) / len(confirmed)
            v = f / last["f2p"] - 0.1 * (b > 0) - 0.5 * b
            if last["solved"] and first is None:
                first = i
        pot = .05 * nav + .2 * v
        delta.append(pot - p)
        p = pot
        c = step["credit"]
        close(c["nav"], nav)
        close(c["veri"], v)
        close(c["delta"], delta[-1])
        close(c["fmt"], 0 if step["valid"] else -1)
        rows.append({"turn":i, "tool":step["tool"], "fixed":f, "stable":stable, "nav":nav, "veri":v,
                     "delta":delta[-1], "format_term":0.25*c["fmt"]})
    if last:
        assert t["final"]["results"] == last["results"]
    assert set(t["final"]["results"]) == target
    assert t["solved"] == all(v == "PASSED" for v in t["final"]["results"].values())
    assert t["solved"] == (t["final"]["fixed"] == t["final"]["f2p"] and
                            t["final"]["stable"] == t["final"]["p2p"])
    reward = 0 if not t["solved"] else 1 if t["stop"] == "submit" else (first/len(rows) if first else 0.6)
    close(reward, t["reward"])
    k = len(group["trajectories"])
    expected = reward - (sum(g["reward"] for g in group["trajectories"]) - reward)/(k-1)
    close(expected, t["rloo"])
    for i, (step, row) in enumerate(zip(t["steps"], rows)):
        backward = lam*sum(.9**(j-i) * delta[j] for j in range(i+1, len(delta)))
        close(backward, step["credit"]["backward"])
        immediate = delta[i] + row["format_term"]
        close(immediate + backward, step["credit"]["process"])
        close(expected + immediate + backward, step["advantage"])
        row.update(rloo=expected, backward=backward, advantage_without_backward=expected+immediate,
                   advantage=step["advantage"])
    return rows


def audit(name):
    src, dst = ROOT / "runs" / name, ROOT / "results" / name
    dst.mkdir(parents=True, exist_ok=True)
    cfg, split = read(src/"config.json"), read(src/"split.json")
    assert not set(split["train"]) & set(split["eval"])
    history = read(src/"train.json")
    if not history:
        return
    policy = history[0]["policy"]
    summary = Counter()
    visits = []
    for entry in history:
        group = trace(src / (entry["name"] + ".json.gz"))
        assert group["policy"] == entry["policy"] == policy
        assert group["task"] in split["train"] and group["mode"] == "train"
        assert len(group["trajectories"]) == cfg["k"]
        relevant = read(ROOT / "data/qualification" / (group["task"] + ".json"))["relevant_files"]
        steps = [s for t in group["trajectories"] for s in t["steps"]]
        responses = sum(len(s["output_ids"]) for s in steps)
        prompts = sum(len(s["prompt_ids"]) for s in steps)
        rewards = [t["reward"] for t in group["trajectories"]]
        assert (len(set(rewards)) > 1) == (group["resolution"] == "mixed")
        assert ("checkpoint" in entry) == (not cfg["dynamic"] or group["resolution"] == "mixed")
        r = group["summary"]
        for key in ("turns", "edits", "generated", "solved", "n", "invalid", "tool_errors", "action_truncations"):
            summary[key] += r[key]
        summary["groups"] += 1
        summary["sample_and_env_s"] += group["seconds"]
        summary["context_stops"] += r["stops"].get("context", 0)
        summary["turn_stops"] += r["stops"].get("turns", 0)
        summary["submits"] += r["stops"].get("submit", 0)
        summary["filter_" + group["resolution"]] += 1
        summary["partial_or_missing"] += sum(bool(s.get("probe",{}).get("missing")) for s in steps)
        summary["policy_changes"] += int("checkpoint" in entry)
        summary["edited_trajectories"] += sum(bool(t["patch"]) for t in group["trajectories"])
        summary["binary_mixed"] += int(0 < r["solved"] < r["n"])
        contract = read(ROOT / "data/raw" / (group["task"] + ".json"))
        for j, t in enumerate(group["trajectories"]):
            evidence = verify_trajectory(t, group, cfg["lam"], relevant, contract)
            if name == "pilot01" and len(evidence) >= 10 and evidence[-2]["veri"] == 1 and evidence[-1]["veri"] < 1:
                dump(dst/"regression.json", dict(task=group["task"], sample_index=j,
                    patch=t["patch"], rows=evidence, actions=[s["text"] for s in t["steps"]]))
        if "checkpoint" in entry:
            a = entry["audit"]
            assert a["policy_before"] == policy and policy != a["policy"]
            policy = a["policy"]
            assert a["weight_delta_l2"] > 0 and a["max_reload_logp_error"] <= 0.002
            assert a["masked_prompt_tokens"] == prompts and a["trained_tokens"] == responses
            assert all(e["grad_norm"] > 0 for e in a["epochs"])
            assert a["step"] == summary["policy_changes"]
            summary["train_tokens"] += responses
            summary["masked_prompt_tokens"] += prompts
            summary["optimizer_steps"] += len(a["epochs"])
            summary["peak_gib"] = max(summary["peak_gib"], a["peak_gib"])
            summary["update_s"] += a["seconds"]
            ckpt = ROOT / "artifacts" / name / Path(entry["checkpoint"]).name / "adapter_model.safetensors"
            if ckpt.is_file():
                adapter, count = digest_adapter(ckpt)
                assert adapter == policy and count == a["trainable"]
                summary["adapters_checked"] += 1
        visits.append({"task":group["task"], "round":entry["epoch"]+1, "resolution":group["resolution"],
            "solved":r["solved"], "attempts":r["n"], "edits":r["edits"], "turns":r["turns"], "invalid":r["invalid"],
            "generated":responses, "seconds":group["seconds"], "step":entry.get("audit",{}).get("step"),
            "policy_before":group["policy"], "policy_after":policy})
    summary["filtered"] = summary["groups"] - summary["policy_changes"]
    summary["unique_tasks"] = len({r["task"] for r in history})
    dump(dst/"train-audit.json", {"initial":history[0]["policy"],"last":policy,"verified":dict(summary)})
    with (dst/"training.csv").open("w", newline="", encoding="utf8") as f:
        w = csv.DictWriter(f, list(visits[0]))
        w.writeheader()
        w.writerows(visits)
    print(name, "verified", dict(summary))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("runs", nargs="+")
    for n in args.parse_args().runs:
        audit(n)
