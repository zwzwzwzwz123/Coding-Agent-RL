"""Create task-level and verified-update summaries from a completed controller log."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
VERSION = "pool-v2-1-verified-v1"
ARMS = ("full", "zero")


def read(path: Path):
    return json.loads(path.read_text(encoding="utf8"))


def atomic_text(path: Path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".writing", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8", newline="") as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_csv(path: Path, rows: list[dict], columns: list[str]):
    from io import StringIO
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_text(path, stream.getvalue())


def training_windows(events, telemetry):
    """Limit each interval to the current arm, stopping at the last confirmed event.

    A worker that outlives its SSH connection continues to occupy the card.
    Its confirmed stop is counted separately from useful controller time.
    An unobserved gap between two launches is never attributed to training.
    """
    parse = dt.datetime.fromisoformat
    starts = [i for i, e in enumerate(events)
              if e.get("event") == "start" and e.get("mode") == "train"]
    windows = []
    for i, pos in enumerate(starts):
        stop = starts[i + 1] if i + 1 < len(starts) else len(events)
        begin, last = parse(events[pos]["time"]), parse(events[stop - 1]["time"])
        completed = events[stop - 1].get("event") == "completed"
        upper = parse(events[stop]["time"]) if stop < len(events) else None
        observations = [(parse(t["timestamp"]), t["record_type"]) for t in telemetry
                        if begin <= parse(t["timestamp"])
                        and (upper is None or parse(t["timestamp"]) < upper)
                        and (not completed or parse(t["timestamp"]) <= last or
                             t["record_type"] in ("worker_stopped", "worker_stopped_upper_bound"))]
        ps_start = next((t for t, k in observations if k == "worker_start_ps"), None)
        observed = ps_start or next((t for t, k in observations if k == "worker_start"), None)
        first = observed or begin
        stopped = next((t for t, k in observations if k == "worker_stopped" and t >= first), None)
        stopped_upper_bound = next((t for t, k in observations
                                    if k == "worker_stopped_upper_bound" and t >= first), None)
        if stopped and stopped < last:
            raise ValueError("worker stop predates activity in the same launch")
        if stopped_upper_bound and stopped_upper_bound < last:
            raise ValueError("worker stop upper bound predates activity in the same launch")
        # Grow a live window only when another event or telemetry confirms residency.
        end = (stopped or (last if completed else stopped_upper_bound) or
               max([last] + [t for t, k in observations if k in ("gpu", "model_ready")]))
        loss = next((t for t, k in observations if k == "control_connection_lost"), None)
        connected_end = loss or end
        if not first <= connected_end <= end:
            raise ValueError("inconsistent worker timeline")
        windows.append(dict(start=first.isoformat(), end=end.isoformat(),
                            start_source=("worker_start_ps" if ps_start else
                                          "worker_start" if observed else "controller_launch"),
                            end_source=("worker_stopped" if stopped else
                                        ("controller_completed" if completed else
                                        ("worker_stopped_upper_bound" if stopped_upper_bound else
                                         "last_observation"))),
                            resident_seconds=(end-first).total_seconds(),
                            disconnected_seconds=(end-connected_end).total_seconds()))
    return windows


def summarize(arm: str):
    run = f"{VERSION}-{arm}"
    history_path = ROOT / "runs" / run / "train.json"
    history = read(history_path)
    rows, updates = [], []
    for index, event in enumerate(history):
        audit = event.get("audit") or {}
        validity = event["validity"]
        summary = event["summary"]
        if ("checkpoint" in event) != bool(audit) or (event["resolution"] == "mixed") != bool(audit):
            raise ValueError(f"unmatched checkpoint/audit at {event['name']}")
        if audit and (audit["step"] != len(updates) + 1 or
                      audit["trained_tokens"] != validity["update_tokens"]):
            raise ValueError(f"incoherent optimizer receipt at {event['name']}")
        row = {
            "arm": arm,
            "index": index,
            "epoch": event["epoch"],
            "task_id": event["task"],
            "seed": event["seed"],
            "environment": event["environment"],
            "environment_sha256": event["fingerprint"],
            "resolution": event["resolution"],
            "rollouts_requested": validity["requested"],
            "rollouts_sampled": validity["sampled"],
            "rollouts_eligible": validity["eligible"],
            "update_group": int("checkpoint" in event),
            "update_step": audit.get("step"),
            "solved_rollouts": summary.get("solved", 0),
            "rollouts": summary["n"],
            "rewards": json.dumps(summary.get("reward", []), separators=(",", ":")),
            "turns": summary.get("turns", 0),
            "edits": summary.get("edits", 0),
            "generated_tokens": summary.get("generated", 0),
            "all_sampled_tokens": validity["generated"],
            "update_tokens": validity["update_tokens"],
            "invalid_actions": summary.get("invalid", 0),
            "tool_errors": summary.get("tool_errors", 0),
            "action_truncations": summary.get("action_truncations", 0),
            "validity_exclusions": json.dumps(validity["exclusions"], sort_keys=True),
            "witnessed_terminal_failures": validity["witnessed_terminal_failures"],
            "witnessed_recoveries": validity["witnessed_recoveries"],
            "seconds": event["seconds"],
            "update_seconds": audit.get("seconds", 0),
            "checkpoint": event.get("checkpoint", ""),
            "policy": audit.get("policy", ""),
            "grad_norms": json.dumps([x["grad_norm"] for x in audit.get("epochs", [])]),
            "weight_delta_l2": audit.get("weight_delta_l2"),
            "probe_logp_delta": audit.get("probe_logp_delta"),
            "peak_gib": audit.get("peak_gib"),
            "reload_logp_error": audit.get("max_reload_logp_error"),
        }
        rows.append(row)
        if "checkpoint" in event:
            updates.append({
                "arm": arm,
                "update_step": audit["step"],
                "group_index": index,
                "task_id": event["task"],
                "rollouts_sampled": validity["sampled"],
                "rollouts_eligible": validity["eligible"],
                "update_tokens": validity["update_tokens"],
                "update_seconds": audit["seconds"],
                "turns": summary["turns"],
                "reward_vector": json.dumps(summary["reward"], separators=(",", ":")),
                "grad_norms": json.dumps([x["grad_norm"] for x in audit["epochs"]]),
                "losses": json.dumps([x["loss"] for x in audit["epochs"]]),
                "kl": json.dumps([x["kl"] for x in audit["epochs"]]),
                "weight_delta_l2": audit["weight_delta_l2"],
                "probe_logp_delta": audit["probe_logp_delta"],
                "peak_gib": audit["peak_gib"],
                "reload_logp_error": audit["max_reload_logp_error"],
                "policy_before": audit["policy_before"],
                "policy_after": audit["policy"],
                "checkpoint": event["checkpoint"],
            })

    sampled = sum(r["rollouts_sampled"] for r in rows)
    eligible = sum(r["rollouts_eligible"] for r in rows)
    contributing_tasks = sorted({r["task_id"] for r in updates})
    manifest = read(ROOT / "results/pool-v2/v2.1/manifest.json")
    repos_by_task = {row["task"]: row["repo"] for row in manifest}
    for row in rows + updates:
        row["repo"] = repos_by_task[row["task_id"]]
    contributing_repos = sorted({repos_by_task[task] for task in contributing_tasks})
    events = [json.loads(line) for line in (ROOT / "runs" / run / "events.jsonl").read_text().splitlines() if line]
    telemetry_path = ROOT / f"results/{VERSION}/gpu-telemetry.csv"
    telemetry = []
    if telemetry_path.exists():
        with telemetry_path.open(encoding="utf-8-sig", newline="") as stream:
            telemetry = list(csv.DictReader(stream))
    windows = training_windows(events, telemetry)
    worker_elapsed = sum(w["resident_seconds"] for w in windows)
    measured_update_seconds = round(sum(r["update_seconds"] for r in updates), 4)
    requested = sum(r["rollouts_requested"] for r in rows)
    summary = {
        "version": VERSION,
        "arm": arm,
        "source": history_path.relative_to(ROOT).as_posix(),
        "completed_groups": len(rows),
        "resolutions": dict(Counter(row["resolution"] for row in rows)),
        "requested_rollouts": requested,
        "unsampled_slots": requested - sampled,
        "sampled_rollouts": sampled,
        "eligible_rollouts": eligible,
        "excluded_rollouts": requested - eligible,
        "rollouts_in_updates": sum(r["rollouts_eligible"] for r in updates),
        "generated_tokens_including_quarantine": sum(r["all_sampled_tokens"] for r in rows),
        "eligible_generated_tokens": sum(r["generated_tokens"] for r in rows),
        "exclusion_reasons": dict(Counter(
            reason
            for row in rows
            for reason, count in json.loads(row["validity_exclusions"]).items()
            for _ in range(int(count))
        )),
        "updated_groups": len(updates),
        "optimizer_epochs": sum(len(json.loads(r["grad_norms"])) for r in updates),
        "independent_tasks_with_accepted_updates": len(contributing_tasks),
        "task_ids_with_accepted_updates": contributing_tasks,
        "independent_repositories_with_accepted_updates": len(contributing_repos),
        "repositories_with_accepted_updates": contributing_repos,
        "update_tokens": sum(r["update_tokens"] for r in updates),
        "group_seconds": round(sum(r["seconds"] for r in rows), 3),
        "rollout_seconds_per_group_mean": round(sum(r["seconds"] for r in rows) / len(rows), 3) if rows else None,
        "measured_update_seconds": measured_update_seconds,
        "gpu_worker_windows": windows,
        "gpu_worker_elapsed_seconds": worker_elapsed,
        "disconnected_resident_seconds": sum(w["disconnected_seconds"] for w in windows),
        "verified_update_groups_per_gpu_worker_hour": round(len(updates) / (worker_elapsed / 3600), 3) if worker_elapsed else None,
        "verified_independent_tasks_per_gpu_worker_hour": round(len(contributing_tasks) / (worker_elapsed / 3600), 3) if worker_elapsed else None,
        "definition": {
            "eligible_rollout": "counted by the frozen verified-v1 validity gate",
            "updated_group": "controller history contains a checkpoint and accepted update audit",
            "independent_updated_task": "unique task ID among accepted update groups",
            "independent_updated_repository": "unique repository from the frozen v2.1 task manifest among accepted update tasks",
            "gpu_worker_elapsed": "sum of observed worker windows, including tool waits and disconnected residency, excluding gaps between launches. A worker_stopped_upper_bound is a conservative endpoint from an observation interval. Not compute seconds or billed time",
            "group_seconds": "rollout and test seconds before optimization, summed over persisted groups",
            "measured_update_seconds": "sum of worker audit.seconds, separate from rollout time",
            "excluded_rollouts": "requested slots minus eligible slots, including any unsampled slots",
            "update_tokens": "response tokens passed to the optimizer, counted once across repeated epochs",
            "rollouts_in_updates": "eligible slots in accepted groups, no assertion about individual gradient norms",
            "not_inferred": "sampling or static eligibility alone is not counted as a gradient update",
        },
        "limitation": "An unfinished active group is absent until the controller appends it to train.json.",
    }
    return rows, updates, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", choices=ARMS, action="append", help="repeat to report both arms")
    parser.add_argument("--output", default=f"results/{VERSION}/training-report")
    args = parser.parse_args()
    dest = ROOT / args.output
    arms = args.arm or list(ARMS)
    all_summaries = {}
    for arm in arms:
        rows, updates, summary = summarize(arm)
        write_csv(dest / f"{arm}-tasks.csv", rows, list(rows[0]) if rows else ["arm", "index", "task_id"])
        write_csv(dest / f"{arm}-updates.csv", updates,
                  list(updates[0]) if updates else ["arm", "update_step", "task_id"])
        all_summaries[arm] = summary
    atomic_text(dest / "summary.json", json.dumps(all_summaries, ensure_ascii=False, indent=2) + "\n")
    for arm in arms:
        s = all_summaries[arm]
        print(arm, s["completed_groups"], "groups", s["updated_groups"], "updates",
              s["independent_tasks_with_accepted_updates"], "independent updated tasks", flush=True)


if __name__ == "__main__":
    main()
