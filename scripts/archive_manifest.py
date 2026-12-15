"""Create a read-only inventory of the local SWE-MILE project archive.

The full inventory includes ignored experiment outputs and temporary transfer
files. The public summary omits the temporary directory and Python bytecode.
Neither manifest contains file contents. Output files are created exclusively
so an existing archive record is never silently replaced.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FULL = ROOT / "artifacts" / "archive-inventory-20261215-v2.json"
DEFAULT_SUMMARY = ROOT / "results" / "archive-manifest-20261215-v2.json"
SKIP_DIRS = {".git"}
RUNS = "full01 full02 guided01 noback01 noback02 pilot01 scale-full scale-zero".split()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            digest.update(block)
    return digest.hexdigest()


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def cloud_verified_paths() -> dict[str, str]:
    manifest = ROOT / "results/next-pool/cloud-cpu1-recovered-20261215T2013/recovery-manifest.json"
    if not manifest.is_file():
        return {}
    result = {}
    for item in load_json(manifest).get("files", []):
        local_path = item.get("local_path")
        digest = item.get("sha256")
        if local_path and digest:
            result[Path(local_path).as_posix()] = digest
    return result


def pinned_model_hashes() -> dict[str, str]:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from model import CHECKSUMS  # type: ignore
        return dict(CHECKSUMS)
    except Exception:
        return {}


def model_source_reference() -> dict:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from model import CHECKSUMS, REV  # type: ignore
    except Exception:
        return {"status": "project_model_reference_unavailable"}
    inventory = ROOT / "artifacts/cloud-recovery-20261215/mile-files-v1.json"
    remote = {}
    if inventory.is_file():
        for row in load_json(inventory).get("records", []):
            if row[0].startswith("models/Qwen3.5-4B/"):
                remote[Path(row[0]).name] = {"bytes": row[1], "sha256": row[2]}
    small_files = []
    for name, expected in sorted(CHECKSUMS.items()):
        if name.endswith(".safetensors"):
            continue
        local = ROOT / "models/Qwen3.5-4B" / name
        actual = sha256_file(local) if local.is_file() else None
        small_files.append({
            "path": f"models/Qwen3.5-4B/{name}",
            "expected_bytes": remote.get(name, {}).get("bytes"),
            "expected_sha256": expected,
            "local_bytes": local.stat().st_size if local.is_file() else None,
            "local_sha256": actual,
            "status": "pinned_sha256_match" if actual == expected else "missing_or_sha256_mismatch",
        })
    weights = []
    for name in sorted(k for k in CHECKSUMS if k.endswith(".safetensors")):
        local = ROOT / "models/Qwen3.5-4B" / name
        source = remote.get(name, {})
        weights.append({
            "path": f"models/Qwen3.5-4B/{name}",
            "expected_bytes": source.get("bytes"),
            "expected_sha256": CHECKSUMS[name],
            "local_bytes": local.stat().st_size if local.is_file() else None,
            "status": "locally_present_hash_not_rechecked" if local.is_file() else "not_downloaded_user_selected_redownload",
        })
    return {
        "model_id": "Qwen/Qwen3.5-4B",
        "variant": "Qwen3.5-4B checkpoint pinned by this project; not Qwen3.5-4B-Base",
        "huggingface_revision": REV,
        "revision_basis": "Pinned in scripts/model.py. Cloud shard inventory matched the pinned SHA256 values before the transfer was stopped.",
        "small_files": small_files,
        "weights": weights,
    }


def model_transfer_status() -> dict:
    stop_record = ROOT / "artifacts/cloud-recovery-20261215/model-transfer-stop.json"
    dirs = [
        ROOT / "tmp/model-parts-20261215",
        ROOT / "tmp/model-chunks-1215",
        ROOT / "tmp/model-recovery-20261215",
    ]
    retained = []
    for directory in dirs:
        if not directory.exists():
            continue
        rows = [path for path in directory.rglob("*") if path.is_file()]
        retained.append({
            "path": directory.relative_to(ROOT).as_posix(),
            "files": len(rows),
            "bytes": sum(path.stat().st_size for path in rows),
            "status": "retained_locally_not_rehashed",
        })
    record = load_json(stop_record) if stop_record.is_file() else None
    return {
        "status": "stopped_before_assembly_and_full_weight_download" if record else "stop_record_missing",
        "stop_record": stop_record.relative_to(ROOT).as_posix() if stop_record.is_file() else None,
        "stop_details": record,
        "retained_chunk_directories": retained,
        "assembled_weight_shards_present": any(
            (ROOT / "models/Qwen3.5-4B" / name).is_file()
            for name in ("model.safetensors-00001-of-00002.safetensors", "model.safetensors-00002-of-00002.safetensors")
        ),
    }


def transfer_chunk_records() -> dict[str, str]:
    """Return only already-recorded hashes. Never read chunk contents."""
    known: dict[str, str] = {}
    recovery_root = ROOT / "tmp/model-parts-20261215"
    for log in sorted((ROOT / "artifacts/cloud-recovery-20261215").glob("transfers-*.jsonl")):
        try:
            for line in log.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if "block" in row and "sha256" in row:
                    known[Path(row["block"]).as_posix()] = row["sha256"]
        except (OSError, json.JSONDecodeError):
            continue
    prefix_file = ROOT / "artifacts/cloud-recovery-20261215/prefixes.json"
    if prefix_file.is_file():
        try:
            for row in load_json(prefix_file):
                if row.get("path") and row.get("sha256"):
                    known[Path(row["path"]).as_posix()] = row["sha256"]
        except (OSError, json.JSONDecodeError):
            pass
    return known


def is_model_transfer_chunk(relative: str) -> bool:
    path = Path(relative)
    return (
        relative.startswith(("tmp/model-parts-20261215/", "tmp/model-chunks-1215/", "tmp/model-recovery-20261215/"))
        and path.name not in {"model.safetensors.index.json"}
    )


def inventory_workspace() -> list[dict]:
    expected_cloud = cloud_verified_paths()
    expected_model = pinned_model_hashes()
    logged_chunk_hashes = transfer_chunk_records()
    records: list[dict] = []
    for directory, dirs, files in os.walk(ROOT, topdown=True, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        base = Path(directory)
        for name in sorted(files):
            path = base / name
            relative = path.relative_to(ROOT).as_posix()
            try:
                before = path.lstat()
                if path.is_symlink():
                    target = os.readlink(path)
                    target_bytes = target.encode("utf-8", errors="surrogatepass")
                    record = {
                        "path": relative,
                        "kind": "symlink",
                        "bytes": len(target_bytes),
                        "sha256": hashlib.sha256(target_bytes).hexdigest(),
                        "link_target": target,
                        "status": "symlink_target_recorded",
                    }
                elif path.is_file():
                    if is_model_transfer_chunk(relative):
                        after = before
                        digest = logged_chunk_hashes.get(relative)
                        status = "logged_sha256_not_recomputed_model_transfer_chunk" if digest else "retained_unverified_model_transfer_chunk"
                    elif relative.startswith("models/") and ".safetensors" in name and not name.endswith(".index.json"):
                        after, digest, status = before, None, "locally_present_hash_not_rechecked"
                    else:
                        digest = sha256_file(path)
                        after = path.stat()
                        stable = before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns
                        status = "local_sha256_recorded" if stable else "changed_during_hash"
                        if relative.endswith((".incomplete", ".part", ".downloading")):
                            status = "partial_file_sha256_recorded" if stable else "partial_file_changed_during_hash"
                        if relative in expected_cloud:
                            status = "cloud_sha256_match" if digest == expected_cloud[relative] and stable else "cloud_sha256_mismatch_or_unstable"
                        if path.name in expected_model and relative.startswith("models/"):
                            status = "pinned_model_sha256_match" if digest == expected_model[path.name] and stable else "pinned_model_hash_mismatch_or_unstable"
                        if path.suffix.lower() == ".json" and after.st_size == 0:
                            status = "present_empty_json_preserved"
                    record = {
                        "path": relative,
                        "kind": "file",
                        "bytes": after.st_size,
                        "sha256": digest,
                        "status": status,
                    }
                else:
                    continue
                records.append(record)
            except OSError as exc:
                records.append({
                    "path": relative,
                    "kind": "file",
                    "bytes": None,
                    "sha256": None,
                    "status": "read_error",
                    "error": f"{type(exc).__name__}: {exc}",
                })
    return sorted(records, key=lambda item: item["path"])


def inventory_external_cache() -> dict:
    inventory_path = ROOT / "tmp/wsl-cache-inventory.json"
    if not inventory_path.is_file():
        return {"status": "inventory_missing", "inventory_path": "tmp/wsl-cache-inventory.json"}
    inventory = load_json(inventory_path)
    entries = inventory.get("entries", [])
    external_files = []
    for entry in entries:
        relative = entry.get("relative_path", "")
        item = {
            "path": "${HOME}/.local/share/swe-mile-next/" + relative,
            "bytes": entry.get("bytes", 0),
            "sha256": entry.get("sha256"),
            "kind": entry.get("kind"),
            "status": "from_saved_inventory" if entry.get("kind") == "file" else "symlink_target_recorded",
        }
        if entry.get("kind") == "symlink":
            item["link_target"] = entry.get("target")
        external_files.append(item)
    return {
        "status": "from_saved_inventory",
        "path": inventory.get("absolute_path"),
        "files": inventory.get("files"),
        "symlinks": inventory.get("symlinks"),
        "bytes": inventory.get("bytes"),
        "inventory_file": "tmp/wsl-cache-inventory.json",
        "inventory_bytes": inventory_path.stat().st_size,
        "inventory_sha256": sha256_file(inventory_path),
        "inventory_created_at": inventory.get("created_at"),
        "external_files": external_files,
    }


def verify_venv(rows: list) -> dict:
    """Read the virtualenv without extracting it or following its links."""
    archive = ROOT / "artifacts/cloud-recovery-20261215/venv.tar.gz"
    expected = {name: (size, sha, target) for name, size, sha, target in rows if name.startswith("venv/")}
    seen = set()
    links = 0
    if not archive.is_file():
        return {"status": "missing"}
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if member.isdir():
                continue
            name = member.name
            if name not in expected or name in seen:
                raise ValueError(f"Unexpected or duplicate virtualenv entry {name}")
            size, digest, target = expected[name]
            if target is not None:
                if not member.issym() or member.linkname != target:
                    raise ValueError(f"Link mismatch {name}")
                links += 1
            else:
                if not member.isfile() or member.size != size:
                    raise ValueError(f"Type or size mismatch {name}")
                h = hashlib.sha256()
                with tar.extractfile(member) as stream:
                    for chunk in iter(lambda: stream.read(2**20), b""):
                        h.update(chunk)
                if h.hexdigest() != digest:
                    raise ValueError(f"Digest mismatch {name}")
            seen.add(name)
    return {
        "status": "verified" if seen == set(expected) and len(seen) == 8394 and links == 4 else "incomplete",
        "archive": archive.relative_to(ROOT).as_posix(), "bytes": archive.stat().st_size,
        "sha256": sha256_file(archive), "files": len(seen) - links, "symlinks": links,
    }


def verify_cloud_maps() -> dict:
    recovery = ROOT / "results/next-pool/cloud-cpu1-recovered-20261215T2013/recovery-manifest.json"
    recovery_status = {"status": "missing", "files": 0, "verified": 0, "mismatches": []}
    if recovery.is_file():
        data = load_json(recovery)
        mismatches = []
        verified = 0
        for item in data.get("files", []):
            path = ROOT / item.get("local_path", "")
            if not path.is_file():
                mismatches.append({"remote_path": item.get("remote_path"), "issue": "local_file_missing"})
                continue
            actual = sha256_file(path)
            if path.stat().st_size != item.get("bytes") or actual != item.get("sha256"):
                mismatches.append({"remote_path": item.get("remote_path"), "issue": "size_or_sha256_mismatch"})
            else:
                verified += 1
        recovery_status = {
            "status": "all_remote_sha256_matched" if not mismatches else "mismatch",
            "files": len(data.get("files", [])),
            "verified": verified,
            "newly_recovered": data.get("newly_recovered_count"),
            "already_local_identical": data.get("already_local_content_matched_count"),
            "mismatches": mismatches,
            "manifest_path": recovery.relative_to(ROOT).as_posix(),
            "manifest_sha256": sha256_file(recovery),
        }

    source_inventory = ROOT / "artifacts/cloud-recovery-20261215/mile-files-v1.json"
    source_map = ROOT / "artifacts/cloud-recovery-20261215/mile-map.json"
    project_status = {"status": "inventory_or_map_missing"}
    if source_inventory.is_file() and source_map.is_file():
        remote = load_json(source_inventory)
        remote_records = {row[0]: (row[1], row[2]) for row in remote.get("records", [])}
        mapping = load_json(source_map)
        mismatches = []
        verified = 0
        for remote_path, (local_path, _status) in mapping.items():
            expected = remote_records.get(remote_path)
            local = ROOT / local_path
            if expected is None or not local.is_file():
                mismatches.append({"remote_path": remote_path, "issue": "missing_manifest_record_or_local_file"})
                continue
            size, digest = expected
            if local.stat().st_size != size or sha256_file(local) != digest:
                mismatches.append({"remote_path": remote_path, "issue": "size_or_sha256_mismatch"})
            else:
                verified += 1
        prefix_counts = {}
        for row in remote.get("records", []):
            prefix = row[0].split("/", 1)[0]
            prefix_counts[prefix] = prefix_counts.get(prefix, 0) + 1
        project_status = {
            "status": "all_mapped_remote_sha256_matched" if not mismatches else "mismatch",
            "remote_inventory_files": len(remote.get("records", [])),
            "remote_inventory_sha256": sha256_file(source_inventory),
            "mapped_files": len(mapping),
            "verified_mapped_files": verified,
            "map_status_counts": {k: sum(1 for v in mapping.values() if v[1] == k) for k in sorted({v[1] for v in mapping.values()})},
            "remote_prefix_counts": prefix_counts,
            "remote_venv": verify_venv(remote["records"]),
            "mismatches": mismatches,
            "map_sha256": sha256_file(source_map),
        }
    return {"screening_recovery": recovery_status, "project_recovery": project_status}


def validate_json_files() -> dict:
    roots = [ROOT / name for name in ("configs", "results", "runs", "logs")]
    files = sorted({path for root in roots if root.exists() for path in root.rglob("*.json") if path.is_file()})
    valid, empty, errors = [], [], []
    for path in files:
        relative = path.relative_to(ROOT).as_posix()
        if path.stat().st_size == 0:
            empty.append(relative)
            continue
        try:
            load_json(path)
            valid.append(relative)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"path": relative, "error": f"{type(exc).__name__}: {exc}"})
    return {"checked": len(files), "valid": len(valid), "empty_preserved": empty, "parse_errors": errors}


def run_local_checks() -> dict:
    checks = {}
    commands = {
        "offline_checkpoint_verification": [sys.executable, "scripts/checkpoints.py", "--offline", *RUNS],
        "pinned_model_metadata_check": [sys.executable, "scripts/model.py", "--metadata-only", "--check"],
    }
    for name, command in commands.items():
        result = subprocess.run([command[0], "-B", *command[1:]], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        checks[name] = {
            "command": " ".join(command[1:]),
            "exit_code": result.returncode,
            "status": "passed" if result.returncode == 0 else "failed",
            "output_lines": len(lines),
            "last_output": lines[-5:],
            "stderr": result.stderr[-2000:] if result.returncode else "",
        }
    return checks


def write_exclusive(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def check_screening() -> dict:
    """Cross-check the frozen task lists and the existing records without running tests."""
    ids = set()
    stats = {}
    source = sha256_file(ROOT / "data/raw/train-00000-of-00001.parquet")
    for key, planned, done, passed in (("a", 73, 73, 14), ("b", 227, 137, 4)):
        plan = load_json(ROOT / f"results/next-pool/{key}-plan.json")
        selected = set(plan["tasks"])
        folder = ROOT / "data/next" / key
        first = {p.stem for p in (folder / "first").glob("*.json")}
        recheck = {p.stem for p in (folder / "recheck").glob("*.json")}
        eligible = {t for t in first if load_json(folder / "first" / (t + ".json"))["eligible"]}
        if (len(selected) != planned or len(plan["tasks"]) != planned or selected & ids
                or not first <= selected or len(first) != done or recheck != eligible or len(recheck) != passed
                or plan["selection"] != sha256_file(ROOT / f"configs/next-{key}.json")
                or plan["source"] != source):
            raise ValueError(f"Unexpected {key} screening state")
        ids.update(selected)
        stats[key] = dict(planned=planned, first=done, rechecked=len(recheck), remaining=planned-done)
    snapshot = load_json(ROOT / "results/next-pool/b-stop-snapshot-20261215.json")
    if not recheck == set(snapshot["strict_task_ids"]) == {r["task"] for r in snapshot["strict_evidence"]}:
        raise ValueError("B strict task ID mismatch")
    for row in snapshot["strict_evidence"]:
        task = row["task"]
        for stage in ("first", "recheck"):
            path = folder / stage / (task + ".json")
            if not load_json(path)["eligible"] or sha256_file(path) != row[stage + "_record_sha256"]:
                raise ValueError(f"Mismatch in {stage} evidence for {task}")
        if sha256_file(ROOT / "data/archives" / (task + ".tar.gz")) != row["archive_sha256"]:
            raise ValueError(f"Archive mismatch for {task}")
    return stats


def check_frozen_files(files: list) -> int:
    prior = ROOT / "artifacts/archive-inventory-20261215.json"
    if sha256_file(prior) != "4aa3591fcb3fa5ef59866ba107c7ec138c6713d2524ccf4ba4f706e26ce54a48":
        raise ValueError("Original local inventory mismatch")
    current = {row["path"]: row["sha256"] for row in files}
    frozen = [row for row in load_json(prior)["files"]
              if row["path"].startswith(("configs/", "results/", "data/", "logs/", "runs/", "artifacts/", "models/"))]
    for row in frozen:
        if current.get(row["path"]) != row["sha256"]:
            raise ValueError(f"Missing or changed evidence: {row['path']}")
    return len(frozen)


def verify_saved(full_path: Path, summary_path: Path, check_cache: bool) -> None:
    """Verify a local snapshot without importing a model, downloading files or reading weight blocks."""
    summary = load_json(summary_path)
    if sha256_file(full_path) != summary["full_local_inventory"]["sha256"]:
        raise ValueError("Local inventory digest differs from portable index")
    full = load_json(full_path)
    if full["status"] != "passed" or summary["workspace_file_records"] != portable_files(full["files"]):
        raise ValueError("Archive validation failed or portable index inconsistent")
    count = 0
    for row in full["files"]:
        rel = row["path"]
        if rel.startswith(("tmp/", ".pytest_cache/")) or "__pycache__" in Path(rel).parts:
            continue
        if rel.startswith("models/") and rel.endswith(".safetensors"):
            continue
        path = ROOT / rel
        if not path.resolve().is_relative_to(ROOT) or path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing or unexpected path: {rel}")
        if path.stat().st_size != row["bytes"] or sha256_file(path) != row["sha256"]:
            raise ValueError(f"Size or SHA256 mismatch: {rel}")
        count += 1
    cache_count = 0
    if check_cache:
        base = Path.home() / ".local/share/swe-mile-next"
        rows = full["external_wsl_cache"]["external_files"]
        if len(rows) != 25420:
            raise ValueError("Incomplete WSL cache inventory")
        for row in rows:
            path = base / row["path"].removeprefix("${HOME}/.local/share/swe-mile-next/")
            if (not path.resolve().is_relative_to(base) or path.is_symlink()
                    or path.stat().st_size != row["bytes"] or sha256_file(path) != row["sha256"]):
                raise ValueError(f"WSL cache mismatch: {path}")
            cache_count += 1
    print(json.dumps(dict(verified=count, wsl_cache_verified=cache_count, screening=check_screening())))


def portable_files(files: list) -> list:
    return [row for row in files if not row["path"].startswith(("tmp/", ".venv", ".pytest_cache/", ".ruff_cache/"))
            and "__pycache__" not in Path(row["path"]).parts and not row["path"].endswith(".pyc")]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-output", type=Path, default=DEFAULT_FULL)
    parser.add_argument("--summary-output", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--verify", action="store_true", help="Read and verify the saved local snapshot")
    parser.add_argument("--check-cache", action="store_true", help="With --verify in WSL, also hash the dependency cache")
    args = parser.parse_args()
    full_path = args.full_output if args.full_output.is_absolute() else ROOT / args.full_output
    summary_path = args.summary_output if args.summary_output.is_absolute() else ROOT / args.summary_output
    if args.verify:
        verify_saved(full_path, summary_path, args.check_cache)
        return 0
    if args.check_cache:
        parser.error("--check-cache requires --verify")
    if full_path.resolve() == summary_path.resolve():
        parser.error("full and summary manifests need distinct paths")
    if full_path.exists() or summary_path.exists():
        parser.error("refusing to overwrite an existing archive manifest")

    created = utc_now()
    files = inventory_workspace()
    external_cache = inventory_external_cache()
    cloud = verify_cloud_maps()
    json_validation = validate_json_files()
    local_checks = run_local_checks()
    model_reference = model_source_reference()
    transfer_status = model_transfer_status()
    screening = check_screening()
    frozen = check_frozen_files(files)
    project = cloud["project_recovery"]
    passed = (all(v["status"] == "passed" for v in local_checks.values())
              and local_checks["offline_checkpoint_verification"]["output_lines"] == 98
              and local_checks["pinned_model_metadata_check"]["output_lines"] == 5
              and not json_validation["parse_errors"]
              and json_validation["empty_preserved"] == ["logs/first-grade-v2.json"]
              and cloud["screening_recovery"]["verified"] == cloud["screening_recovery"]["files"] == 26
              and project.get("verified_mapped_files") == project.get("mapped_files") == 513
              and project["remote_venv"]["status"] == "verified"
              and external_cache.get("files") == len(external_cache.get("external_files", [])) == 25420
              and transfer_status["stop_details"] is not None
              and not any(any(s in r["status"] for s in ("read_error", "changed_during_hash", "mismatch")) for r in files))
    full = {
        "schema_version": 2,
        "status": "passed" if passed else "failed",
        "screening_checks": screening,
        "frozen_files_matched_prior_snapshot": frozen,
        "created_at_utc": created,
        "workspace_root": str(ROOT),
        "scope": "All regular files and symlinks under the workspace, excluding Git metadata, plus the separately inventoried WSL cache.",
        "files": files,
        "external_wsl_cache": external_cache,
        "cloud_recovery_checks": cloud,
        "json_validation": json_validation,
        "local_recovery_checks": local_checks,
        "base_model_reference": model_reference,
        "base_model_transfer_status": transfer_status,
    }
    write_exclusive(full_path, full)
    full_digest = sha256_file(full_path)

    summary_files = portable_files(files)
    public_cache = {key: value for key, value in external_cache.items() if key != "external_files"}
    if public_cache.get("path"):
        public_cache["path"] = "${HOME}/.local/share/swe-mile-next"
    summary = {
        "schema_version": 2,
        "status": full["status"],
        "screening_checks": screening,
        "frozen_files_matched_prior_snapshot": frozen,
        "created_at_utc": created,
        "purpose": "Portable integrity index for the archived SWE-MILE project. File contents for weights, data, checkpoints, caches, and temporary files are not embedded.",
        "full_local_inventory": {
            "path": full_path.relative_to(ROOT).as_posix() if full_path.is_relative_to(ROOT) else str(full_path),
            "bytes": full_path.stat().st_size,
            "sha256": full_digest,
            "includes_temporary_and_ignored_files": True,
        },
        "workspace_file_records": summary_files,
        "external_wsl_cache": public_cache,
        "cloud_recovery_checks": cloud,
        "json_validation": json_validation,
        "local_recovery_checks": local_checks,
        "base_model_reference": model_reference,
        "base_model_transfer_status": transfer_status,
        "git_policy": {
            "large_model_weights": "metadata only, full base weight shards deferred by user",
            "LoRA_and_optimizer_checkpoints": "metadata only; remain local under artifacts/",
            "virtual_environments_and_caches": "not committed; WSL dependency cache is indexed separately",
            "temporary_transfer_parts": "not committed; paths, sizes, hashes, and statuses are in the full local inventory",
        },
    }
    write_exclusive(summary_path, summary)
    print(json.dumps({
        "full_manifest": str(full_path.relative_to(ROOT)) if full_path.is_relative_to(ROOT) else str(full_path),
        "full_manifest_sha256": full_digest,
        "summary_manifest": str(summary_path.relative_to(ROOT)) if summary_path.is_relative_to(ROOT) else str(summary_path),
        "workspace_file_count": len(files),
        "summary_file_count": len(summary_files),
        "cloud_screening_files_verified": cloud["screening_recovery"].get("verified"),
        "cloud_project_files_verified": cloud["project_recovery"].get("verified_mapped_files"),
        "json_checked": json_validation["checked"],
        "local_checks": {k: v["status"] for k, v in local_checks.items()},
    }, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
