"""Analyze base-policy pilot groups without exposing tests during sampling."""
from __future__ import annotations

import collections
import json
from pathlib import Path, PurePosixPath
import sys

from audit import ROOT, read, trace, dump
from aggregate import read_csv
from compare import write_csv

# This project keeps the local `mile` package at the workspace root. Add that
# path explicitly so the analyzer works from a clean WSL interpreter too.
sys.path.insert(0, str(ROOT))


def trajectory_features(task: dict, trajectory: dict, actor_class, grade_fn) -> dict:
    """Replay only the saved public actions, then score edits against F2P/P2P offline."""
    actor = actor_class(task, turns=15, train=False)
    probes = []
    try:
        for saved in trajectory["steps"]:
            action = actor.act(saved["text"])
            if action["after"] != saved["after"] or action["changed"] != saved["changed"]:
                raise RuntimeError("public-action replay changed the saved repository state")
            if action["changed"]:
                probes.append(grade_fn(task, actor.repo))
        return dict(
            solved=int(bool(trajectory["solved"])),
            ever_fixed=int(any(p["fixed"] for p in probes)),
            partial_f2p=int(any(0 < p["fixed"] < p["f2p"] for p in probes)),
            max_f2p=max((p["fixed"] / p["f2p"] for p in probes if p["f2p"]), default=0.0),
            public_green=int(any(s.get("ok") and s.get("observation", "").startswith("pytest exit 0\n")
                                 for s in trajectory["steps"])),
            edit_checks=len(probes),
        )
    finally:
        actor.close()


def group_features(group: dict, relevant_files: list[str], per_trajectory: list[dict]) -> dict:
    refs = {PurePosixPath(p).as_posix().lstrip("./") for p in relevant_files}
    read_sets, modified_sets, searched_sets = [], [], []
    for trajectory in group["trajectories"]:
        reads, modified, searched = set(), set(), set()
        for step in trajectory["steps"]:
            exposures = {(PurePosixPath(p).as_posix().lstrip("./"), how)
                         for p, how in step.get("exposures", [])}
            if step.get("tool") == "read_file":
                reads.update(p for p, how in exposures if how == "read")
            searched.update(p for p, how in exposures if how == "search")
            modified.update(step.get("changed", []))
        read_sets.append(reads & refs)
        searched_sets.append(searched & refs)
        modified_sets.append(modified & refs)

    rewards = [f["solved"] for f in per_trajectory]
    return dict(
        task=group["task"], trajectories=len(rewards), successes=sum(rewards),
        terminal_reward_difference=int(len(set(rewards)) > 1),
        partial_f2p_trajectories=sum(f["partial_f2p"] for f in per_trajectory),
        any_partial_f2p=int(any(f["partial_f2p"] for f in per_trajectory)),
        any_ever_f2p_progress=int(any(f["ever_fixed"] for f in per_trajectory)),
        # Older analysis fixtures and any partially recovered trajectory summaries
        # may omit this diagnostic. Missing public-test evidence is not a green run.
        public_green_trajectories=sum(f.get("public_green", 0) for f in per_trajectory),
        best_f2p=max((f["max_f2p"] for f in per_trajectory), default=0.0),
        avg_edit_checks=round(sum(f["edit_checks"] for f in per_trajectory) / max(1, len(per_trajectory)), 3),
        any_reference_read=int(any(read_sets)),
        any_reference_search=int(any(searched_sets)),
        any_reference_modified=int(any(modified_sets)),
        any_reference_read_and_modified=int(any(r & m for r, m in zip(read_sets, modified_sets))),
        reference_files=" ".join(sorted(refs)),
        read_reference_files=" ".join(sorted(set.union(*read_sets) if read_sets else set())),
        modified_reference_files=" ".join(sorted(set.union(*modified_sets) if modified_sets else set())),
        seconds=group.get("seconds"),
        environment_stable=1,
    )


def write_feature_tables(root: Path, task_rows: list[dict], group_rows: list[dict]) -> None:
    """Write mixed stable/environment-error rows with a consistent CSV schema."""
    root.mkdir(parents=True, exist_ok=True)
    for row in task_rows:
        row.setdefault("environment_error", "")
    write_csv(root / "task-features.csv", task_rows)
    write_csv(root / "group-features.csv", group_rows)


def analyze(batch: str) -> None:
    run = f"next-pilot-{batch}"
    selection = read(ROOT / "results/next-pool" / f"{run}-selection.json")
    overlay = ROOT / selection["overlay"]
    from mile import agent
    from mile.sandbox import grade
    # The guided scaffold lives in its own module. Importing it from mile.agent
    # silently worked only in an obsolete local bytecode cache, then failed on
    # a clean interpreter after the GPU pilot had finished.
    from mile.guided import GuidedAgent

    agent.ROOT = overlay
    eval_path = ROOT / "runs" / run / "base.json"
    panel = read(eval_path)
    if [r["task"] for r in panel] != selection["tasks"]:
        raise RuntimeError("pilot panel does not match frozen selection")
    repo_by_task = dict(zip(selection["tasks"], selection["repos"], strict=True))
    task_rows = []
    group_rows = []
    for row in panel:
        task_id = row["task"]
        if "environment_error" in row:
            task_rows.append(dict(task=task_id, repo=repo_by_task[task_id],
                environment_stable=0, environment_error=row["environment_error"]))
            continue
        group = trace(ROOT / "runs" / run / f"{row['name']}.json.gz")
        raw = json.loads((overlay / "data/raw" / f"{task_id}.json").read_text())
        q = read(overlay / "data/qualification" / f"{task_id}.json")
        features = [trajectory_features(raw, trajectory, GuidedAgent, grade) for trajectory in group["trajectories"]]
        summary = group_features(group, q.get("relevant_files", []), features)
        summary.update(repo=raw["repo"], cohort=next(
            r["cohort"] for r in read_csv(ROOT / "results/next-pool" / f"{batch}-qualification.csv")
            if r["task"] == task_id))
        task_rows.append(summary)
        group_rows.append(dict(summary,
            solved=" ".join(str(f["solved"]) for f in features),
            partial_f2p=" ".join(str(f["partial_f2p"]) for f in features),
            best_f2p=" ".join(f"{f['max_f2p']:.3f}" for f in features),
            edit_checks=" ".join(str(f["edit_checks"]) for f in features)))

    root = ROOT / "results" / run
    write_feature_tables(root, task_rows, group_rows)
    ok = [r for r in task_rows if r.get("environment_stable") == 1]
    summaries = {
        "run": run, "intended_tasks": len(selection["tasks"]), "stable_tasks": len(ok),
        "repos": len({r["repo"] for r in ok}), "groups_with_terminal_reward_difference": sum(
            r["terminal_reward_difference"] for r in ok),
        "tasks_with_partial_f2p": sum(r["any_partial_f2p"] for r in ok),
        "tasks_with_any_f2p_progress": sum(r["any_ever_f2p_progress"] for r in ok),
        "tasks_reading_reference_files": sum(r["any_reference_read"] for r in ok),
        "tasks_modifying_reference_files": sum(r["any_reference_modified"] for r in ok),
        "tasks_reading_and_modifying_reference_files": sum(r["any_reference_read_and_modified"] for r in ok),
        "mean_seconds_per_task": (sum(float(r["seconds"] or 0) for r in ok) / len(ok) if ok else None),
        "cohort": collections.Counter(r["cohort"] for r in ok),
        "selection_sha256": selection["config_sha256"],
    }
    dump(root / "pilot-summary.json", summaries)
    print(summaries, flush=True)


def main() -> None:
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("batch")
    a = p.parse_args()
    analyze(a.batch)


if __name__ == "__main__":
    main()
