"""Evidence gate shared by CPU replay and the v2 training-only controller.

The locked v1/v2 code, the pinned upstream reward code and model-visible messages
stay untouched. Only a specific, independently witnessed collection abort is
eligible for upstream controlled_partial semantics. Every other gap is isolated.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess

from . import agent, credit, sandbox

VERSION = "verified-v1"
# Original K is fixed. Tolerate at most one quarantined member, so the
# RLOO scaling m/(m-1) changes by at most 4.17% relative to K=6.
MIN_VALID = 5
ATTEMPTS = 6
SYNTAX = {"SyntaxError", "IndentationError", "TabError"}
INFRA = re.compile(
    r"bwrap:|No module named pytest|No space left on device|PermissionError:|"
    r"MemoryError\b|out of memory|read-only file system|Resource temporarily unavailable|"
    r"segmentation fault|killed by signal|fatal python error|timed out|TimeoutExpired|"
    r"dependency_network|cannot allocate memory|disk quota exceeded", re.I)
EXCEPTION = re.compile(r"(?m)^E\s+(?:[\w.]+\.)?([A-Za-z_]\w*(?:Error|Exception)):")
FILE_LINE = re.compile(r'(?m)^E\s+File "/repo/([^"\n]+)", line (\d+)\b')
PROBE_CODE = """
import sys
try:
    compile(sys.stdin.buffer.read(), '<source>', 'exec', dont_inherit=True)
except SyntaxError as e:
    print(type(e).__name__, e.lineno)
else:
    print('OK 0')
"""


def syntax_check(content, version):
    """Compile only, with the task's Python in an isolated, bounded subprocess."""
    if version not in ("3.10", "3.9", "3.8"):
        raise ValueError("unexpected sandbox Python")
    cmd = ["prlimit", "--as=402653184", "--cpu=3", "--core=0", "--nofile=64", "--",
           str(sandbox.CACHE / "usr/bin/bwrap"), "--unshare-all", "--new-session",
           "--die-with-parent", "--cap-drop", "ALL", "--clearenv",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib64", "/lib64", "--dev", "/dev", "--tmpfs", "/tmp",
           "--chdir", "/tmp", "--setenv", "LANG", "C.UTF-8"]
    executable = "/usr/bin/python3.10"
    if version != "3.10":
        runtime = Path.home() / ".local/share" / ("swe-mile-runtime-" + version.replace(".", ""))
        cmd.extend(["--ro-bind", str(runtime), "/runtime", "--setenv", "PYTHONHOME", "/runtime",
                    "--setenv", "LD_LIBRARY_PATH", "/runtime/lib"])
        executable = "/runtime/bin/python" + version
    # No imports from the checkout or execution of user code. No writable host mount.
    cmd.extend(["--", executable, "-B", "-S", "-c", PROBE_CODE])
    p = subprocess.run(cmd, input=content.encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=6, env={"PATH": "/usr/bin:/bin"})
    match = re.fullmatch(rb"(OK|SyntaxError|IndentationError|TabError) (\d+)\n", p.stdout)
    if p.returncode or not match:
        raise sandbox.EnvironmentError("compile witness unavailable")
    return match[1].decode(), int(match[2])


def contract_error(task, grade):
    """Return a specific rejection reason, 'missing', or None for complete evidence."""
    if not isinstance(grade, dict):
        return "absent_grade"
    if grade.get("environment_error"):
        return "infrastructure"
    if grade.get("identity_error"):
        return "ambiguous_targets"
    f, p = task["FAIL_TO_PASS"], task["PASS_TO_PASS"]
    keys = set(f + p)
    if not f or not p or len(keys) != len(f) + len(p):
        raise ValueError("invalid immutable test partition")
    results = grade.get("results")
    if not isinstance(results, dict) or set(results) != keys:
        return "target_set"
    rc = grade.get("rc")
    if type(rc) is not int or not isinstance(grade.get("diagnostic"), str):
        return "malformed_exit"
    if rc < 0 or rc in (124, 137, 139, 143) or INFRA.search(grade["diagnostic"]):
        return "infrastructure"
    if (type(grade.get("duration")) not in (int, float) or
            not math.isfinite(grade["duration"]) or grade["duration"] < 0 or
            not re.fullmatch("[0-9a-f]{64}", str(grade.get("log_sha256", "")))):
        return "malformed_evidence"
    if any(not isinstance(v, str) or v not in ("PASSED", "FAILED", "MISSING") for v in results.values()):
        return "untested_or_ambiguous_status"
    missing = [k for k in f + p if results[k] == "MISSING"]
    solved = all(v == "PASSED" for v in results.values())
    if (any(type(grade.get(k)) is not int for k in ("fixed","stable","f2p","p2p")) or
            grade.get("missing") != missing or grade.get("solved") is not solved or
            grade.get("f2p") != len(f) or grade.get("p2p") != len(p) or
            grade.get("fixed") != sum(results[k] == "PASSED" for k in f) or
            grade.get("stable") != sum(results[k] == "PASSED" for k in p)):
        return "summary_mismatch"
    if missing:
        return "missing"
    return None if rc == (0 if solved else 1) else "exit_result_conflict"


def require_base(task, grade, expected):
    if (contract_error(task, grade) or grade["rc"] != 1 or grade["fixed"] != 0 or
            grade["stable"] != grade["p2p"] or grade["results"] != expected["results"]):
        raise RuntimeError("shared baseline unavailable or different from the frozen contract")


def probe_evidence(task, probe, path, original, edited, version):
    """Do not infer a test failure from a missing result or an exception name."""
    why = contract_error(task, probe)
    if why != "missing":
        return {"kind": why or "complete"}
    log, rc = probe["diagnostic"], probe["rc"]
    errors = EXCEPTION.findall(log)
    error = errors[-1] if errors else "unknown"
    unknown = dict(kind="unattributed_abort", exception=error)
    if len(probe["missing"]) != len(probe["results"]):
        return dict(kind="partial_collection", exception=error)
    # Pytest interrupted during collection, or the conftest import failed before it.
    abort = ((rc == 2 and re.search(r"Interrupted:\s+\d+ errors? during collection", log)) or
             (rc == 4 and re.search(r"ImportError while loading conftest|ConftestImportFailure", log)))
    if not abort or not path or original == edited:
        return dict(kind="unexplained_missing", exception=error)
    if error not in SYNTAX:
        return unknown
    locations = FILE_LINE.findall(log)
    if not locations or locations[-1][0] != path or len(set(errors)) != 1:
        return unknown
    line = int(locations[-1][1])
    try:
        if (syntax_check(original, version) != ("OK", 0) or
                syntax_check(edited, version) != (error, line)):
            return unknown
    except (sandbox.EnvironmentError, subprocess.TimeoutExpired, OSError):
        return dict(kind="infrastructure", detail="compile_witness")
    return dict(kind="model_syntax", exception=error, path=path, line=line, python=version,
                source_sha256=hashlib.sha256(edited.encode()).hexdigest())


def observation_key(grade, evidence):
    if evidence["kind"] not in {"complete", "model_syntax"}:
        return None
    return json.dumps([grade["rc"], grade["results"], evidence], sort_keys=True)


def inspect_attempt(task, base, attempt, initial, version="3.10"):
    """Rebuild changed file contents from the same public actions in either mode.

    Historical rewards, advantages and success flags are never used for admission.
    Only state hashes and verdicts derived here can admit an incomplete collection.
    """
    require_base(task, base, base)
    steps = attempt["steps"]
    if attempt["task"] != task["instance_id"]:
        raise ValueError("wrong task")
    files = initial.copy()
    state = agent.hashes(initial)
    seen = {state: observation_key(base, {"kind": "complete"})}
    events, rejects = [], []
    path = None
    last = seen[state]
    if not steps:
        rejects.append("empty")
    for n, s in enumerate(steps, 1):
        if s.get("public_environment_error"):
            rejects.append("infrastructure")
        if s["before"] != state:
            raise ValueError("broken state chain")
        if not s["changed"]:
            if s["after"] != state or "probe" in s:
                raise ValueError("unexpected probe or undeclared state change")
            continue
        action = agent.parse_action(s["text"])
        path = action.get("path", "").removeprefix("./")
        old, new = action.get("old"), action.get("new")
        if (s["tool"] != "edit_file" or action.get("tool") != "edit_file" or
                not s["valid"] or not s["ok"] or s["changed"] != [path] or
                path not in files or agent.is_probable_test_path(path) or Path(path).name == "conftest.py"
                or not old or old == new or len(new) > 6000 or files[path].count(old) != 1):
            raise ValueError("unreplayable edit")
        files[path] = files[path].replace(old, new, 1)
        state = agent.hashes(files)
        if state != s["after"] or state == s["before"]:
            raise ValueError("edit hash mismatch")
        grade = s.get("probe")
        ev = probe_evidence(task, grade, path, initial[path], files[path], version)
        last = observation_key(grade, ev)
        if last is None:
            rejects.append(ev["kind"])
        elif seen.setdefault(state, last) != last:
            rejects.append("state_drift")
        if ev["kind"] != "complete":
            events.append(dict(turn=n, **ev))
    if attempt["state"] != state:
        raise ValueError("terminal hash mismatch")
    final = attempt.get("final")
    ev = probe_evidence(task, final, path, initial.get(path), files.get(path), version)
    key = observation_key(final, ev)
    if key is None:
        rejects.append(ev["kind"])
    elif last != key:
        rejects.append("terminal_drift")
    if ev["kind"] != "complete":
        events.append(dict(turn="final", **ev))
    if "infrastructure" in rejects:
        category = "infrastructure"
    elif rejects:
        category = "unknown"
    elif events:
        category = "model_syntax"
    else:
        category = "complete"
    return dict(eligible=not rejects, category=category, events=events,
                reasons=list(dict.fromkeys(rejects)), final_kind=ev["kind"])


def invalidate_conflicts(attempts):
    """A shared state with two trusted verdicts is unsafe for either sibling."""
    seen, conflicts = {}, set()
    for record in attempts:
        if not record["validity"]["eligible"]:
            continue
        for step in record["steps"]:
            if step["changed"]:
                p = step["probe"]
                key = (p["rc"], p["results"])
                if seen.setdefault(step["after"], key) != key:
                    conflicts.add(step["after"])
    for record in attempts:
        v = record["validity"]
        if v["eligible"] and any(s["after"] in conflicts for s in record["steps"]):
            v["eligible"], v["category"] = False, "unknown"
            v["reasons"].append("sibling_drift")


def score_attempt(task, base, record, lam):
    if not record["validity"]["eligible"]:
        raise ValueError("invalid attempt cannot receive a reward")
    # Guard the only bridge to upstream controlled_partial. The raw MISSING
    # values stay in the log. The official event maps them to NOT_RUN.
    witnesses = {e["turn"] for e in record["validity"]["events"] if e["kind"] == "model_syntax"}
    for turn, s in enumerate(record["steps"], 1):
        if s["changed"] and (bool(s["probe"]["missing"]) != (turn in witnesses)):
            raise ValueError("missing probe lacks a matching witness")
    final = record["final"]
    if bool(final["missing"]) != ("final" in witnesses):
        raise ValueError("terminal witness mismatch")
    credit.process_credit(task, base, record["steps"], lam)
    record["solved"] = final["solved"]
    record["reward"] = credit.outcome(record["solved"], record["stop"], record["steps"])
    if (not math.isfinite(record["reward"]) or not 0 <= record["reward"] <= 1
            or bool(record["reward"]) != record["solved"]):
        raise RuntimeError("inconsistent outcome")


def decide(attempts, minimum=MIN_VALID):
    """Only admitted members enter dynamic sampling and the true m-1 baseline."""
    if not 2 <= minimum <= ATTEMPTS or len(attempts) != ATTEMPTS:
        raise ValueError("expected six original attempts and a valid minimum")
    good = [r for r in attempts if r["validity"]["eligible"]]
    if len(good) < minimum:
        return good, "insufficient_valid"
    disposition = credit.assign_group(good)
    for r in good:
        if not math.isfinite(r["rloo"]) or abs(r["rloo"]) > 1 + 1e-10:
            raise RuntimeError("invalid RLOO")
        for s in r["steps"]:
            if not math.isfinite(s["advantage"]):
                raise RuntimeError("non-finite step advantage")
    return good, disposition


def group_report(attempts, good, disposition):
    return dict(version=VERSION, minimum=MIN_VALID, requested=len(attempts),
                sampled=sum(bool(r["steps"]) for r in attempts), eligible=len(good),
                eligible_slots=[r["slot"] for r in good],
                categories=dict(Counter(r["validity"]["category"] for r in attempts)),
                exclusions=dict(Counter(reason for r in attempts for reason in r["validity"]["reasons"])),
                witnessed_terminal_failures=sum(r["validity"]["final_kind"] == "model_syntax" for r in good),
                witnessed_recoveries=sum(r["validity"]["category"] == "model_syntax" and
                                          r["validity"]["final_kind"] == "complete" for r in good),
                generated=sum(len(s["output_ids"]) for r in attempts for s in r["steps"]),
                update_tokens=(sum(len(s["output_ids"]) for r in good for s in r["steps"])
                               if disposition == "mixed" else 0))
