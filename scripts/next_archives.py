"""Prefetch pinned training archives without changing an active screen's records.

'plan' runs in the WSL controller. 'fetch' also works with native Python + curl.
The running screen creates the raw task before downloading. Claim no such task
and publish complete files only, using an exclusive link in the archive folder.
"""
from __future__ import annotations

import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile
import tempfile
import time

from audit import ROOT, read
from checkpoints import sha256

OUT = ROOT / "results/next-pool"
ARCHIVES = ROOT / "data/archives"


def plan(batch: str):
    from next_pool import shard, source
    from scale_plan import lock_json
    p = OUT / f"{batch}-plan.json"
    spec = read(p)
    data, _ = shard()
    if spec["source"] != source.DATA_SHA:
        raise ValueError("manifest shard changed")
    rows = [{k: data[t][k] for k in ("id", "repo", "base_commit")} for t in spec["tasks"]]
    lock_json(OUT / f"{batch}-archives.json", dict(plan=sha256(p), rows=rows))


def verify(archive, revision):
    total = 0
    with tarfile.open(archive, mode="r|gz") as tf:
        for m in tf:
            path = PurePosixPath(m.name)
            if (not path.parts or not path.parts[0].endswith("-" + revision)
                    or path.is_absolute() or ".." in path.parts or ".git" in path.parts):
                raise ValueError("invalid revision or entry")
            if m.isfile():
                total += m.size
            if total > 150 * 1024**2:
                raise ValueError("archive exceeds the original extraction limit")
    if not total:
        raise ValueError("no regular files")
    return total


def fetch(r, batch, max_seconds):
    t, repo, rev = r["id"], r["repo"], r["base_commit"]
    if not (re.fullmatch(r"[-.\w]+/[-.\w]+", repo) and re.fullmatch("[a-f0-9]{40}", rev)
            and re.fullmatch(r"[-.\w]+__[-.\w]+-\d+", t)):
        raise ValueError("bad pinned row")
    target = ARCHIVES / f"{t}.tar.gz"
    raw = ROOT / f"data/raw/{t}.json"
    # Do not touch in-progress downloads, recorded failures, or previous archives.
    def claimed():
        return (target.exists() or raw.exists() or target.with_suffix(".partial").exists()
                or (ROOT / f"data/next/{batch}/first/{t}.json").exists())
    if claimed():
        return dict(task=t, status="owned")
    start = time.monotonic()
    row = dict(task=t, status="failed")
    with tempfile.TemporaryDirectory(dir=ARCHIVES, prefix="fetch-") as location:
        tmp = Path(location) / "partial.tar.gz"
        try:
            proc = subprocess.run(["curl", "--proto", "=https", "--proto-redir", "=https",
                    "--silent", "--show-error", "--fail", "--location", "--max-redirs", "3",
                    "--max-filesize", str(150 * 1024**2), "--connect-timeout", "10",
                    "--max-time", str(max_seconds), "--output", str(tmp),
                    f"https://codeload.github.com/{repo}/tar.gz/{rev}"],
                    capture_output=True, timeout=max_seconds+10)
            if proc.returncode:
                row.update(error=proc.stderr.decode(errors="replace")[:200], code=proc.returncode)
            else:
                row.update(unpacked=verify(tmp, rev), size=tmp.stat().st_size, sha256=sha256(tmp))
                if claimed():
                    row["status"] = "claimed-while-downloading"
                else:
                    os.link(tmp, target)
                    row["status"] = "fetched"
        except (OSError, ValueError, tarfile.TarError, EOFError, subprocess.TimeoutExpired) as exc:
            row.update(error=f"{type(exc).__name__} {str(exc)[:150]}")
    row["seconds"] = round(time.monotonic()-start, 3)
    print(json.dumps(row), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan", "fetch"])
    parser.add_argument("batch")
    parser.add_argument("--workers", type=int, choices=[1, 2, 3, 4], default=3)
    parser.add_argument("--seconds", type=int, default=95)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--limit", type=int)
    a = parser.parse_args()
    if not re.fullmatch("[a-z0-9-]+", a.batch):
        raise SystemExit("invalid batch")
    if a.action == "plan":
        plan(a.batch)
        return
    entries = read(OUT / f"{a.batch}-archives.json")
    manifest = OUT / f"{a.batch}-plan.json"
    if (entries["plan"] != sha256(manifest)
            or read(manifest)["tasks"] != [r["id"] for r in entries["rows"]]):
        raise ValueError("mismatched frozen plan")
    pending = entries["rows"][a.start:][:a.limit]
    with ThreadPoolExecutor(a.workers) as pool:
        results = list(pool.map(lambda r: fetch(r, a.batch, a.seconds), pending))
    print(dict(collections.Counter(r["status"] for r in results)), flush=True)


if __name__ == "__main__":
    main()
