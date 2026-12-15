"""Inventory the local WSL experiment caches, without following symbolic links."""
import argparse
import hashlib
import json
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASE = Path.home() / ".local/share"
OUT = ROOT / "artifacts/wsl-caches-20261215.json"
NAMES = ("swe-mile-lab", "swe-mile-next", "swe-mile-scale", "swe-mile-next-repair-bedevere",
         "swe-mile-next-repair-cogent", "swe-mile-next-repair-compat",
         "swe-mile-next-repair-qiskit-coloredlogs", "swe-mile-next-repair-qiskit-complete")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            h.update(block)
    return h.hexdigest()


def fail(error):
    raise error


def inventory(name):
    root = BASE / name
    if root.is_symlink() or not root.is_dir():
        raise ValueError(root)
    rows = []
    for folder, dirs, files in os.walk(root, onerror=fail, followlinks=False):
        dirs.sort()
        paths = [Path(folder) / p for p in sorted(files)]
        paths.extend(p for d in dirs if (p := Path(folder) / d).is_symlink())
        for path in paths:
            before = path.lstat()
            target = os.readlink(path) if path.is_symlink() else None
            if target is None and not path.is_file():
                raise ValueError(path)
            sha = digest(path) if target is None else hashlib.sha256(os.fsencode(target)).hexdigest()
            after = path.lstat()
            if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError(f"Changed during inventory: {path}")
            rows.append([path.relative_to(root).as_posix(), before.st_size, sha, target])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    if args.output.exists() and not args.verify:
        parser.error("refusing to replace existing cache inventory")
    result = {"base": "${HOME}/.local/share", "columns": ["path", "bytes", "sha256", "symlink_target"],
              "directories": {}}
    for name in NAMES:
        rows = inventory(name)
        print(name, len(rows), sum(row[1] for row in rows), "links", sum(row[3] is not None for row in rows), flush=True)
        result["directories"][name] = rows
    previous = json.loads((ROOT / "tmp/wsl-cache-inventory.json").read_text(encoding="utf8"))
    records = [[row["relative_path"], row["bytes"], row["sha256"], row.get("target")]
               for row in previous["entries"]]
    if sorted(records) != sorted(result["directories"]["swe-mile-next"]):
        raise ValueError("The next cache differs from its original snapshot")
    if args.verify:
        if result != json.loads(args.output.read_text(encoding="utf8")):
            raise ValueError("WSL cache mismatch")
    else:
        with args.output.open("x", encoding="utf8") as stream:
            json.dump(result, stream, ensure_ascii=False, separators=(",", ":"))
            stream.write("\n")
    print("SHA256", digest(args.output))


if __name__ == "__main__":
    main()
