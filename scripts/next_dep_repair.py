"""Requalify environment-only candidates in immutable, separately locked envs.

The original next-a/next-b qualification files and shared test-dependency tree are
read-only inputs here. A repaired candidate is recorded under a new label and only
counts as trainable after two repeated, stable F2P/P2P fail-pass-fail checks.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import zipfile
from email.parser import BytesParser

from aggregate import read_csv
from audit import ROOT, dump, read
from checkpoints import sha256
from compare import write_csv
from mile.sandbox import ARCHIVES, CACHE, qualify
from mile.upstream import metadata
from scale_manifest import verify
from scale_plan import lock_json


# Every version is found verbatim in a test/development requirements file inside
# the task's exact pinned source archive. Chardet versions are kept in separate
# groups because otherwise-identical projects pin incompatible versions.
GROUPS = {
    "compat": {
        "tasks": ["qiskit-community__ecosystem-159", "rigetticomputing__pyquil-383"],
        "packages": [
            {"spec": "tinydb==4.5.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "tinydb==4.5.1"},
            {"spec": "antlr4-python3-runtime==4.7", "task": "rigetticomputing__pyquil-383",
             "file": "requirements.txt", "line": "antlr4-python3-runtime==4.7; python_version >= '3'"},
            {"spec": "chardet==3.0.4", "task": "rigetticomputing__pyquil-383",
             "file": "requirements.txt", "line": "chardet==3.0.4"},
        ],
    },
    "cogent": {
        "tasks": ["cogent3__cogent3-1514"],
        "packages": [
            {"spec": "chardet==5.1.0", "task": "cogent3__cogent3-1514",
             "file": "requirements.txt", "line": "chardet==5.1.0"},
        ],
    },
    "qiskit-coloredlogs": {
        "tasks": ["qiskit-community__ecosystem-159"],
        "packages": [
            {"spec": "tinydb==4.5.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "tinydb==4.5.1"},
            {"spec": "coloredlogs==15.0.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "coloredlogs==15.0.1"},
            {"spec": "humanfriendly==10.0", "task": "qiskit-community__ecosystem-159",
             "derived_from": "coloredlogs==15.0.1", "constraint": "humanfriendly>=9.1"},
        ],
    },
    "qiskit-complete": {
        "tasks": ["qiskit-community__ecosystem-159"],
        "base_constraints": [
            "six>=1.8.0", "MarkupSafe>=2.0", "tomli>=1.1.0",
            "idna>=2.5,<4", "certifi>=2017.4.17",
        ],
        "packages": [
            {"spec": "fire==0.4.0", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "fire==0.4.0"},
            {"spec": "tinydb==4.5.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "tinydb==4.5.1"},
            {"spec": "Jinja2==3.0.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "Jinja2==3.0.1"},
            {"spec": "requests==2.26.0", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "requests==2.26.0"},
            {"spec": "coloredlogs==15.0.1", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "coloredlogs==15.0.1"},
            {"spec": "mdformat==0.7.10", "task": "qiskit-community__ecosystem-159",
             "file": "requirements.txt", "line": "mdformat==0.7.10"},
            {"spec": "humanfriendly==10.0", "task": "qiskit-community__ecosystem-159",
             "derived_from": "coloredlogs==15.0.1", "constraint": "humanfriendly>=9.1"},
            {"spec": "termcolor==2.5.0", "task": "qiskit-community__ecosystem-159",
             "derived_from": "fire==0.4.0", "constraint": "termcolor"},
            {"spec": "markdown-it-py==1.1.0", "task": "qiskit-community__ecosystem-159",
             "derived_from": "mdformat==0.7.10", "constraint": "markdown-it-py>=1.0.0b2,<2.0.0"},
            {"spec": "attrs==21.4.0", "task": "qiskit-community__ecosystem-159",
             "derived_from": "markdown-it-py==1.1.0", "constraint": "attrs>=19,<22"},
            {"spec": "charset-normalizer==2.0.12", "task": "qiskit-community__ecosystem-159",
             "derived_from": "requests==2.26.0", "constraint": "charset-normalizer~=2.0.0"},
            {"spec": "urllib3==1.26.20", "task": "qiskit-community__ecosystem-159",
             "derived_from": "requests==2.26.0", "constraint": "urllib3>=1.21.1,<1.27"},
        ],
    },
    "bedevere": {
        "tasks": ["python__bedevere-641"],
        "base_constraints": [
            "attrs>=17.3.0", "idna>=2.0", "urllib3>=1.26.11", "typing-extensions>=4.2",
        ],
        "packages": [
            {"spec": "aiohttp==3.9.5", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "aiohttp==3.9.5"},
            {"spec": "appdirs==1.4.4", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "appdirs==1.4.4"},
            {"spec": "async-timeout==4.0.3", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "async-timeout==4.0.3"},
            {"spec": "cachetools==5.3.3", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "cachetools==5.3.3"},
            {"spec": "chardet==5.2.0", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "chardet==5.2.0"},
            {"spec": "gidgethub==5.3.0", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "gidgethub==5.3.0"},
            {"spec": "multidict==6.0.5", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "multidict==6.0.5"},
            {"spec": "packaging==24.0", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "packaging==24.0"},
            {"spec": "pyparsing==3.1.2", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "pyparsing==3.1.2"},
            {"spec": "six==1.16.0", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "six==1.16.0"},
            {"spec": "uritemplate==4.1.1", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "uritemplate==4.1.1"},
            {"spec": "yarl==1.9.4", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "yarl==1.9.4"},
            {"spec": "sentry-sdk==2.3.1", "task": "python__bedevere-641",
             "file": "requirements.txt", "line": "sentry-sdk==2.3.1"},
            {"spec": "aiosignal==1.4.0", "task": "python__bedevere-641",
             "derived_from": "aiohttp==3.9.5", "constraint": "aiosignal>=1.1.2"},
            {"spec": "frozenlist==1.8.0", "task": "python__bedevere-641",
             "derived_from": "aiosignal==1.4.0", "constraint": "frozenlist>=1.1.0"},
            {"spec": "PyJWT==2.15.1", "task": "python__bedevere-641",
             "derived_from": "gidgethub==5.3.0", "constraint": "PyJWT[crypto]>=2.4.0"},
            {"spec": "cryptography==51.0.1", "task": "python__bedevere-641",
             "derived_from": "PyJWT==2.15.1", "constraint": "cryptography>=3.4.0"},
            {"spec": "cffi==2.1.1", "task": "python__bedevere-641",
             "derived_from": "cryptography==51.0.1", "constraint": "cffi>=2.0.0"},
            {"spec": "pycparser==3.11", "task": "python__bedevere-641",
             "derived_from": "cffi==2.1.1", "constraint": "pycparser"},
        ],
    },
}

BASE = Path.home() / ".local/share/swe-mile-next"
OUT = ROOT / "results/next-pool/dependency-repair"
DATA = ROOT / "data/next/dependency-repair"


def verify_pin(package: dict) -> dict:
    task = package["task"]
    archive = ARCHIVES / f"{task}.tar.gz"
    with tarfile.open(archive, "r:gz") as tf:
        suffix = "/" + package["file"]
        candidates = [m for m in tf.getmembers() if m.isfile() and m.name.endswith(suffix)]
        matches = []
        for member in candidates:
            body = tf.extractfile(member).read()
            if package["line"] in body.decode("utf8", errors="replace").splitlines():
                matches.append((member, body))
        if len(matches) != 1:
            raise RuntimeError(
                f"expected one exact {package['line']} pin in {task} {package['file']}, found {len(matches)}"
            )
        member, body = matches[0]
    return dict(**package, archive_path=member.name, archive_sha256=sha256(archive),
                file_sha256=hashlib.sha256(body).hexdigest())


def verify_derived_pin(package: dict, parent_specs: set[str]) -> dict:
    from packaging.requirements import Requirement
    from packaging.version import Version

    pinned = Requirement(package["spec"])
    constraint = Requirement(package["constraint"])
    if package["derived_from"] not in parent_specs or pinned.name.lower() != constraint.name.lower():
        raise RuntimeError(f"invalid transitive dependency declaration for {package['spec']}")
    exact = [str(spec.version) for spec in pinned.specifier if spec.operator == "==" and "*" not in spec.version]
    if len(exact) != 1 or Version(exact[0]) not in constraint.specifier:
        raise RuntimeError(f"{package['spec']} does not satisfy {package['constraint']}")
    return dict(**package, source_type="pinned-transitive-constraint")


def artifact_prefix(spec: str) -> str:
    name, version = spec.split("==", 1)
    normalize = lambda value: re.sub(r"[-_.]+", "-", value).lower()
    return normalize(name) + "-" + normalize(version) + "-"


def verify_derived_metadata(parent_artifact: Path, package: dict) -> None:
    from packaging.requirements import Requirement
    from packaging.version import Version

    dependency = Requirement(package["constraint"])
    parent = []
    if parent_artifact.suffix == ".whl":
        with zipfile.ZipFile(parent_artifact) as wheel:
            metadata_path = next(name for name in wheel.namelist() if name.endswith(".dist-info/METADATA"))
            metadata = BytesParser().parsebytes(wheel.read(metadata_path))
        parent = [Requirement(value) for value in metadata.get_all("Requires-Dist", [])
                  if Requirement(value).name.lower() == dependency.name.lower()]
    elif parent_artifact.name.endswith(".tar.gz"):
        with tarfile.open(parent_artifact, "r:gz") as source:
            setup_sources = [m for m in source.getmembers() if m.isfile() and m.name.endswith("setup.py")]
            if any(re.search(r"['\"]" + re.escape(dependency.name) + r"['\"]", source.extractfile(m).read().decode("utf8", "replace"), re.I)
                   for m in setup_sources):
                parent = [Requirement(dependency.name)]
    if not parent:
        raise RuntimeError(f"{package['derived_from']} metadata does not require {dependency.name}")
    pin = Requirement(package["spec"])
    version = Version(next(spec.version for spec in pin.specifier if spec.operator == "=="))
    if not any(version in requirement.specifier and version in dependency.specifier for requirement in parent):
        raise RuntimeError(f"{package['spec']} does not satisfy downloaded metadata for {package['derived_from']}")


def env_path(group: str) -> Path:
    if group not in GROUPS:
        raise ValueError(f"unknown dependency repair group {group}")
    return Path.home() / f".local/share/swe-mile-next-repair-{group}"


def qualification_rows() -> dict[str, dict]:
    rows = read_csv(ROOT / "results/next-pool/a-qualification.csv")
    return {r["task"]: r for r in rows}


def verify_candidates(group: str) -> dict:
    selection = GROUPS[group]
    qualifications = qualification_rows()
    task_manifest = {}
    for task in selection["tasks"]:
        row = qualifications[task]
        original = read(ROOT / "data/next/a/first" / f"{task}.json")
        raw = read(ROOT / "data/raw" / f"{task}.json")
        if row["reason"] != "base-execution" or original["eligible"]:
            raise RuntimeError(f"{task} is not an original environment-only exclusion")
        if not any(c.get("rc") == 2 and c.get("missing") for c in original.get("checks", [])):
            raise RuntimeError(f"{task} lacks an explicit missing-dependency diagnosis")
        task_manifest[task] = dict(repo=raw["repo"], original_reason=row["reason"],
            original_first_sha256=sha256(ROOT / "data/next/a/first" / f"{task}.json"),
            archive_sha256=sha256(ARCHIVES / f"{task}.tar.gz"),
            relevant_files=metadata(raw)["relevant_files"])
    parent_specs = {p["spec"] for p in selection["packages"]}
    packages = [verify_derived_pin(p, parent_specs) if "constraint" in p else verify_pin(p)
                for p in selection["packages"]]
    assert all(p["task"] in task_manifest for p in packages)
    from packaging.requirements import Requirement
    from packaging.version import Version
    base = installed_packages(BASE / "deps")
    for requirement in selection.get("base_constraints", []):
        req = Requirement(requirement)
        version = base.get(req.name.lower().replace("_", "-"))
        if version is None or Version(version) not in req.specifier:
            raise RuntimeError(f"base environment does not satisfy {requirement}")
    return dict(group=group, tasks=task_manifest, packages=packages,
                base_constraints=selection.get("base_constraints", []),
                base_dependencies_sha256=sha256(ROOT / "results/next-pool/a-dependencies.json"),
                base_environment=str(BASE), repair_environment=str(env_path(group)))


def installed_packages(path: Path) -> dict[str, str]:
    versions: dict[str, set[str]] = collections.defaultdict(set)
    for dist in importlib.metadata.distributions(path=[str(path)]):
        name = dist.metadata.get("Name")
        if name:
            versions[name.lower().replace("_", "-")].add(dist.version)
    duplicates = {name: sorted(values) for name, values in versions.items() if len(values) > 1}
    if duplicates:
        raise RuntimeError(f"multiple versions installed in {path}: {duplicates}")
    return dict(sorted((name, next(iter(values))) for name, values in versions.items()))


def remove_existing_distributions(path: Path, specs: list[str]) -> None:
    """Remove only files owned by the pinned packages from this new staging copy."""
    from packaging.requirements import Requirement
    names = {Requirement(spec).name.lower().replace("_", "-") for spec in specs}
    dists = list(importlib.metadata.distributions(path=[str(path)]))
    owners: dict[str, set[str]] = collections.defaultdict(set)
    files_by_dist = []
    for dist in dists:
        name = dist.metadata.get("Name", "").lower().replace("_", "-")
        files = list(dist.files or [])
        files_by_dist.append((dist, name, files))
        for file in files:
            owners[str(file)].add(name)
    root = path.resolve()
    for dist, name, files in files_by_dist:
        if name not in names:
            continue
        for file in files:
            target = path.joinpath(*file.parts)
            if target.is_symlink():
                target.unlink()
            elif target.is_file() and owners[str(file)] <= names:
                target.unlink()
            parent = target.parent
            while parent != path and parent != path.parent:
                try:
                    if not parent.resolve().is_relative_to(root):
                        break
                    parent.rmdir()
                except (OSError, FileNotFoundError):
                    break
                parent = parent.parent


def qualification_signature(record: dict) -> tuple:
    """Compare observed tri-state outcomes while ignoring runtime diagnostics."""
    fields = ("phase", "rc", "fixed", "f2p", "stable", "p2p", "missing", "solved", "results")
    checks = tuple(tuple((key, json.dumps(check.get(key), sort_keys=True)) for key in fields)
                   for check in record.get("checks", []))
    return record.get("id"), record.get("commit"), bool(record.get("eligible")), checks


def prepare(group: str) -> dict:
    lock = verify_candidates(group)
    lock_path = OUT / f"{group}-lock.json"
    if lock_path.exists() and read(lock_path) != lock:
        raise RuntimeError("dependency repair lock changed")
    if not lock_path.exists():
        # Persist the exact source/dependency manifest before constructing the
        # parallel environment so its record can bind to a real lock hash.
        lock_json(lock_path, lock)
    target = env_path(group)
    if target.exists():
        if not lock_path.exists():
            raise RuntimeError(f"unlocked repair environment already exists: {target}")
        env_record = read(OUT / f"{group}-environment.json")
        if env_record.get("source_lock_sha256") != sha256(lock_path):
            raise RuntimeError("repair environment is not bound to its source lock")
        if installed_packages(target / "deps") != env_record["packages"]:
            raise RuntimeError("installed dependency environment differs from lock")
        return env_record

    build = target.with_name(target.name + ".building")
    if build.exists():
        raise RuntimeError(f"preserving incomplete build directory for inspection: {build}")
    build.mkdir(parents=True)
    shutil.copytree(BASE / "deps", build / "deps")
    shutil.copytree(BASE / "usr", build / "usr")
    wheels = ROOT / "artifacts/dependency-repair/wheels" / group
    wheels.mkdir(parents=True, exist_ok=True)
    package_hashes = {}
    artifact_paths = {}
    for pkg in lock["packages"]:
        before = set(wheels.iterdir())
        subprocess.run(["python3", "-m", "pip", "download", "--no-deps", "--no-input",
                        "-d", str(wheels), pkg["spec"]],
                       check=True, cwd=ROOT)
        matches = [p for p in wheels.iterdir() if p.is_file() and p not in before]
        if not matches:
            # Re-use only an archive with an exact distribution/version filename.
            matches = [p for p in wheels.iterdir() if p.is_file()
                       if re.sub(r"[-_.]+", "-", p.name).lower().startswith(artifact_prefix(pkg["spec"]))]
        if len(matches) != 1:
            raise RuntimeError(f"wheel resolution is ambiguous for {pkg['spec']}")
        package_hashes[pkg["spec"]] = sha256(matches[0])
        artifact_paths[pkg["spec"]] = matches[0]

    for pkg in lock["packages"]:
        if "constraint" in pkg:
            verify_derived_metadata(artifact_paths[pkg["derived_from"]], pkg)

    specs = [p["spec"] for p in lock["packages"]]
    specs = [p["spec"] for p in lock["packages"]]
    remove_existing_distributions(build / "deps", specs)
    subprocess.run(["python3", "-m", "pip", "install", "--no-deps", "--no-index", "--no-build-isolation",
                    "--no-input", "--find-links", str(wheels), "--target", str(build / "deps"), *specs],
                   check=True, cwd=ROOT)
    packages = installed_packages(build / "deps")
    for spec in specs:
        name, version = spec.split("==", 1)
        if packages.get(name.lower().replace("_", "-")) != version:
            raise RuntimeError(f"installed version mismatch for {spec}")
    record = dict(group=group, packages=packages, added_specs=specs,
                  wheel_sha256=package_hashes, source_lock_sha256=sha256(lock_path))
    target.parent.mkdir(parents=True, exist_ok=True)
    build.replace(target)
    lock_json(OUT / f"{group}-environment.json", record)
    print(group, "prepared", len(packages), "locked packages", flush=True)
    return record


def run(group: str) -> dict:
    expected = verify_candidates(group)
    (DATA / group).mkdir(parents=True, exist_ok=True)
    if CACHE.resolve() != env_path(group).resolve():
        raise RuntimeError(f"run with MILE_CACHE={env_path(group)}")
    if read(OUT / f"{group}-lock.json") != expected:
        raise RuntimeError("repair manifest differs from prepared lock")
    env_record = read(OUT / f"{group}-environment.json")
    if installed_packages(CACHE / "deps") != env_record["packages"]:
        raise RuntimeError("repair environment package versions changed")
    qualifications = qualification_rows()
    results = []
    for task in GROUPS[group]["tasks"]:
        raw = read(ROOT / "data/raw" / f"{task}.json")
        original_path = ROOT / "data/next/a/first" / f"{task}.json"
        repo = raw["repo"]
        records = []
        for repeat in (1, 2):
            dst = DATA / group / f"{task}-repeat-{repeat}.json"
            if dst.exists():
                rec = read(dst)
            else:
                rec = qualify(raw)
                rec["sha256"] = sha256(ARCHIVES / f"{task}.tar.gz")
                rec["relevant_files"] = metadata(raw)["relevant_files"]
                lock_json(dst, rec)
            if rec["eligible"]:
                verify(task, raw, rec)
            records.append(rec)
            print(task, "repeat", repeat, "strict" if rec["eligible"] else "excluded",
                  [c["rc"] for c in rec.get("checks", [])], flush=True)
        stable = qualification_signature(records[0]) == qualification_signature(records[1])
        if records[0]["eligible"] and records[1]["eligible"]:
            seconds = sum(c["duration"] for rec in records for c in rec["checks"]) / 6
            reason = "" if stable and seconds <= 8 else ("unstable-repeats" if not stable else "slow-tests")
        else:
            seconds = None
            reason = "dependency-repair-retest-failed"
        original = read(original_path)
        results.append(dict(task=task, repo=repo, cohort=qualifications[task]["cohort"],
            original_label="base-execution", original_missing_modules=sorted({m for c in original.get("checks", [])
                for m in re.findall(r"ModuleNotFoundError: No module named ['\"]([^'\"]+)", c.get("diagnostic", ""))}),
            repaired_environment=group, strict_repeats=int(all(r["eligible"] for r in records)),
            repeats_stable=int(stable), mean_seconds=seconds,
            eligible_for_candidate_pool=int(not reason), reason=reason,
            first_sha256=sha256(DATA / group / f"{task}-repeat-1.json"),
            second_sha256=sha256(DATA / group / f"{task}-repeat-2.json"),
            archive_sha256=expected["tasks"][task]["archive_sha256"]))
    destination = OUT / f"{group}-qualification.csv"
    if destination.exists():
        raise FileExistsError(destination)
    write_csv(destination, results)
    summary = dict(group=group, tasks=len(results), eligible=sum(r["eligible_for_candidate_pool"] for r in results),
                   repos=len({r["repo"] for r in results if r["eligible_for_candidate_pool"]}),
                   source_lock_sha256=sha256(OUT / f"{group}-lock.json"),
                   environment_lock_sha256=sha256(OUT / f"{group}-environment.json"))
    lock_json(OUT / f"{group}-summary.json", summary)
    print(summary, flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("group", choices=tuple(GROUPS))
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.action == "prepare":
        prepare(args.group)
    else:
        run(args.group)


if __name__ == "__main__":
    main()
