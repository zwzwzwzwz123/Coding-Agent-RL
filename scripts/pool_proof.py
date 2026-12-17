"""Audit two independent qualifications and test reachability with only existing editable Python files.

Only the environment sees the reference and hidden tests. The additional check makes a disposable
copy, applies the original gold patch as-is and copies back eligible file contents only. No
candidate code runs outside the existing namespace. No policy is loaded.
"""
import argparse
import collections
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import time

from pool_local import ARCH, OLD, OUT, ROOT, STORE, lock, write_once, read, sha256
from next_dep_repair import qualification_signature
from next_pool import canonical
from scale_manifest import verify
from mile import sandbox
from mile.upstream import metadata
from mile.agent import is_probable_test_path
from pool_profile import profile

BASE = "swe-mile-next"
PROOF = STORE / "proofs"


def csv_rows(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def strict_inputs():
    blocked = set(read(OLD/"inventory.json")["excluded_repositories"])
    for t in read(ROOT/"configs/split-scale.json")["train"]:
        raw = read(ROOT/"data/raw"/(t+".json"))
        if canonical(raw["repo"]) not in blocked:
            yield t, "scale", BASE, [ROOT/d/(t+".json") for d in ("data/qualification","data/scale/recheck")]
    for group in "ab":
        tasks = read(OLD/f"{group}-summary.json")["eligible"]
        table = {r["task"]:r for r in csv_rows(OLD/f"{group}-qualification.csv") if r["eligible"]=="1"}
        assert set(table)==set(tasks)
        for t in tasks:
            checks = [ROOT/"data/next"/group/d/(t+".json") for d in ("first","recheck")]
            assert [sha256(p) for p in checks]==[table[t][k+"_sha256"] for k in ("first","recheck")]
            yield t, group, BASE, checks
    for file in sorted((OLD/"dependency-repair").glob("*-qualification.csv")):
        for row in csv_rows(file):
            if row["eligible_for_candidate_pool"] != "1":
                continue
            group, t = row["repaired_environment"], row["task"]
            checks = [ROOT/"data/next/dependency-repair"/group/f"{t}-repeat-{i}.json" for i in (1,2)]
            assert [sha256(p) for p in checks]==[row["first_sha256"],row["second_sha256"]]
            yield t,"repair-"+group,BASE+"-repair-"+group,checks
    for location in sorted((OUT/"runs").glob("*.json")):
        label=location.stem
        p=read(location)
        plan=OUT/"plans"/location.name
        assert p["plan"]==sha256(plan)
        for item in read(plan)["rows"]:
            t=item["id"]
            folder=STORE/label
            summary=folder/"summary"/(t+".json")
            if summary.exists() and read(summary)["status"]=="strict":
                checks=[folder/d/(t+".json") for d in ("first","recheck")]
                assert [sha256(path) for path in checks]==read(summary)["records"]
                yield t,label,p["environment"],checks


def audit(t, paths):
    raw=read(ROOT/"data/raw"/(t+".json"))
    records=list(map(read,paths))
    assert len(records)==2 and paths[0]!=paths[1]
    for rec in records:
        verify(t,raw,rec)
        assert rec["relevant_files"]==metadata(raw)["relevant_files"]
    assert qualification_signature(records[0])==qualification_signature(records[1])
    mean=sum(c["duration"] for rec in records for c in rec["checks"])/6
    if mean>8:
        raise ValueError(f"{t} exceeds 8s")
    return raw,round(mean,4)


def editable(name, path):
    if (not name.endswith(".py") or is_probable_test_path(name) or path.name=="conftest.py"
            or not path.is_file() or path.stat().st_size >= 1024**2):
        return False
    try:
        return bool(path.read_bytes().decode())
    except UnicodeError:
        return False


def examine(row):
    t, label, env, paths=row
    dest=PROOF/label/(t+".json")
    with lock("proof-"+t):
        if dest.exists():
            return read(dest)["status"]
        started=time.monotonic()
        raw,mean=audit(t,paths)
        with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as temp:
            primary=Path(temp)/"base"
            gold=Path(temp)/"gold"
            primary.mkdir()
            sandbox.unpack(raw,primary)
            shutil.copytree(primary,gold)
            sandbox.apply_patch(gold,raw["patch"])
            files=re.findall(r"^diff --git a/(.*?) b/(.*?)$",raw["patch"],re.M)
            if not files or any(Path(n).is_absolute() or ".." in Path(n).parts for pair in files for n in pair):
                raise ValueError(f"Unexpected patch paths for {t}")
            visible=[]
            omitted=[]
            delta=[]
            for old,new in files:
                before=primary/old
                after=gold/new
                if (new==old and editable(old,before) and after.is_file()
                        and before.read_bytes()!=after.read_bytes()):
                    visible.append(new)
                    shutil.copyfile(after,before)
                else:
                    omitted.append(new)
            for block in re.split(r"(?m)^diff --git ",raw["patch"])[1:]:
                if not any(block.startswith(f"a/{n} b/{n}\n") for n in visible):
                    continue
                delta.extend(l.rstrip() for l in block.splitlines() if l.startswith(("+","-")) and not l.startswith(("+++","---")))
            doc=dict(task=t, batch=label, environment=env, mean_seconds=mean, editable=visible, omitted=omitted,
                     archive_sha256=sha256(ARCH/(t+".tar.gz")), records=[sha256(p) for p in paths],
                     source_delta_sha256=hashlib.sha256("\n".join(delta).encode()).hexdigest(), changed_lines=len(delta),
                     source_bytes=sum((primary/f).stat().st_size for f in visible))
            if not visible or not delta:
                status="no-editable-delta"
            elif not omitted:
                status="all-changes-editable"
            else:
                try:
                    probe=sandbox.grade(raw,primary)
                    doc["projection"]=probe
                    status="projected-gold-pass" if (probe["rc"]==0 and not probe["missing"] and probe["solved"]
                             and probe["results"]==read(paths[1])["checks"][1]["results"]) else "projected-gold-failed"
                except Exception as exc:
                    status="projection-error"
                    doc["error"]=str(exc)[:500]
            doc.update(status=status, seconds=round(time.monotonic()-started,3))
            write_once(dest,doc)
            print(t,label,status,len(visible),len(omitted),doc["seconds"],flush=True)
            return status


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,choices=(1,2,3),default=2)
    args=parser.parse_args()
    groups=collections.defaultdict(list)
    for row in strict_inputs():
        groups[row[2]].append(row)
    counts=collections.Counter()
    with lock("proof-pass"):
        for env, group in sorted(groups.items(), key=lambda p:-len(p[1])):
            with profile(env), ThreadPoolExecutor(args.workers) as workers:
                counts.update(workers.map(examine,group))
    print(counts)


if __name__=="__main__":
    main()
