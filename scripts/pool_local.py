"""Local-only pool expansion. Each batch binds a fixed source, environment and task IDs."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import csv
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from audit import ROOT, read
from checkpoints import sha256
from next_archives import verify as check_tar

OUT = ROOT / "results/pool-local"
STORE = ROOT / "data/pool-local"
PLANS = OUT / "plans"
ARCH = ROOT / "data/archives"
OLD = ROOT / "results/next-pool"


def write_once(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    try:
        os.link(f.name, path)
    except FileExistsError:
        if read(path) != data:
            raise RuntimeError(f"Refuse conflicting record {path}")
    finally:
        Path(f.name).unlink()


@contextmanager
def lock(key):
    import fcntl
    store = STORE / "locks"
    store.mkdir(parents=True, exist_ok=True)
    with (store / (key + ".lock")).open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def plan(label, repos, tasks, limit, per_repo, env):
    import next_pool as n
    data, retained = n.shard()
    rows, stats = n.inventory(data, retained)
    by_id = {r["task"]:r for r in rows}
    known = set(t for batch in ("a","b","cloud-cpu1") for t in read(OLD/f"{batch}-plan.json")["tasks"])
    for path in PLANS.glob("*.json"):
        if path.stem != label:
            known.update(r["id"] for r in read(path)["rows"])
    if tasks:
        targets = list(dict.fromkeys(tasks))
    else:
        candidates = [r for r in rows if r["task"] not in known and r["editable"] > 0 and
                      (not repos or r["repo"] in repos)]
        candidates.sort(key=lambda r:(r["f2p"] == 1, r["editable"] > 2, r["changed_lines"] > 60,
                                      r["p2p"] > 500, abs(r["changed_lines"]-10), r["task"]))
        count = Counter()
        ordered = []
        for r in candidates:
            count[r["repo"]] += 1
            if count[r["repo"]] <= per_repo:
                ordered.append((count[r["repo"]],r["task"]))
        targets = [t for i,t in sorted(ordered,key=lambda x:x[0])][:limit]
    if not targets:
        raise ValueError("No matching inventory")
    rows = [dict(id=t, repo=data[t]["repo"], base_commit=data[t]["base_commit"],
                 cohort=by_id[t]["cohort"]) for t in targets]
    write_once(PLANS/f"{label}.json",dict(label=label,source=stats["source_sha256"],
                                         upstream=stats["upstream"],environment=env,rows=rows))
    print(label,len(rows),len(set(by_id[t]["repo"] for t in targets)))


def acquire(row, seconds):
    t, repo, rev = (row[k] for k in ("id","repo","base_commit"))
    if not (re.fullmatch(r"[-.\w]+__[-.\w]+-\d+",t) and re.fullmatch(r"[-.\w]+/[-.\w]+",repo)
            and re.fullmatch("[0-9a-f]{40}",rev)):
        raise ValueError(t)
    path = ARCH/(t+".tar.gz")
    if path.exists():
        return "present"
    start = time.monotonic()
    old = OLD/"cloud-cpu1-recovered-20261215T2013/static-run-001/archives"/path.name
    for trial in range(2):
        try:
            with tempfile.TemporaryDirectory(dir=ARCH,prefix="local-") as td:
                tmp = Path(td)/"archive"
                if old.is_file() and not trial:
                    tmp = old
                else:
                    proc = subprocess.run(["curl","--proto","=https","--proto-redir","=https","-fsSL",
                                           "--max-redirs","3","--connect-timeout","10","--max-time",str(seconds),
                                           "--speed-limit","2048","--speed-time","15","--max-filesize","157286400",
                                           "-o",str(tmp),f"https://codeload.github.com/{repo}/tar.gz/{rev}"],
                                          capture_output=True, timeout=seconds+8)
                    if proc.returncode:
                        raise ValueError(proc.stderr.decode(errors="replace")[:250])
                size = check_tar(tmp,rev)
                digest = sha256(tmp)
                os.link(tmp,path)
                print(t,"reused" if tmp == old else "downloaded",digest,tmp.stat().st_size,size,
                      round(time.monotonic()-start,2),flush=True)
                return "recovered" if tmp == old else "downloaded"
        except FileExistsError:
            return "existing"
        except Exception as exc:
            print(t,"attempt",trial+1,str(exc)[:300],flush=True)
            if "archive exceeds" in str(exc) or "404" in str(exc):
                break
    return "unavailable"


def screen(p, workers, limit):
    import next_pool as n
    from next_dep_repair import qualification_signature
    from next_diagnostics import classify_failure
    data, retained = n.shard()
    label = p["label"]
    env = p["environment"]
    if (n.CACHE.name != env or p["source"] != n.source.DATA_SHA or p["upstream"] != n.REVISION
            or not env.startswith("swe-mile-next")):
        raise ValueError("Environment or source differs")
    versions = n.environment()
    expected = OLD/"b-dependencies.json" if env=="swe-mile-next" else OUT/"env"/(env+".json")
    if versions != read(expected):
        raise ValueError(f"Dependency drift {env}")
    folder = STORE/label
    fingerprint = dict(plan=sha256(PLANS/(label+".json")),environment=env,dependencies=sha256(expected),
                       python=os.sys.version.split()[0],sandbox=sha256(ROOT/"mile/sandbox.py"),
                       upstream=p["upstream"],tools=sha256(n.CACHE/"usr/bin/bwrap"))
    write_once(OUT/"runs"/(label+".json"),fingerprint)
    def run(row):
        t = row["id"]
        raw = data[t]
        if any(raw[k] != row[k] for k in ("repo","base_commit")):
            raise ValueError(t)
        result = folder/"summary"/(t+".json")
        with lock(t):
            if result.exists():
                return read(result)["status"]
            archive = ARCH/(t+".tar.gz")
            if not archive.exists():
                return "pending-archive"
            began = time.monotonic()
            write_once(n.source.RAW/(t+".json"),raw)
            paths = [folder/part/(t+".json") for part in ("first","recheck")]
            for path in paths:
                if not path.exists():
                    try:
                        md = n.metadata(raw)
                        record = n.qualify(raw)
                        record.update(sha256=sha256(archive), relevant_files=md["relevant_files"])
                    except Exception as e:
                        record = dict(id=t,eligible=False,error=f"{type(e).__name__}: {str(e)[:900]}")
                    write_once(path,record)
                rec = read(path)
                if not rec["eligible"]:
                    break
                n.verify(t,raw,rec)
            status = "excluded"
            reason = n.exclusion(rec)
            diagnosis = classify_failure(rec)
            if rec.get("error"):
                reason = rec["error"].split(":")[0]
                diagnosis["classification"] = "setup-or-resource-error"
            avg = None
            if rec["eligible"]:
                first = read(paths[0])
                avg = sum(c["duration"] for x in (first,rec) for c in x["checks"])/6
                if qualification_signature(first)!=qualification_signature(rec):
                    reason = "unstable"
                elif avg>8:
                    reason = "slow-tests"
                else:
                    status = "strict"
                diagnosis = dict(classification=reason or status,modules="")
            elapsed = round(time.monotonic()-began,3)
            write_once(result,dict(task=t,status=status,reason=reason,mean_seconds=avg,seconds=elapsed,
                                   diagnosis=diagnosis,records=[sha256(path) for path in paths if path.is_file()]))
            print(t,status,reason,diagnosis["modules"],elapsed,flush=True)
            return status
    pending = [row for row in p["rows"] if not (folder/"summary"/(row["id"]+".json")).exists()
               and (ARCH/(row["id"]+".tar.gz")).is_file()]
    with lock("batch-"+label), ThreadPoolExecutor(workers) as pool:
        print(label,len(pending),Counter(pool.map(run,pending[:limit])),flush=True)
    if n.environment()!=versions:
        raise ValueError("Environment changed")


def main():
    a=argparse.ArgumentParser()
    a.add_argument("action",choices=["plan","fetch","screen"])
    a.add_argument("batch")
    a.add_argument("--repos",nargs="+")
    a.add_argument("--tasks",nargs="+")
    a.add_argument("--env",default="swe-mile-next")
    a.add_argument("--workers",type=int,choices=range(1,7),default=3)
    a.add_argument("--per-repo",type=int,default=8)
    a.add_argument("--limit",type=int,default=5000)
    a.add_argument("--seconds",type=int,default=55)
    args=a.parse_args()
    if not re.fullmatch("[a-z0-9-]+",args.batch):
        raise ValueError(args.batch)
    start=time.monotonic()
    print(datetime.datetime.now().astimezone().isoformat(),args,flush=True)
    if args.action=="plan":
        plan(args.batch,args.repos,args.tasks,args.limit,args.per_repo,args.env)
    else:
        p=read(PLANS/(args.batch+".json"))
        if args.action=="fetch":
            with ThreadPoolExecutor(args.workers) as pool:
                print(Counter(pool.map(lambda r:acquire(r,args.seconds),p["rows"][:args.limit])))
        else:
            from pool_profile import profile
            with profile(p["environment"]):
                screen(p,args.workers,args.limit)
    print("elapsed",round(time.monotonic()-start,3),flush=True)


if __name__=="__main__":
    main()
