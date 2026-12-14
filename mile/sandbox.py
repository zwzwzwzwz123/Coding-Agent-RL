"""Execute public repository tests in a fresh, networkless Linux namespace."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import time
from .upstream import grader

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get("MILE_CACHE", "~/.local/share/swe-mile-lab")).expanduser()
ARCHIVES = ROOT / "data/archives"


class EnvironmentError(RuntimeError):
    """An infrastructure failure must not be recorded as policy failure."""


def unpack(task, dest: Path):
    """Only ordinary files and directories from the pinned Git tree are exposed."""
    with tarfile.open(ARCHIVES / f"{task['instance_id']}.tar.gz") as tar:
        size = 0
        for item in tar:
            parts = PurePosixPath(item.name).parts
            if not parts or not parts[0].endswith("-" + task["base_commit"]):
                raise EnvironmentError("wrong archive revision")
            if ".." in parts or item.name.startswith("/") or ".git" in parts:
                raise EnvironmentError("invalid archive entry")
            if not item.isfile():
                continue
            size += item.size
            if size > 150 * 1024**2:
                raise EnvironmentError("archive too large")
            path = dest.joinpath(*parts[1:])
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                shutil.copyfileobj(tar.extractfile(item), out)


def apply_patch(repo, patch):
    proc = subprocess.run(["git", "apply", "--whitespace=nowarn", "-"],
                          cwd=repo, input=patch.encode(), capture_output=True, timeout=20)
    if proc.returncode:
        raise EnvironmentError(proc.stderr.decode(errors="replace")[:500])


def run_tests(repo, args, timeout=40):
    bwrap = CACHE / "usr/bin/bwrap"
    cmd = [str(bwrap) if bwrap.exists() else "bwrap", "--unshare-all", "--die-with-parent",
           "--new-session", "--cap-drop", "ALL", "--clearenv",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
           "--ro-bind", str(CACHE / "deps"), "/deps",
           "--ro-bind", str(repo), "/repo", "--chdir", "/repo"]
    for key, value in dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", HOME="/tmp", TZ="UTC",
                           PYTHONPATH="/repo/src:/repo:/deps", PYTHONDONTWRITEBYTECODE="1",
                           PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONHASHSEED="42").items():
        cmd.extend(["--setenv", key, value])
    if (repo / "logs").is_dir():
        cmd.extend(["--tmpfs", "/repo/logs"])
    cmd.extend(["--", "/usr/bin/python3", "-S"])
    if (repo / "mpmath").is_dir():
        # test_eig_dyn draws matrices via mp.rand() from Python's global PRNG.
        # Fix the same draws for public tests, probes and final verification.
        cmd.extend(["-c", "import random, pytest, sys; random.seed(42); sys.exit(pytest.main(sys.argv[1:]))"])
    else:
        cmd.extend(["-m", "pytest"])
    cmd.extend(["-o", "addopts=", *args])
    # Resource ceilings apply only to this child. No model-produced shell is executed.
    cmd = ["prlimit", "--as=1610612736", "--cpu=30", "--nofile=512",
           "--fsize=16777216", "--core=0", "--", *cmd]
    with tempfile.TemporaryFile() as f:
        start = time.monotonic()
        p = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                           cwd=repo, timeout=timeout, env={"PATH": "/usr/bin:/bin"})
        f.seek(0)
        output = f.read().decode("utf-8", errors="replace")
    if "bwrap:" in output[:150] or "No module named pytest" in output:
        raise EnvironmentError(output[:300])
    return p.returncode, output, time.monotonic() - start


def test_args(task):
    args = shlex.split(task["install_config"]["test_cmd"])
    if args[:3] == ["python", "-m", "pytest"]:
        args = args[2:]
    if args[0] != "pytest" or any(a in {";", "&&", "||", "|"} for a in args):
        raise EnvironmentError("requires custom runner")
    return args[1:]


def grade(task, repo):
    """Use an isolated snapshot. Never send this result or the hidden tests to the actor."""
    with tempfile.TemporaryDirectory(prefix="shadow-", dir=CACHE) as temp:
        shadow = Path(temp) / "repo"
        shutil.copytree(repo, shadow)
        apply_patch(shadow, task["test_patch"])
        rc, log, duration = run_tests(shadow, test_args(task))
    observed = grader.parse_log_pytest(log)
    f, p = task["FAIL_TO_PASS"], task["PASS_TO_PASS"]
    missing = [k for k in f + p if k not in observed]
    result = {k: observed.get(k, "MISSING") for k in f + p}
    return {"rc": rc, "duration": round(duration, 4),
            "fixed": sum(result[k] == "PASSED" for k in f), "f2p": len(f),
            "stable": sum(result[k] == "PASSED" for k in p), "p2p": len(p),
            "missing": missing, "solved": bool(f) and all(v == "PASSED" for v in result.values()),
            "results": result, "log_sha256": hashlib.sha256(log.encode()).hexdigest(),
            "diagnostic": log[-1200:] if missing or rc not in (0, 1) else ""}


def qualify(task):
    results = []
    for phase in ("base", "gold", "reset"):
        with tempfile.TemporaryDirectory(prefix="primary-", dir=CACHE) as temp:
            repo = Path(temp)
            unpack(task, repo)
            if phase == "gold":
                apply_patch(repo, task["patch"])
            r = grade(task, repo)
            results.append(dict(phase=phase, **r))
            if r["missing"] or r["rc"] not in (0, 1):
                break
    ok = (len(results) == 3 and all(
        not r["missing"] and r["p2p"] == r["stable"] > 0 and r["f2p"] > 0
        and r["fixed"] == (r["f2p"] if i == 1 else 0) and r["rc"] == (0 if i == 1 else 1)
        and all(r["results"][k] == ("PASSED" if i == 1 else "FAILED") for k in task["FAIL_TO_PASS"])
        for i, r in enumerate(results)) and results[0]["results"] == results[-1]["results"])
    return dict(id=task["instance_id"], commit=task["base_commit"], eligible=ok, checks=results)


if __name__ == "__main__":
    import sys
    result = qualify(json.loads(Path(sys.argv[1]).read_text()))
    print(json.dumps(result))
    sys.exit(0 if result["eligible"] else 1)
