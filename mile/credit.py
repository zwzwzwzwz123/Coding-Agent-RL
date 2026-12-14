"""Route observed events through SWE-MILE, then add a leave-one-out outcome baseline."""
from __future__ import annotations
import math
import numpy as np
from .upstream import metadata, partition, rloo
from rllm.harnesses.action_event import (ActionEvent, FileExposure, TestEvent, ACTION_EVENT_METADATA_KEY,
                                          action_category_for, ChangedFile)
from rllm.types import Step, Trajectory, TrajectoryGroup
from rllm.rewards.milestone_reward import (MilestoneContext, MilestoneRewardConfig,
    annotate_trajectory_milestone_rewards, MILESTONE_CONTEXT_METADATA_KEY)


def verifier_event(probe, index, state):
    states = {name: ("NOT_RUN" if status == "MISSING" else status)
              for name, status in probe["results"].items()}
    return TestEvent(probe_id=f"verify-{index}", repo_state=state, shadow_repo_state=state,
                     status="completed", turn_id=index, trusted=True,
                     result_source="collection_abort" if probe["missing"] else "pytest_summary",
                     result_completeness="controlled_partial" if probe["missing"] else "full",
                     test_results=states, duration=probe["duration"], exit_code=probe["rc"],
                     passed=sum(s == "PASSED" for s in states.values()),
                     failed=sum(s == "FAILED" for s in states.values()),
                     not_run=sum(s == "NOT_RUN" for s in states.values())).model_dump(mode="json")


def build_trajectory(task, base, steps):
    ctx = MilestoneContext(task_metadata=metadata(task), shadow_schema_version=6,
                           shadow_baseline_test_event=verifier_event(base, 0, task["base_commit"]))
    trajectory = Trajectory(metadata={MILESTONE_CONTEXT_METADATA_KEY: ctx.model_dump(mode="json")})
    for i, s in enumerate(steps, 1):
        tool = s["tool"]
        exposures = [FileExposure(path=name, behavior=kind,
                     exposure_kind="content" if kind == "read" else "path", source="dedicated_tool")
                     for name, kind in s.get("exposures", [])]
        probe = s.get("probe")
        ev = ActionEvent(action_id=f"t{i}", turn_id=i, tool_name=tool,
                         action_category=action_category_for(tool, parsed=s["valid"]),
                         parse_status="ok" if tool else "error",
                         validation_status="ok" if s["valid"] else "error",
                         execution_status="success" if s["ok"] else "error",
                         repo_state_status="ok", repo_state_before=s["before"], repo_state_after=s["after"],
                         repo_changed=s["before"] != s["after"],
                         changed_files=[ChangedFile(path=f, change_type="modified") for f in s.get("changed", [])],
                         visible_characters=len(s["observation"]), file_exposures=exposures,
                         test_event=verifier_event(probe, i, s["after"]) if probe else None)
        trajectory.steps.append(Step(metadata={ACTION_EVENT_METADATA_KEY: ev.model_dump(mode="json")}))
    return trajectory


def process_credit(task, base, steps, lam=0.2):
    """Same code path in the backward-credit ablation, with only lambda changed."""
    cfg = MilestoneRewardConfig(enable=True, beta_any=0.1, beta_frac=0.5,
        verification_weight=0.2, navigation_weight=0.05, format_weight=0.25,
        backward_credit_lambda=lam, backward_credit_gamma=0.9)
    trajectory = build_trajectory(task, base, steps)
    records = annotate_trajectory_milestone_rewards(trajectory, cfg)
    assert len(records) == len(steps)
    for s, r in zip(steps, records, strict=True):
        if not r.verification_available or not r.navigation_available:
            raise RuntimeError(f"Missing milestone contract: {r}")
        if s.get("probe") and not r.verification_updated:
            raise RuntimeError(f"Lost shadow event at {s['after']}")
        s["credit"] = dict(nav=r.navigation_potential_after, veri=r.verification_potential_after,
            delta=r.potential_reward, fmt=r.format_reward, backward=r.backward_credit,
            process=r.process_advantage)
    return [s["credit"] for s in steps]


def outcome(solved, stop, steps):
    if not solved:
        return 0.0
    if stop == "submit":
        return 1.0
    return next((i / len(steps) for i, s in enumerate(steps, 1)
                 if s.get("probe", {}).get("solved")), 0.6)


def assign_group(group):
    if len(group) < 2 or len({r["task"] for r in group}) != 1:
        raise ValueError("RLOO needs a group of >=2 attempts for one task")
    rewards = [r["reward"] for r in group]
    decisions = partition([TrajectoryGroup(trajectories=[Trajectory(reward=x) for x in rewards])])
    advantages, _ = rloo(np.asarray(rewards, dtype=np.float64))
    for i, r in enumerate(group):
        r["rloo"] = float(advantages[i])
        for step in r["steps"]:
            step["advantage"] = r["rloo"] + step["credit"]["process"]
    assert abs(math.fsum(r["rloo"] for r in group)) < 1e-8
    if decisions.kept:
        return "mixed"
    if decisions.hard:
        return "hard"
    return "easy" if min(rewards) == 1 else "passed_uniform"
