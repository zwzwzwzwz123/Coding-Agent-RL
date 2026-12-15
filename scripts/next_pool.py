"""Construct a training-only candidate inventory from the pinned verified Python shard.

Keep formal evaluation inputs, test dependencies and previous qualification records untouched.
Each environment gets an append-only qualification directory and its own dependency fingerprint.
"""
from __future__ import annotations
import argparse
import collections
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from audit import ROOT, dump, read
from checkpoints import sha256
from compare import write_csv
from manifest import exclusion
from scale_plan import lock_json
from scale_manifest import verify

sys.path.insert(0, str(ROOT))
import pyarrow.parquet as pq
from mile import prepare as source
from mile.sandbox import ARCHIVES, CACHE, qualify, test_args
from mile.upstream import REVISION, filter_filternorm_rows, metadata
from rllm.data.assets.swerebench_v2_filternorm_index import TASK_GROUP_COUNTS

LOCAL = ROOT/"data/next"
OUT = ROOT/"results/next-pool"
ROOT_INPUT = source.RAW/"train-00000-of-00001.parquet"
LEGACY = ("candidates", "candidates-extra", "candidates-reserve",
          "candidates-scale-a", "candidates-scale-b", "candidates-scale-c")
SPLITS = ("v1", "extra", "scale", "scale-dev", "reserve", "scale-repeat")
ALIASES = {"wntrblm/nox":"theacodes/nox", "rochacbruno/dynaconf":"dynaconf/dynaconf",
           "awslabs/cfn-python-lint":"aws-cloudformation/cfn-lint", "qiskit/qiskit-terra":"qiskit/qiskit",
           "dai-lab/copulas":"sdv-dev/copulas", "ambv/black":"psf/black",
           "keepsafe/aiohttp":"aio-libs/aiohttp", "py-pdf/pypdf2":"py-pdf/pypdf"}


def canonical(repo):
    key = repo.lower()
    return ALIASES.get(key, key)


def shard():
    head = subprocess.check_output(["git","-c","safe.directory=*","-C",str(ROOT/"SWE-MILE"),
                                    "rev-parse","HEAD"],text=True).strip()
    if head!=REVISION or sha256(ROOT_INPUT)!=source.DATA_SHA:
        raise RuntimeError("Unexpected code or source data revision")
    rows = pq.read_table(ROOT_INPUT, filters=[("language","=","python")]).to_pylist()
    data = {r["instance_id"]:{"id":r["instance_id"],**r} for r in rows}
    retained = {r["id"] for r in filter_filternorm_rows(list(data.values()))}
    assert len(data)==len(rows)==1952 and len(retained)==887
    return data, retained


def signatures(r):
    for key in ("problem_statement","patch","test_patch"):
        txt = r[key].strip()
        if not txt:
            raise ValueError(f"missing {key}")
        yield (key,hashlib.sha256(txt.encode()).hexdigest())
    yield ("revision",canonical(r["repo"]),r["base_commit"])


def previous(data):
    old = [read(ROOT/"configs"/(s+".json")) for s in LEGACY]
    used = [read(ROOT/"configs"/("split-"+s+".json")) for s in SPLITS]
    registered = {t for j in old+used for k in ("train","eval") for t in j[k]}
    assigned = {t for j in used for k in ("train","eval") for t in j[k]}
    # Includes every previously held-out candidate even if dependency setup failed.
    never = {t for j in old+used for t in j["eval"]} | set(old[1]["train"])
    blocked = {canonical(data[t]["repo"]) for t in never}
    forbidden = {key for t in assigned|never for key in signatures(data[t])}
    return registered, assigned, blocked, forbidden


def candidate(row, retained, previous_info):
    t = row["instance_id"]
    registered, assigned, blocked, forbidden = previous_info
    repo = canonical(row["repo"])
    if t in assigned or repo in blocked:
        return "old-or-blocked", None
    if not row["FAIL_TO_PASS"] or not row["PASS_TO_PASS"] or set(row["FAIL_TO_PASS"]) & set(row["PASS_TO_PASS"]):
        return "test-contract", None
    try:
        test_args(row)
        keys = set(signatures(row))
    except (ValueError, RuntimeError, IndexError):
        return "metadata", None
    if keys & forbidden:
        return "overlap", None
    easy, hard, passed, other = map(sum,zip(*TASK_GROUP_COUNTS[t]))
    cohort = "retained" if t in retained else ("prior-easy" if easy and not hard else "prior-hard-or-conflict")
    if t in registered:
        cohort = "retry-setup"
    files = re.findall(r"^\+\+\+ b/(.*)$",row["patch"],re.M)
    editable = [p for p in files if p.endswith(".py") and not re.search(r"(^|/)(tests?/|test_)",p)]
    lines = [s for s in row["patch"].splitlines() if s.startswith(("+","-")) and not s.startswith(("+++","---"))]
    n = len(lines)
    return "", dict(task=t,repo=repo,cohort=cohort,source_filternorm=int(t in retained),
        historical_easy=easy,historical_hard=hard,historical_kept=passed+other,
        patch_chars=len(row["patch"]),changed_lines=n,editable=len(editable),source_files=len(files),
        issue_chars=len(row["problem_statement"]),f2p=len(row["FAIL_TO_PASS"]),p2p=len(row["PASS_TO_PASS"]))


def inventory(data, retained):
    info = previous(data)
    rows, reasons = [], collections.Counter()
    for t in sorted(data):
        reason, value = candidate(data[t],retained,info)
        if value is not None:
            rows.append(value)
        else:
            reasons[reason]+=1
    assert len(rows)+sum(reasons.values())==len(data)
    assert not {r["repo"] for r in rows} & info[2]
    return rows,dict(source_sha256=source.DATA_SHA,upstream=REVISION,python=len(data),filternorm=len(retained),
                     used_ids=len(info[0]),assigned=len(info[1]),excluded_repositories=sorted(info[2]),
                     rejected=reasons,available=collections.Counter(r["cohort"] for r in rows),
                     repos=len({r["repo"] for r in rows}))


def select(rows, data, selection):
    repos = {canonical(s) for s in selection["repos"]}
    eligible = [r for r in rows if r["cohort"] in selection["cohorts"] and r["repo"] in repos
                and r["editable"] and r["issue_chars"]<=selection["issue_chars"]
                and r["patch_chars"]<=selection["patch_chars"] and r["p2p"]<=selection["p2p"]
                and r["task"] not in selection.get("exclude",[])]
    ordered = sorted(eligible,key=lambda r:(r["cohort"]=="prior-hard-or-conflict",
        r["editable"]>1,r["changed_lines"],r["patch_chars"],r["task"]))
    used, by_repo = set(), collections.Counter()
    chosen = []
    for r in ordered:
        keys = set(signatures(data[r["task"]]))
        if keys & used or by_repo[r["repo"]]>=selection["per_repo"]:
            continue
        used.update(keys)
        chosen.append(dict(r,within_repo=by_repo[r["repo"]]))
        by_repo[r["repo"]]+=1
    return sorted(chosen,key=lambda r:r["within_repo"])


def environment():
    if not (CACHE.name.startswith("swe-mile-next") and (CACHE/"deps").is_dir()):
        raise RuntimeError("Use a separate swe-mile-next* dependency tree")
    if (CACHE/"deps").resolve().parent != CACHE.resolve():
        raise RuntimeError("Unexpected symlinked dependencies")
    return dict(sorted((d.name.lower().replace("_","-"),d.version)
                       for d in importlib.metadata.distributions(path=[str(CACHE/"deps")])))


def checkpoint(folder, row, create):
    t = row["id"]
    dst = folder/(t+".json")
    if dst.is_file():
        return read(dst)
    if not create:
        raise FileNotFoundError(dst)
    try:
        md = metadata(row)
        lock_json(source.RAW/(t+".json"),row)
        archive = ARCHIVES/(t+".tar.gz")
        if not archive.exists():
            source.download(f"https://codeload.github.com/{row['repo']}/tar.gz/{row['base_commit']}",archive)
        result = qualify(row)
        result.update(sha256=sha256(archive),relevant_files=md["relevant_files"])
    except Exception as error:
        result = dict(id=t,eligible=False,error=f"{type(error).__name__} {error}"[:450])
    lock_json(dst,result)
    return result


def examine(row, folder, create):
    t = row["id"]
    first = checkpoint(folder/"first",row,create)
    second = None
    why = exclusion(first)
    seconds = 0.0
    if first["eligible"]:
        verify(t,row,first)
        second = checkpoint(folder/"recheck",row,create)
        if second["eligible"]:
            verify(t,row,second)
            assert first["sha256"]==second["sha256"]
            assert first["relevant_files"]==second["relevant_files"]==metadata(row)["relevant_files"]
            seconds = sum(c["duration"] for rec in (first,second) for c in rec["checks"])/6
            if seconds>8:
                why="slow-tests"
        else:
            why="recheck-"+exclusion(second)
    item=dict(first=int(first["eligible"]),second=int(bool(second and second["eligible"])),
              eligible=int(not why),reason=why,mean_seconds=round(seconds,4),
              archive_sha256=first.get("sha256",""),first_sha256=sha256(folder/"first"/(t+".json")),
              recheck_sha256=sha256(folder/"recheck"/(t+".json")) if second else "")
    if create:
        print(t,why or "verified",round(seconds,2),flush=True)
    return item


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["inventory","plan","screen","check"])
    p.add_argument("batch",nargs="?",default="a")
    p.add_argument("--workers",type=int,choices=[1,2],default=1)
    args=p.parse_args()
    assert re.fullmatch("[a-z0-9-]+",args.batch)
    data,retained=shard()
    rows,stats=inventory(data,retained)
    OUT.mkdir(parents=True,exist_ok=True)
    if args.action=="inventory":
        lock_json(OUT/"inventory.json",stats)
        write_csv(OUT/"inventory.csv",rows)
        print(stats)
        return
    batch = args.batch
    config = ROOT/"configs"/f"next-{batch}.json"
    chosen = select(rows,data,read(config))
    tasks=[r["task"] for r in chosen]
    assert tasks and len(tasks)==len(set(tasks))
    plan = dict(selection=sha256(config),source=source.DATA_SHA,tasks=tasks)
    lock_json(OUT/f"{batch}-plan.json",plan)
    print(batch,len(tasks),"tasks,",len({r["repo"] for r in chosen}),"repos",flush=True)
    if args.action=="plan":
        print(" ".join(tasks))
        return
    folder = LOCAL/batch
    for part in ["first","recheck"]:
        (folder/part).mkdir(parents=True,exist_ok=True)
    create = args.action=="screen"
    env_json=OUT/f"{batch}-dependencies.json"
    if create:
        lock_json(env_json,environment())
    deps=sha256(env_json)
    with ThreadPoolExecutor(args.workers) as pool:
        screened=list(pool.map(lambda t:examine(data[t],folder,create),tasks))
    if create and read(env_json)!=environment():
        raise RuntimeError("Dependencies changed during qualification")
    records=[dict(**r,**s) for r,s in zip(chosen,screened,strict=True)]
    accepted = [r for r in records if r["eligible"]]
    summary = dict(tasks=len(records),repos=len({r["repo"] for r in records}),
                 seen=collections.Counter(r["cohort"] for r in records),
                 kept=collections.Counter(r["cohort"] for r in accepted),
                 eligible=[r["task"] for r in accepted],qualified_repos=len({r["repo"] for r in accepted}),
                 excluded=collections.Counter(r["reason"] for r in records if r["reason"]),dependencies=deps)
    lock_json(OUT/f"{batch}-summary.json",summary)
    write_csv(OUT/f"{batch}-qualification.csv",records)
    print("Eligible",len(accepted),"repos",summary["qualified_repos"],summary["excluded"])


if __name__=="__main__":
    main()
