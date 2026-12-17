"""Process-scoped environment adapter for a single controller group or homogeneous screen.

A controller processes one task at a time. Its public tests, probes and final grades
must all share the same read-only dependency tree. Nested rollout threads inherit
the selection. Mixed task groups in one process are not allowed.
"""
from contextlib import contextmanager
import os
import shutil
import tempfile
from pathlib import Path
import re
import threading

from mile import agent, sandbox

_guard = threading.Lock()


def stage_metadata(root):
    """Read static version declarations only, never run a repository setup file."""
    if (root/"workalendar").is_dir():
        project = "workalendar"
        source = (root/"setup.py").read_text()
        version = re.search(r"""(?m)^version\s*=\s*['"]([\d.]+(?:dev\d+)?)['"]""",source)
    elif (root/"flake8_simplify").exists() or (root/"flake8_simplify.py").exists():
        project = "flake8_simplify"
        source = (root/"setup.cfg").read_text()
        version = re.search(r"(?m)^version\s*=\s*([0-9.]+)\s*$",source)
    elif (root/"src/flake8").is_dir():
        # Only this exact log destination is writable. /tmp lives in the test namespace.
        (root/"test-logs-3.10.log").symlink_to("/tmp/test-logs-3.10.log")
        return
    else:
        raise ValueError("Unsupported static metadata project")
    if not version:
        raise ValueError("No fixed version declaration")
    value = version[1]
    dist = root/f"{project}-{value}.dist-info"
    dist.mkdir()
    (dist/"METADATA").write_text(f"Metadata-Version: 2.1\nName: {project}\nVersion: {value}\n")


@contextmanager
def profile(name, overlay=None):
    if not re.fullmatch("swe-mile-next(?:-[a-z0-9-]+)?", name):
        raise ValueError("Invalid profile name")
    cache = Path.home()/".local/share"/name
    if cache.is_symlink() or not (cache/"deps").is_dir() or (cache/"deps").is_symlink():
        raise RuntimeError("Missing or untrusted dependency tree")
    if not _guard.acquire(blocking=False):
        raise RuntimeError("A controller cannot mix task environments")
    previous = agent.CACHE, sandbox.CACHE, agent.ROOT, agent.run_tests, sandbox.run_tests
    affinity = None
    try:
        agent.CACHE = sandbox.CACHE = cache
        if overlay is not None:
            agent.ROOT = overlay
        if name == "swe-mile-next-meta1":
            original = sandbox.run_tests

            def with_metadata(repo, args, timeout=40):
                with tempfile.TemporaryDirectory(dir=cache) as temp:
                    shadow = Path(temp)/"repo"
                    shutil.copytree(repo, shadow)
                    stage_metadata(shadow)
                    return original(shadow, args, timeout=timeout)

            agent.run_tests = sandbox.run_tests = with_metadata
        if name in ("swe-mile-next-frames2", "swe-mile-next-async1"):
            original = sandbox.run_tests
            if name == "swe-mile-next-frames2":
                affinity = os.sched_getaffinity(0)
                os.sched_setaffinity(0, {min(affinity)})
                plugin = "pytest_env.plugin"
            else:
                plugin = "pytest_asyncio.plugin"

            def with_env(repo, args, timeout=40):
                return original(repo, ["-p", plugin, *args], timeout=timeout)

            agent.run_tests = sandbox.run_tests = with_env
        yield
    finally:
        agent.CACHE, sandbox.CACHE, agent.ROOT, agent.run_tests, sandbox.run_tests = previous
        _guard.release()
        if affinity:
            os.sched_setaffinity(0, affinity)
