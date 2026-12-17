"""Fingerprint only the read-only trees used in training. Temporary sandboxes are ignored."""
import hashlib
import os
from pathlib import Path
import platform

from next_dep_repair import installed_packages
from pool_local import ROOT, OUT, OLD, read, sha256
from pool_proof import BASE


def tree(path):
    digest = hashlib.sha256()
    count = 0
    for folder, dirs, files in os.walk(path):
        dirs.sort()
        for name in sorted(files):
            p = Path(folder)/name
            rel = p.relative_to(path).as_posix()
            digest.update((rel+"\0"+sha256(p)+"\n").encode())
            count += 1
        if any((Path(folder)/name).is_symlink() for name in dirs):
            raise ValueError("Symlinked dependency directory")
    if not count:
        raise ValueError(f"Missing tree: {path}")
    return dict(files=count, sha256=digest.hexdigest())


def dependencies(name):
    if name == BASE:
        return OLD/"b-dependencies.json"
    if name.startswith(BASE+"-repair-"):
        return OLD/"dependency-repair"/(name[len(BASE+"-repair-"):]+"-environment.json")
    return OUT/"env"/(name+".json")


def fingerprint(name):
    base = Path.home()/".local/share"/name
    versions = dependencies(name)
    obj = read(versions)
    if installed_packages(base/"deps") != obj.get("packages", obj):
        raise ValueError("Package drift: "+name)
    locks = {}
    key = name
    while key != BASE and not key.startswith(BASE+"-repair-"):
        path = OUT/"env"/(key+"-wheels.json")
        record = read(path)
        locks[path.relative_to(ROOT).as_posix()] = sha256(path)
        key = record["parent"]
        assert sha256(dependencies(key)) == record["parent_sha256"]
        for wheel, expected in record["wheels"].items():
            if sha256(ROOT/"artifacts/pool-local/wheels"/wheel) != expected:
                raise RuntimeError("Wheel drift: "+wheel)
    return dict(packages=versions.relative_to(ROOT).as_posix(), packages_sha256=sha256(versions),
                wheel_locks=locks, python=platform.python_version(), machine=platform.machine(),
                interpreter=sha256(Path("/usr/bin/python3")), bwrap=sha256(base/"usr/bin/bwrap"),
                deps=tree(base/"deps"))
