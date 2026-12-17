"""Incremental local qualification using the v1 contracts, separate v2 outputs."""
from pathlib import Path
from collections import Counter
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
import pool_local as local
from pool_local import ROOT, read, sha256, write_once, ARCH, OLD
from contextlib import contextmanager
import time,datetime,re

V1=local.OUT/"v1"
OUT=ROOT/"results/pool-v2"
STORE=ROOT/"data/pool-v2"
PLANS=OUT/"plans"
STOCK=OUT/"inventory.json"
BASE="swe-mile-next"
CACHE=Path.home()/".local/share"
@contextmanager
def lock(key):
    """Use v2 locks even when called by a verifier importing both versions."""
    import fcntl
    folder=STORE/"locks"
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/(key+".lock")).open("a") as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec="seconds")


def inventory():
    import next_pool as n
    data,retained=n.shard()
    rows,meta=n.inventory(data,retained)
    reviewed={x["task"]:x for x in read(V1/"screening.json")}
    forbidden={x["task"] for x in read(V1/"manifest.json")}|set(read(V1/"summary.json")["sensitivity_only"])
    records={}
    for r in rows:
        t=r["task"]
        if t in forbidden or not r["editable"]:
            continue
        d=data[t]
        records[t]=dict(r,id=t,repo=d["repo"],base_commit=d["base_commit"],
                        previous=t in reviewed,cmd=d["install_config"]["test_cmd"],
                        title=d["problem_statement"].strip().splitlines()[0][:110])
    write_once(STOCK,dict(upstream=meta["upstream"],source=meta["source_sha256"],v1=sha256(V1/"lock.json"),rows=records))
    print(len(records),Counter(r["previous"] for r in records.values()))


def plan(label, tasks, env):
    stock=read(STOCK)
    assert stock["v1"]==sha256(V1/"lock.json")
    assert len(set(tasks))==len(tasks)>0
    rows=[{key:stock["rows"][t][key] for key in ("id","repo","base_commit","cohort")} for t in tasks]
    for t in tasks:
        if any(read(p)["status"]=="strict" and p.parents[1].name!=label
               for p in STORE.glob("*/summary/"+t+".json")):
            raise ValueError("Already qualified "+t)
    write_once(PLANS/f"{label}.json",dict(label=label,source=stock["source"],upstream=stock["upstream"],
                                                environment=env,rows=rows))
    print(label,len(rows),env,flush=True)


def activate():
    local.OUT,local.STORE,local.PLANS=OUT,STORE,PLANS


def main():
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    activate()
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=("inventory","plan","fetch","screen"))
    ap.add_argument("batch",nargs="?",default="stock")
    ap.add_argument("--env",default=BASE)
    ap.add_argument("--tasks",nargs="+")
    ap.add_argument("--seconds",type=int,default=55,choices=(55,180,420))
    ap.add_argument("--workers",type=int,choices=range(1,7),default=3)
    args=ap.parse_args()
    name=args.batch
    if not re.fullmatch("[a-z0-9-]+",name):
        raise ValueError(name)
    print(now(),args,flush=True)
    start=time.monotonic()
    if args.action=="inventory":
        inventory()
    elif args.action=="plan":
        plan(name,args.tasks,args.env)
    else:
        p=read(PLANS/(name+".json"))
        if args.action=="fetch":
            with ThreadPoolExecutor(args.workers) as pool:
                print(Counter(pool.map(lambda row:local.acquire(row,args.seconds),p["rows"])))
        else:
            from v2_profile import profile
            env=p["environment"]
            if env!=BASE:
                versions=OUT/"env"/(env+".json")
                if not versions.exists():
                    source=V1.parent/"env"/versions.name
                    if not source.exists():
                        raise RuntimeError("Missing environment lock")
                    write_once(versions,read(source))
            with profile(env):
                local.screen(p,args.workers,5000)
    print("elapsed",round(time.monotonic()-start,3),flush=True)


if __name__=="__main__":
    main()
