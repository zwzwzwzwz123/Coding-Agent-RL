"""Training adapter for the frozen guided scaffold. No dispatch on import.

Only the public controller entry may select the task-specific sandbox. Retain
all six histories on disk, but expose only admitted members to mile.run.train.
"""
from __future__ import annotations

from contextlib import contextmanager
import difflib
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from . import agent, guided, run, sandbox, target_identity, validity


def shadow(task, repo):
    try:
        return sandbox.grade(task, repo)
    except target_identity.TargetConflict as exc:
        return {"identity_error": str(exc), "log_sha256": exc.log_sha256}
    except (sandbox.EnvironmentError, subprocess.TimeoutExpired, OSError) as exc:
        # Controller-only. Never echo hidden test diagnostics into the conversation.
        return {"environment_error": type(exc).__name__,
                "reason": str(exc)[:300]}


class VerifiedAgent(guided.GuidedAgent):
    """Use the unchanged interactive scaffold; defer judgement to the evidence gate."""
    def __init__(self, task, turns, train):
        if not train:
            raise ValueError("training only")
        # Disable the base class' eager probe. Still use the same edit, prompt,
        # hints, run_test command and public observations. We attach one probe below.
        super().__init__(task, turns=turns, train=False)

    def act(self, raw):
        try:
            s = super().act(raw)
        except (sandbox.EnvironmentError, subprocess.TimeoutExpired, OSError) as exc:
            # Only a failed public test is recoverable here. A write failure or
            # a damaged working tree must never be reported as a successful edit.
            public = agent.parse_action(raw).get("tool")
            if public not in ("run_test", "execute_bash"):
                raise
            return dict(tool="execute_bash", valid=True, ok=False, before=self.state,
                        after=self.state, changed=[], exposures=[],
                        observation="Public test unavailable.",
                        public_environment_error=type(exc).__name__)
        if s["changed"]:
            s["probe"] = shadow(self.task, self.repo)
        return s

    def finish(self, base, lam):
        final = shadow(self.task, self.repo)
        patch = "".join("".join(difflib.unified_diff(
            self.initial[p].splitlines(True), self.files[p].splitlines(True), f"a/{p}", f"b/{p}"))
            for p in sorted(self.files) if self.files[p] != self.initial[p])
        return dict(task=self.task["instance_id"], stop=self.stop, state=self.state, final=final,
                    patch=patch, messages=self.messages, steps=self.steps)


@contextmanager
def guided_training(task, expected, context):
    """The frozen sampler imports GuidedAgent lazily. Bind only during one group.

    The surrounding v2 profile's process lock excludes concurrent tasks. Once
    the locked sampler has joined all rollout threads, restore every binding.
    """
    original, grader = guided.GuidedAgent, agent.grade
    if original is not VerifiedAgent.__bases__[0] or grader is not sandbox.grade:
        raise RuntimeError("unexpected concurrent agent adapter")

    def base_grade(loaded, repo):
        if loaded != task or "base" in context:
            raise RuntimeError("unexpected base call")
        try:
            base = sandbox.grade(loaded, repo)
        except (sandbox.EnvironmentError, subprocess.TimeoutExpired, OSError, target_identity.TargetConflict) as exc:
            raise RuntimeError("shared baseline failed") from exc
        validity.require_base(task, base, expected)
        context["base"] = base
        return base

    class BoundAgent(VerifiedAgent):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            # Store the public snapshot once for independent edit reconstruction.
            if "initial" not in context:
                context["initial"] = self.initial
            elif self.initial != context["initial"]:
                self.close()
                raise RuntimeError("sibling initial state mismatch")

    try:
        guided.GuidedAgent, agent.grade = BoundAgent, base_grade
        yield
    finally:
        guided.GuidedAgent, agent.grade = original, grader


def validate_steps(attempts, cfg, policy, seed):
    if len(attempts) != cfg["k"] or cfg["k"] != validity.ATTEMPTS:
        raise ValueError("incomplete sampling group")
    for r in attempts:
        if len(r["steps"]) > cfg["turns"] or r["stop"] not in {"submit", "context", "turns"}:
            raise ValueError("invalid termination")
        for i, s in enumerate(r["steps"]):
            if (s["policy"] != policy or s["sample_seed"] != seed + i or not s["prompt_ids"]
                    or len(s["prompt_ids"]) + cfg["max_new"] > cfg["context"]
                    or not 0 < len(s["output_ids"]) <= cfg["max_new"]):
                raise ValueError("unexpected policy, seed or token budget")


def adjudicate(task, attempts, base, initial, version, lam):
    """Evaluate gate first, including sibling conflicts, then compute official credit."""
    for slot, r in enumerate(attempts, 1):
        r["slot"] = slot
        if any(k in r for k in ("reward", "solved", "rloo")) or any(
                "credit" in s or "advantage" in s for s in r["steps"]):
            raise ValueError("must adjudicate raw evidence, never cached labels")
        r["validity"] = validity.inspect_attempt(task, base, r, initial, version)
    validity.invalidate_conflicts(attempts)
    for r in attempts:
        if r["validity"]["eligible"]:
            validity.score_attempt(task, base, r, lam)
    good, disposition = validity.decide(attempts)
    rejected = [r for r in attempts if not r["validity"]["eligible"]]
    report = validity.group_report(attempts, good, disposition)
    return dict(trajectories=good, quarantine=rejected, resolution=disposition,
                validity=report, summary=run.metrics(good) if good else {"n": 0})


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def store_once(path, obj):
    """Make an immutable gzip + hash pair. Incomplete records fail closed on resume."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with gzip.open(temp, "wt", compresslevel=3) as f:
            json.dump(obj, f, allow_nan=False, separators=(",", ":"))
        os.link(temp, path)
        with path.with_suffix(".sha256").open("x") as f:
            f.write(sha(path) + "\n")
    finally:
        temp.unlink()


def read_record(path, identity):
    if sha(path) != path.with_suffix(".sha256").read_text().strip():
        raise RuntimeError("altered group checkpoint")
    with gzip.open(path, "rt") as f:
        obj = json.load(f)
    if any(obj.get(k) != v for k, v in identity.items()):
        raise RuntimeError("wrong record identity")
    trusted = obj["trajectories"]
    a = trusted + obj["quarantine"]
    if (sorted(r["slot"] for r in a) != list(range(1, validity.ATTEMPTS+1)) or
            not all(r["validity"]["eligible"] for r in obj["trajectories"]) or
            any(r["validity"]["eligible"] for r in obj["quarantine"]) or
            obj["validity"] != validity.group_report(a, obj["trajectories"], obj["resolution"])):
        raise RuntimeError("invalid group checkpoint")
    if (any(any(k in r for k in ("reward", "solved", "rloo")) or
            any("advantage" in s or "credit" in s for s in r["steps"]) for r in obj["quarantine"]) or
            obj["summary"] != (run.metrics(trusted) if trusted else {"n":0})):
        raise RuntimeError("corrupt quarantine or summary")
    recorded = [(r.get("rloo"), [s.get("advantage") for s in r["steps"]]) for r in trusted]
    good, disposition = validity.decide(a)
    if (disposition != obj["resolution"] or
            recorded != [(r.get("rloo"), [s.get("advantage") for s in r["steps"]]) for r in good]):
        raise RuntimeError("cached advantage mismatch")
    return obj


def make_recorder(manifest, expected, protocol_hash, enter):
    """Compatible with run.train. The caller must first verify the immutable v2 lock."""
    def record(remote, task_id, k, train, cfg, seed, root, name, policy):
        if (not train or cfg != expected or not cfg["dynamic"] or cfg["scaffold"] != "guided"
                or not cfg["stable_test_timings"] or not cfg["scale_recheck"] or k != validity.ATTEMPTS
                or k != cfg["k"] or task_id not in manifest):
            raise ValueError("only the frozen v2 training schedule is supported")
        row = manifest[task_id]
        if (seed != row["group_seed"] or name != f"train-00-{row['index']:03d}-{task_id}"
                or row["role"] != "common-train"):
            raise ValueError("task order or seed mismatch")
        identity = dict(task=task_id, mode="train", policy=policy, seed=seed, lam=cfg["lam"],
                        protocol=protocol_hash, adapter=row["adapter"], environment=row["environment"],
                        fingerprint=row["fingerprint"]["sha256"])
        path = root / (name + ".json.gz")
        if path.exists():
            obj = read_record(path, identity)
            validate_steps(obj["trajectories"] + obj["quarantine"], cfg, policy, seed)
            run.log("reuse", name)
        else:
            start = time.monotonic()
            run.log("begin", name, "seed", seed, "policy", policy[:12])
            context = {}
            with enter(row):
                task = agent.load_task(task_id)
                check = agent.ROOT / "data/scale/recheck" / (task_id+".json")
                if sha(check) != row["inputs"][2]["sha256"] or task["base_commit"] != row["base_commit"]:
                    raise RuntimeError("task drift")
                base = json.loads(check.read_text())["checks"][0]
                profile = sandbox.ROOT / row["fingerprint"]["path"]
                if sha(profile) != identity["fingerprint"]:
                    raise RuntimeError("profile drift")
                version = ".".join(json.loads(profile.read_text())["python"].split(".")[:2])
                with target_identity.hidden_only(task, row["verified_aliases"]), guided_training(task, base, context):
                    attempts = agent.roll_group(remote, task_id, k, train, cfg, seed, run.progress)
                validate_steps(attempts, cfg, policy, seed)
                scored = adjudicate(task, attempts, context["base"], context["initial"], version, cfg["lam"])
                # An isolated infrastructure interruption is tolerated only when the
                # shared baseline still holds. Do not silently lose a broken task.
                if scored["validity"]["categories"].get("infrastructure"):
                    with target_identity.hidden_only(task,row["verified_aliases"]):
                        control = guided.GuidedAgent(task, turns=cfg["turns"], train=False)
                        try:
                            recheck = sandbox.grade(task, control.repo)
                            validity.require_base(task, recheck, base)
                            scored["baseline_recheck_sha256"] = recheck["log_sha256"]
                        finally:
                            control.close()
            obj = dict(**identity, **scored, base=context["base"], finished_at=run.now(),
                       seconds=round(time.monotonic()-start, 3))
            store_once(path, obj)
            run.log("finish", name, obj["resolution"], obj["validity"], obj["seconds"])
        # The frozen train loop strips only 'trajectories' from the event log.
        # Keep hidden tests and rejected outputs solely in the local gzip.
        return {key: value for key, value in obj.items() if key not in ("quarantine", "base")}
    return record
