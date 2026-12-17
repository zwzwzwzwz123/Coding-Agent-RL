"""Local CPU controller. The default action is offline verification, never model execution."""
import argparse
from collections import Counter
import os
import sys

from mile import agent, sandbox, run
from mile.guided import GuidedAgent
from next_pool import shard
from pool_fingerprint import fingerprint
from pool_freeze import (FINAL, OVERLAY, PARTS, CAP, CONFIG, configs, digest, exclusions, keys,
                         repo, overview)
from pool_local import ROOT, OUT, ARCH, lock, read, sha256
from pool_profile import profile
from pool_proof import audit


def check_file(path, expected):
    if sha256(path) != expected:
        raise ValueError(f"Checksum changed: {path}")


def checked_grade(task, workspace):
    grade = sandbox.grade(task, workspace)
    if grade["missing"] or grade["rc"] not in (0,1) or (grade["solved"] and grade["rc"] != 0):
        # Do not optimize against incomplete evidence. The controller logs this
        # whole group separately. An invalid edit can also abort collection.
        raise sandbox.EnvironmentError(f"incomplete or inconsistent tests: rc={grade['rc']}, "
                                       f"missing={len(grade['missing'])}, log={grade['log_sha256']}")
    return grade


def verify(deep=False, smoke=False):
    frozen = read(FINAL/"lock.json")
    for path, expected in frozen["files"].items():
        check_file(ROOT/path, expected)
    source, _ = shard()
    held, blocked, forbidden = exclusions(source)
    summary = read(FINAL/"summary.json")
    rows = [r for r in read(FINAL/"manifest.json") if r["decision"] == "selected"]
    manifest = {r["task"]:r for r in rows}
    split = read(CONFIG/"split-pool-local.json")
    ids = split["train"]
    assert len(ids) == len(manifest) == len(rows) == frozen["count"] >= 80
    assert digest("\n".join(ids)) == frozen["order_sha256"]
    assert set(ids) == set(manifest) and not set(ids) & (held | set(summary["sensitivity_only"]))
    assert overview([manifest[t] for t in ids]) == summary["selected"]
    assert max(Counter(r["repo"] for r in rows).values()) <= CAP
    for name, cfg in configs(ids).items():
        assert cfg == read(CONFIG/name)
        if "lam" in cfg:
            assert run.training_rounds(cfg,split,OVERLAY) == [list(enumerate(ids))]
            assert cfg["turns"] < 100 and cfg["max_updates"] >= len(ids)
    done = set()
    for task in ids:
        r = manifest[task]
        name = r["environment"]
        with profile(name, OVERLAY):
            if name not in done:
                fp = read(OUT/"fingerprints"/(name+".json"))
                check_file(ROOT/fp["packages"],fp["packages_sha256"])
                check_file(sandbox.CACHE/"usr/bin/bwrap",fp["bwrap"])
                if deep and fingerprint(name) != fp:
                    raise ValueError(f"Dependency drift: {name}")
            inputs = [OVERLAY/"data"/part/(task+".json") for part in PARTS]
            for path, obj in zip(inputs,r["inputs"],strict=True):
                check_file(path,obj["sha256"])
                check_file(ROOT/obj["path"],obj["sha256"])
            check_file(ROOT/r["proof"],r["proof_sha256"])
            check_file(ARCH/(task+".tar.gz"),r["archive_sha256"])
            raw = agent.load_task(task)
            assert raw == read(ROOT/r["inputs"][0]["path"]) and raw["base_commit"] == r["base_commit"]
            assert all(raw[k] == v for k,v in source[task].items())
            assert repo(raw) == r["repo"] and r["repo"] not in blocked
            sig = keys(raw) | {("source",r["source_delta_sha256"])}
            assert not forbidden & sig
            forbidden.update(sig)
            _, mean = audit(task,inputs[1:])
            assert mean == r["mean_seconds"]
            if smoke and name not in done:
                # Public tree plus unmodified issue. No policy, generations or rollouts.
                instance = GuidedAgent(raw,turns=15)
                try:
                    proof = read(ROOT/r["proof"])
                    assert set(proof["editable"]) <= set(instance.source_paths)
                    assert len(instance.messages)==2 and raw["problem_statement"][:4800] in instance.messages[1]["content"]
                    base = checked_grade(raw,instance.repo)
                    assert base["rc"] == 1 and base["results"] == read(inputs[2])["checks"][0]["results"]
                    print("base-contract",name,task,base["duration"],flush=True)
                finally:
                    instance.close()
            done.add(name)
    print("verified",len(ids),"tasks",len(done),"profiles",len(blocked),"blocked repos",
          "deep",deep,"smoke",smoke,"lock",sha256(FINAL/"lock.json"),flush=True)
    return manifest


def launch(arm, manifest):
    if not os.environ.get("MILE_WORKER") or not os.environ.get("MILE_STOP_AT"):
        raise RuntimeError("Explicit worker and new authorized deadline required")
    run.budget()
    previous = run.roll_group, agent.grade, sys.argv
    def group(remote, task_id, k, train, config, seed, progress=None):
        if not train or task_id not in manifest:
            raise ValueError("Only frozen train tasks are supported")
        with profile(manifest[task_id]["environment"], OVERLAY):
            return agent.roll_group(remote, task_id, k, train, config, seed, progress)
    try:
        run.roll_group, agent.grade = group, checked_grade
        sys.argv = ["mile.run","--run","pool-local-v1-"+arm,"--config",str(CONFIG/f"pool-local-{arm}.json"),
                    "--mode","train"]
        run.run_main()
    finally:
        run.roll_group, agent.grade, sys.argv = previous


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["verify","train"],nargs="?",default="verify")
    p.add_argument("--arm",choices=["full","zero"])
    p.add_argument("--deep",action="store_true",help="Rehash installed environments and wheels")
    p.add_argument("--smoke",action="store_true",help="Exercise one base test contract per environment")
    args = p.parse_args()
    if (args.action=="train") != bool(args.arm):
        p.error("Only an explicitly requested training run takes --arm")
    with lock("pool-v1"):
        manifest = verify(args.deep or args.action=="train",args.smoke)
        if args.action=="train":
            launch(args.arm,manifest)


if __name__=="__main__":
    main()
