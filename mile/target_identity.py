"""Verify full pytest identities before accepting the pinned grader's target labels.

The upstream key is the second whitespace-delimited field of the summary.
Never split an F2P into new rewards. Require a unique full name for each F2P,
and complete, explicit evidence for *every* member of a grouped P2P.
"""
from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
import hashlib

from . import sandbox


class TargetConflict(RuntimeError):
    """Ambiguous hidden evidence, not a failed model test."""
    def __init__(self, reason, log):
        super().__init__(reason)
        self.log_sha256 = hashlib.sha256(log.encode()).hexdigest()


def reported(log, keys):
    found = defaultdict(list)
    for raw in log.split("\n"):
        line = sandbox.grader.ANSI_ESCAPE_RE.sub("", raw)
        fields = line.split(None, 2)
        if (len(fields) > 1 and fields[0] in sandbox.grader.STATUSES
                and line.startswith(fields[0]) and fields[1] in keys):
            found[fields[1]].append(line)
    return dict(found)


def identify(lines, members):
    """Return sorted, complete full-name verdicts or reject. '- ' can occur inside an id."""
    if not members or len(set(members)) != len(members) or len(lines) != len(members):
        raise ValueError("member_count")
    results = {}
    for line in lines:
        state, _, name = line.partition(" ")
        if state not in ("PASSED", "FAILED"):
            raise ValueError("member_status")
        matches = [n for n in members if n == name or (state == "FAILED" and name.startswith(n + " - "))]
        if len(matches) != 1 or matches[0] in results:
            raise ValueError("member_identity")
        results[matches[0]] = state
    return dict(sorted(results.items()))


def verify_log(log, task, aliases):
    """Validate without filling any missing statuses or changing upstream grades."""
    fixes = set(task["FAIL_TO_PASS"])
    keys = fixes | set(task["PASS_TO_PASS"])
    lines = reported(log, keys)
    observed = sandbox.grader.parse_log_pytest(log)
    for key, reports in lines.items():
        expected = aliases.get(key, [key])
        if key in fixes and len(expected) != 1:
            raise ValueError("ambiguous_f2p")
        statuses = identify(reports, expected)
        logical = "FAILED" if "FAILED" in statuses.values() else "PASSED"
        if observed.get(key) != logical:
            raise ValueError("aggregate_conflict")
    if set(lines) != keys:
        raise ValueError("missing_identity")


@contextmanager
def hidden_only(task, aliases):
    """Under the exclusive v2 profile lock, agent.run_tests stays the public function."""
    original = sandbox.run_tests
    if set(aliases) - set(task["FAIL_TO_PASS"] + task["PASS_TO_PASS"]):
        raise ValueError("unknown target alias")

    def checked(*args, **kwargs):
        rc, log, duration = original(*args, **kwargs)
        if rc in (0, 1):
            try:
                verify_log(log, task, aliases)
            except ValueError as exc:
                raise TargetConflict(str(exc), log) from exc
        return rc, log, duration

    try:
        sandbox.run_tests = checked
        yield
    finally:
        sandbox.run_tests = original
