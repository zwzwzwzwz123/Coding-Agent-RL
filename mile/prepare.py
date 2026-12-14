"""Download pinned task sources, use the official dataset contract, and check all tests."""
from __future__ import annotations
import argparse
import concurrent.futures as cf
import hashlib
import json
from pathlib import Path
import subprocess
import time

import pyarrow.parquet as pq
import requests
from .upstream import builder, metadata, ROOT, REVISION, filter_filternorm_rows
from .sandbox import ARCHIVES, CACHE, qualify

DATA_SHA = "7416e352008b35480c82610cf4f5edf160dd269ed6bf382a22bd4c17daed24b9"
RAW = ROOT / "data/raw"
AUDIT = ROOT / "data/qualification"


def save(path, value):
    temp = path.with_suffix(".part")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(2**20), b""):
            h.update(b)
    return h.hexdigest()


def download(url, path, digest=None):
    if not path.is_file():
        for attempt in range(3):
            try:
                with requests.get(url, timeout=90, stream=True) as r:
                    r.raise_for_status()
                    tmp = path.with_suffix(".partial")
                    with tmp.open("wb") as f:
                        for block in r.iter_content(2**20):
                            f.write(block)
                    if digest is not None and sha(tmp) != digest:
                        raise ValueError("digest mismatch")
                    tmp.replace(path)
                break
            except (OSError, ValueError, requests.RequestException):
                if attempt == 2:
                    raise
                time.sleep(1 + attempt)
    if digest is not None and sha(path) != digest:
        raise ValueError(f"bad digest for {path}")


def get_data():
    name = "train-00000-of-00001.parquet"
    url = f"https://huggingface.co/datasets/{builder.DEFAULT_HF_REPO_ID}/resolve/{builder.DEFAULT_HF_REVISION}/data/{name}"
    download(url, RAW / name, DATA_SHA)
    rows = pq.read_table(RAW / name, filters=[("language", "=", "python")]).to_pylist()
    return {r["instance_id"]: r for r in filter_filternorm_rows(
        [{"id": r["instance_id"], **r} for r in rows])}


def prepare(row, retry=False, force=False):
    i = row["instance_id"]
    dst = AUDIT / f"{i}.json"
    if dst.exists() and not force:
        prev = json.loads(dst.read_text())
        if prev["eligible"] or not retry:
            return prev
    try:
        md = metadata(row)
        save(RAW / f"{i}.json", row)
        archive = ARCHIVES / f"{i}.tar.gz"
        download(f"https://codeload.github.com/{row['repo']}/tar.gz/{row['base_commit']}", archive)
        result = qualify(row)
        result.update(sha256=sha(archive), relevant_files=md["relevant_files"])
    except Exception as exc:
        result = dict(id=i, eligible=False, error=f"{type(exc).__name__} {exc}"[:450])
    save(dst, result)
    r = result.get("checks", [{}])[-1]
    print(i, result["eligible"], result.get("error", r.get("diagnostic", "")[-200:]).strip(), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=Path, default=ROOT / "configs/candidates.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data/eligible.json")
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    head = subprocess.check_output(["git", "-c", "safe.directory=*", "-C", str(ROOT / "SWE-MILE"), "rev-parse", "HEAD"], text=True).strip()
    if head != REVISION:
        raise RuntimeError("Unexpected upstream revision")
    for path in [RAW, ARCHIVES, AUDIT, CACHE]:
        path.mkdir(exist_ok=True, parents=True)
    data = get_data()
    groups = json.loads(args.candidates.read_text())
    ids = sum(groups.values(), [])
    assert len(ids) == len(set(ids))
    assert not set(ids) - data.keys(), set(ids) - data.keys()
    assert not {data[i]["repo"] for i in groups["train"]} & {data[i]["repo"] for i in groups["eval"]}
    print(f"filternorm={len(data)} selected={len(ids)}", flush=True)
    with cf.ThreadPoolExecutor(args.workers) as pool:
        results = {r["id"]: r for r in pool.map(lambda i: prepare(data[i], args.retry, args.force), ids)}
    manifest = {k: [i for i in v if results[i]["eligible"]] for k, v in groups.items()}
    save(args.output, manifest)
    print({k: len(v) for k, v in manifest.items()})


if __name__ == "__main__":
    main()
