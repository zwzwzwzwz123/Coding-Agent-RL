"""Offline audit of the frozen matched training trajectories. No worker or unpickling."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path

from optimization import inspect_update
from verified_training_report import ROOT, VERSION, read, write_csv, atomic_text

OUT = ROOT / "results" / VERSION
RELEASE = ROOT / "results/pool-v2/v2.1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def episode(arm, i, item, entry, tr):
    gate, steps = tr["validity"], tr["steps"]
    valid = gate["eligible"]
    if not valid:
        assert "reward" not in tr and "rloo" not in tr
        assert all("advantage" not in s and "credit" not in s for s in steps)
    final = tr.get("final") or {}
    n = sum(len(s["output_ids"]) for s in steps)
    obs = [s.get("probe") or {} for s in steps] + [final]
    # Even a target improvement with broken P2P is not a complete solution.
    partial = any(0 < x.get("fixed", 0) < item["f2p"] and x.get("stable") == item["p2p"]
                  and x.get("missing") == [] for x in obs)
    return dict(arm=arm, index=i, task=item["task"], repo=item["repo"], seed=entry["seed"],
                base_commit=item["base_commit"], environment=item["environment"],
                environment_fingerprint_sha256=item["fingerprint"]["sha256"],
                slot=tr["slot"], eligible=int(valid), category=gate["category"],
                reasons="|".join(gate["reasons"]), final_kind=gate["final_kind"],
                events=json.dumps(gate["events"], separators=(",", ":")),
                updated=int(valid and "checkpoint" in entry), tokens=n,
                update_step=entry["audit"]["step"] if valid and "checkpoint" in entry else None,
                reward=tr.get("reward"), solved=tr.get("solved"), rloo=tr.get("rloo"),
                turns=len(steps), invalid=sum(not s["valid"] for s in steps),
                truncated=sum(s["truncated"] for s in steps), stop=tr.get("stop"),
                edits=sum(bool(s["changed"]) for s in steps), f2p=item["f2p"], p2p=item["p2p"],
                final_fixed=final.get("fixed"), final_stable=final.get("stable"),
                partial_observed=int(partial) if valid else None,
                initial_prompt_sha256=hashlib.sha256(json.dumps(tr.get("messages", [])[:2],
                    sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                trace=f"runs/{VERSION}-{arm}/{entry['name']}.json.gz")


def audit(arm, dest, partial=False):
    plan = read(OUT / "evaluation-plan.json")
    lock = read(RELEASE / "lock.json")
    assert sha(RELEASE / "lock.json") == plan["data_release_lock"]
    assert sha(OUT / "evaluation-plan.json") == read(OUT / "evaluation-plan.addendum.json")["frozen_plan_sha256"]
    for name in ("manifest.json", "candidates.json"):
        p = RELEASE / name
        assert sha(p) == lock["files"][p.relative_to(ROOT).as_posix()]
    rows = [r for r in read(RELEASE / "manifest.json") if r["role"] == "common-train"]
    root = ROOT / "runs" / f"{VERSION}-{arm}"
    cfg, split = read(root/"config.json"), read(root/"split.json")
    ref = ROOT / f"configs/pool-v2-1-{arm}.json"
    assert sha(ref) == plan["training"][arm+"_config_sha256"] and cfg == read(ref)
    assert cfg["lam"] == {"full": .2, "zero": 0}[arm]
    assert sha(ROOT/cfg["split"]) == plan["training"]["split_sha256"] and split == read(ROOT/cfg["split"])
    assert [r["task"] for r in rows] == split["train"]
    assert len(set(split["train"])) == len(rows) == 200
    assert len({r["repo"] for r in rows}) == 64
    assert sha(root / "protocol.json") == plan["protocol_sha256"]
    history = read(root/"train.json")
    events = [json.loads(x) for x in (root/"events.jsonl").read_text(encoding="utf8").splitlines() if x]
    journal = [{k: v for k, v in e.items() if k != "time"} for e in events if e.get("name")]
    assert journal[:len(history)] == history
    if not partial:
        assert len(history) == len(journal) == len(rows)
        assert events[-1].get("event") == "completed" and events[-1]["mode"] == "train"
    assert 0 < len(history) <= len(rows)
    initial = read(ROOT / "runs" / (VERSION+"-initial.json"))
    policy = initial["policy"]
    assert policy == plan["evaluation"]["main"]["baseline_policy"] == plan["evaluation"]["reserve"]["baseline_policy"]
    assert initial["protocol"] == plan["protocol_sha256"]
    entries, attempts = [], []
    step = 0
    for i, e in enumerate(history):
        m = rows[i]
        assert e["task"] == m["task"] and m["index"] == i and e["epoch"] == 0
        assert e["name"] == f"train-00-{i:03d}-{m['task']}"
        assert e["protocol"] == initial["protocol"] and e["lam"] == cfg["lam"]
        assert e["seed"] == m["group_seed"] == cfg["seed"] + 100*i and e["policy"] == policy
        assert e["fingerprint"] == m["fingerprint"]["sha256"] and e["environment"] == m["environment"]
        p = root / (e["name"]+".json.gz")
        digest = sha(p)
        assert digest == p.with_suffix(".sha256").read_text().strip()
        with gzip.open(p, "rt", encoding="utf8") as f:
            group = json.load(f)
        for key in ("task", "mode", "lam", "policy", "seed", "protocol", "environment",
                    "adapter", "fingerprint", "resolution", "validity", "summary", "seconds"):
            assert e[key] == group[key], (e["task"], key)
        eligible = group["trajectories"]
        trajectories = sorted(eligible+group["quarantine"], key=lambda tr: tr["slot"])
        assert [tr["slot"] for tr in trajectories] == list(range(1, cfg["k"]+1))
        batch = [episode(arm, i, m, e, tr) for tr in trajectories]
        v = e["validity"]
        assert len(eligible) == v["eligible"] == sum(r["eligible"] for r in batch)
        assert [r["slot"] for r in batch if r["eligible"]] == v["eligible_slots"]
        assert sum(r["turns"] > 0 for r in batch) == v["sampled"]
        assert sum(r["tokens"] for r in batch) == v["generated"]
        assert sum(r["tokens"] for r in batch if r["updated"]) == v["update_tokens"]
        assert len({r["initial_prompt_sha256"] for r in batch}) == 1
        attempts.extend(batch)
        rewards = [tr["reward"] for tr in eligible]
        solved = [tr["solved"] for tr in eligible]
        varied = len(set(rewards)) > 1
        mixed_pass = len(set(solved)) > 1
        all_solved = bool(solved) and all(solved)
        none_solved = bool(solved) and not any(solved)
        upd = "checkpoint" in e
        assert upd == ("audit" in e) == (e["resolution"] == "mixed")
        assert (len(eligible) < v["minimum"]) == (e["resolution"] == "insufficient_valid")
        if upd:
            step += 1
            audit = e["audit"]
            assert varied and len(eligible) >= v["minimum"]
            assert e["checkpoint"] == f"runs/{root.name}/step-{step:03d}"
            assert audit["step"] == step and policy == audit["policy_before"] != audit["policy"]
            assert math.isfinite(audit["weight_delta_l2"]) and audit["weight_delta_l2"] > 0
            assert 0 <= audit["max_reload_logp_error"] <= .002
            inspect_update(group, audit, cfg)
            policy = audit["policy"]
        entries.append(dict(index=i, task=e["task"], repo=m["repo"], seed=e["seed"],
                    base_commit=m["base_commit"], environment=m["environment"],
                    environment_fingerprint_sha256=m["fingerprint"]["sha256"],
                    history=m["history_status"], resolution=e["resolution"],
                    eligible=len(eligible), varied_reward=int(varied), mixed_solved=int(mixed_pass),
                    all_solved=int(all_solved), none_solved=int(none_solved),
                    reward_varied_all_solved=int(varied and all_solved),
                    reward_varied_none_solved=int(varied and none_solved),
                    updated=int(upd), partial=int(any(r["partial_observed"] for r in batch)),
                    f2p=m["f2p"], p2p=m["p2p"], checkpoint=e.get("checkpoint",""),
                    trace_sha256=digest, initial_prompt_sha256=batch[0]["initial_prompt_sha256"]))
    updates = [r for r in entries if r["updated"]]
    result = dict(arm=arm, groups=len(entries), slots=len(attempts), final_policy=policy,
                  admitted=sum(r["eligible"] for r in attempts),
                  excluded_by_category=dict(Counter(r["category"] for r in attempts if not r["eligible"])),
                  eligible_reward_variation=sum(r["varied_reward"] for r in entries),
                  eligible_mixed_solved=sum(r["mixed_solved"] for r in entries),
                  reward_varied_all_solved=sum(r["reward_varied_all_solved"] for r in entries),
                  reward_varied_none_solved=sum(r["reward_varied_none_solved"] for r in entries),
                  all_solved_groups=sum(r["all_solved"] for r in entries),
                  all_failed_groups=sum(r["none_solved"] for r in entries),
                  observed_stable_partial_tasks=sum(r["partial"] for r in entries),
                  accepted_updates=step, updated_repos=len({r["repo"] for r in updates}),
                  accepted_updates_with_mixed_solved=sum(r["mixed_solved"] for r in updates),
                  accepted_updates_by_history=dict(Counter(r["history"] for r in updates)),
                  slots_used=sum(r["updated"] for r in attempts),
                  trained_response_tokens=sum(r["tokens"] for r in attempts if r["updated"]))
    assert step == len(updates) == len({r["task"] for r in updates})
    write_csv(dest/f"{arm}-rollouts.csv", attempts, list(attempts[0]))
    write_csv(dest/f"{arm}-signals.csv", entries, list(entries[0]))
    result.update(dict(
        version=VERSION,
        data_release_lock_sha256=plan["data_release_lock"],
        protocol_sha256=plan["protocol_sha256"],
        evaluation_plan_sha256=sha(OUT/"evaluation-plan.json"),
        config_sha256=sha(ref), split_sha256=sha(ROOT/cfg["split"]),
        model=plan["instance"]["model"], model_revision=plan["instance"]["revision"],
        independent_updated_task_ids=[r["task"] for r in updates],
        updated_repositories=sorted({r["repo"] for r in updates}),
        eligible_rollouts_in_updates=sum(r["updated"] for r in attempts),
        definitions={
            "eligible_rollout": "verified-v1 gate admits the slot. Updates require 5 or 6 eligible members and reward variation",
            "accepted_update": "history contains a checkpoint and accepted audit with nonzero gradients and positive weight delta",
            "independent_updated_task": "unique task ID in accepted checkpoint groups",
            "reward_variation": "eligible terminal rewards differ within the group",
            "mixed_solved": "eligible solved flags include both success and failure",
            "stable_partial": "at least one edit probe or final grade improves some F2P while all P2P remain passed",
            "eligible_rollouts_in_updates": "eligible rollout slots passed to each accepted optimizer update",
            "trained_response_tokens": "output tokens passed once to optimization, not multiplied by optimizer epochs",
            "excluded_by_category": "count of sampled slots rejected by the validity gate, grouped by gate category",
        }))
    return entries, result


def main():
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=["full", "zero"], action="append")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--output", required=True)
    a = parser.parse_args()
    dest = OUT / a.output
    if dest.exists() or dest.parent != OUT:
        raise FileExistsError("choose a fresh directory directly under the study results")
    reports, tables = {}, {}
    for arm in a.arm or ["full", "zero"]:
        tables[arm], reports[arm] = audit(arm, dest, a.partial)
    if len(tables) == 2:
        assert dict(read(ROOT/"configs/pool-v2-1-full.json"), lam=0) == read(ROOT/"configs/pool-v2-1-zero.json")
        paired = []
        for full, zero in zip(tables["full"], tables["zero"]):
            base = {k:full[k] for k in ("index","task","repo","seed","base_commit","history",
                    "environment","environment_fingerprint_sha256","initial_prompt_sha256")}
            assert all(zero[k] == val for k,val in base.items())
            state = ("neither","zero_only","full_only","both")[2*full["updated"]+zero["updated"]]
            paired.append(dict(**base, update_overlap=state, full=full["resolution"], zero=zero["resolution"]))
        reports["paired"] = dict(common_groups=len(paired),
            update_overlap=dict(Counter(r["update_overlap"] for r in paired)),
            definitions={"overlap": "same task index is counted according to each arm's accepted checkpoint record"})
        write_csv(dest/"paired-training.csv", paired, list(paired[0]))
    atomic_text(dest/"summary.json", json.dumps(reports, indent=2)+"\n")
    print(json.dumps(reports))


if __name__ == "__main__":
    main()
