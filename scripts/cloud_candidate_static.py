"""Fetch pinned candidate archives and inspect metadata without executing repository code."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlparse

import requests


MAX_DOWNLOAD = 512 * 1024**2
MAX_UNPACKED = 150 * 1024**2
MAX_METADATA_FILE = 2 * 1024**2
ALLOWED_METADATA = {
    "pyproject.toml", "setup.cfg", "setup.py", "tox.ini", "pytest.ini",
    "requirements.txt", "requirements-dev.txt", "requirements-test.txt",
    "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock", "environment.yml",
    "environment.yaml",
}
DEPENDENCY_PATH = re.compile(r"(^|/)(requirements[^/]*\.txt|requirements/[^/]+\.txt)$", re.I)


def atomic_json(path: Path, value: object) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".part", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(json.dumps(value, ensure_ascii=False, indent=2).encode() + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024**2), b""):
            h.update(block)
    return h.hexdigest()


def relevant_metadata(relative: str) -> bool:
    name = PurePosixPath(relative).name
    return name in ALLOWED_METADATA or bool(DEPENDENCY_PATH.search(relative))


def inspect_archive(path: Path, task: dict) -> dict:
    metadata, regular_files, total_size = [], 0, 0
    expected_root = task["repo"].split("/", 1)[1] + "-" + task["base_commit"]
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if not parts or parts[0] != expected_root:
                raise ValueError(f"unexpected archive root: {parts[:1]}")
            if ".." in parts or member.name.startswith("/") or ".git" in parts:
                raise ValueError(f"unsafe archive path: {member.name[:200]}")
            if not member.isfile():
                continue
            regular_files += 1
            total_size += member.size
            if total_size > MAX_UNPACKED:
                raise ValueError("unpacked archive exceeds the official 150 MiB safety ceiling")
            relative = "/".join(parts[1:])
            if not relative or not relevant_metadata(relative):
                continue
            if member.size > MAX_METADATA_FILE:
                metadata.append({"path": relative, "sha256": None, "status": "metadata-file-over-2MiB"})
                continue
            stream = archive.extractfile(member)
            if stream is None:
                continue
            body = stream.read(MAX_METADATA_FILE + 1)
            if len(body) > MAX_METADATA_FILE:
                raise ValueError(f"metadata file too large: {relative}")
            lines = body.decode("utf-8", errors="replace").splitlines()
            if PurePosixPath(relative).name.lower().startswith("requirements"):
                declarations = [line.strip()[:500] for line in lines
                                if line.strip() and not line.lstrip().startswith(("#", "-r ", "--"))]
            else:
                declarations = [line.strip()[:500] for line in lines
                                if re.search(r"(?i)(dependenc|pytest|test|install_requires|requires-python|extras|==|~=)", line)]
            metadata.append({
                "path": relative,
                "size": len(body),
                "sha256": hashlib.sha256(body).hexdigest(),
                "matching_lines": declarations[:250],
                "matching_line_count": len(declarations),
            })
    return {
        "archive_root": expected_root,
        "archive_members": regular_files,
        "unpacked_file_bytes": total_size,
        "metadata_files": metadata,
    }


def scan_task(task: dict, archive_dir: Path, result_dir: Path) -> dict:
    task_id = task["task_id"]
    archive = archive_dir / f"{task_id}.tar.gz"
    result_path = result_dir / f"{task_id}.json"
    if result_path.exists():
        raise FileExistsError(result_path)
    started = time.monotonic()
    cpu_started = time.process_time()
    downloaded = 0
    try:
        parsed = urlparse(task["archive_url"])
        if parsed.scheme != "https" or parsed.hostname != "codeload.github.com":
            raise ValueError("archive URL is outside the pinned codeload.github.com host")
        if archive.exists():
            raise FileExistsError(archive)
        archive_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=archive.name + ".", suffix=".part", dir=archive_dir)
        tmp = Path(tmp_name)
        h = hashlib.sha256()
        try:
            with os.fdopen(fd, "wb") as out, requests.get(task["archive_url"], stream=True, timeout=(15, 90)) as response:
                response.raise_for_status()
                final = urlparse(response.url)
                if final.scheme != "https" or final.hostname not in {"codeload.github.com", "github.com"}:
                    raise ValueError(f"unexpected redirect target {final.hostname}")
                for block in response.iter_content(1024**2):
                    if not block:
                        continue
                    downloaded += len(block)
                    if downloaded > MAX_DOWNLOAD:
                        raise ValueError("archive download exceeds 512 MiB safety ceiling")
                    h.update(block)
                    out.write(block)
                out.flush()
                os.fsync(out.fileno())
            archive_sha = h.hexdigest()
            os.link(tmp, archive)
        finally:
            tmp.unlink(missing_ok=True)
        archive_facts = inspect_archive(archive, task)
        result = {
            "status": "archive-and-metadata-verified; no repository code or tests executed",
            "task_id": task_id,
            "repo": task["repo"],
            "base_commit": task["base_commit"],
            "manifest_row_sha256": task["source_row_sha256"],
            "archive_sha256": archive_sha,
            "archive_bytes": downloaded,
            "official_test_command": task["test_command"],
            "f2p_count": len(task["fail_to_pass"]),
            "p2p_count": len(task["pass_to_pass"]),
            **archive_facts,
            "wall_seconds": round(time.monotonic() - started, 4),
            "process_cpu_seconds": round(time.process_time() - cpu_started, 4),
        }
    except Exception as error:
        result = {
            "status": "static-stage-error; not a task or environment qualification result",
            "task_id": task_id,
            "repo": task["repo"],
            "base_commit": task["base_commit"],
            "error": f"{type(error).__name__}: {error}"[:600],
            "partial_download_bytes": downloaded,
            "wall_seconds": round(time.monotonic() - started, 4),
            "process_cpu_seconds": round(time.process_time() - cpu_started, 4),
        }
    atomic_json(result_path, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if manifest.get("status", "").split(";")[0] != "candidate-shard-only":
        raise ValueError("expected a candidate-only manifest")
    if len({task["task_id"] for task in manifest["tasks"]}) != manifest["task_count"]:
        raise ValueError("manifest task IDs are not unique")
    if len({task["repo"] for task in manifest["tasks"]}) != manifest["repository_count"]:
        raise ValueError("manifest repositories are not unique")
    args.output.mkdir(parents=True, exist_ok=False)
    archive_dir = args.output / "archives"
    result_dir = args.output / "tasks"
    result_dir.mkdir()
    started = time.monotonic()
    cpu_started = time.process_time()
    print(json.dumps({"stage": "static-start", "tasks": len(manifest["tasks"]),
                      "python": sys.version, "platform": platform.platform(),
                      "bwrap_available": bool(shutil.which("bwrap"))}), flush=True)
    results = []
    for i, task in enumerate(manifest["tasks"], 1):
        result = scan_task(task, archive_dir, result_dir)
        results.append(result)
        print(json.dumps({"stage": "static-task", "index": i, "total": len(manifest["tasks"]),
                          "task": task["task_id"], "status": result["status"],
                          "bytes": result.get("archive_bytes", 0),
                          "seconds": result["wall_seconds"]}, ensure_ascii=False), flush=True)
    summary = {
        "status": "static archive/dependency-declaration stage only; no CPU test qualification performed",
        "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
        "tasks": len(results),
        "archives_verified": sum(r["status"].startswith("archive-and-metadata-verified") for r in results),
        "static_errors": sum(not r["status"].startswith("archive-and-metadata-verified") for r in results),
        "wall_seconds": round(time.monotonic() - started, 4),
        "process_cpu_seconds": round(time.process_time() - cpu_started, 4),
        "tasks_per_hour": round(len(results) / max(time.monotonic() - started, 1) * 3600, 3),
        "tasks_detail": [{k: r.get(k) for k in ("task_id", "repo", "status", "archive_bytes", "archive_sha256", "wall_seconds", "process_cpu_seconds", "error")} for r in results],
    }
    atomic_json(args.output / "summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
