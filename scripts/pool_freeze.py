"""Freeze a common training-only order from independently rechecked local evidence."""
import argparse
from collections import Counter
import hashlib
import json
import os
import tempfile
from next_pool import LEGACY, SPLITS, canonical, signatures, shard
from pool_history import attempts, history, PILOT
from pool_local import ARCH, OLD, OUT, ROOT, STORE, read, sha256, write_once, lock
from pool_proof import audit, PROOF, strict_inputs

FINAL = OUT/"v1"
OVERLAY = STORE/"frozen-v1"
CONFIG = ROOT/"configs"
PARTS = ("raw", "qualification", "scale/recheck")
CAP = 9
ALIASES = {"jmcgeheeiv/pyfakefs":"pytest-dev/pyfakefs", "ericmjl/pyjanitor":"pyjanitor-devs/pyjanitor",
           "aws-cloudformation/cfn-python-lint":"aws-cloudformation/cfn-lint", "greyli/apiflask":"apiflask/apiflask"}
# Review of original issues only. Never rewrite or trim a problem to remove solution text.
REVIEW = {
    "release-only": "astropenguin__xarray-dataclasses-4 astropenguin__xarray-dataclasses-8",
    "issue-includes-implementation": (
        "ipython__traitlets-517 laspy__laspy-182 laspy__laspy-289 neogeny__tatsu-276 "
        "slackapi__python-slack-sdk-1137 slackapi__python-slack-sdk-1083 slackapi__python-slack-sdk-1492 "
        "pyomo__pyomo-2643 getmoto__moto-8129"),
    "overlapping-source-fix": "amaranth-lang__amaranth-841",
    "test-only-request": "dai-lab__copulas-93",
    "unstable-pilot": "delgan__loguru-1304",
    "underspecified": "ntnu-ihb__pythonfmu-24 ntnu-ihb__pythonfmu-40 brettcannon__gidgethub-46",
    "scope-risk": ("ipython__traitlets-332 pyomo__pyomo-2231 pycqa__flake8-1576 amaranth-lang__amaranth-1510 "
                   "amaranth-lang__amaranth-1163 reagento__dishka-291 mpmath__mpmath-828 yt-project__unyt-31"),
    "issue-truncation-risk": "getmoto__moto-6557 mpmath__mpmath-821",
}
SKIP = {t:reason for reason,ids in REVIEW.items() for t in ids.split()}


def repo(raw):
    name = canonical(raw["repo"])
    return ALIASES.get(name,name)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def keys(raw):
    sig = set(signatures(raw))
    sig.add(("revision",repo(raw),raw["base_commit"]))
    sig.add(("issue",digest(" ".join(raw["problem_statement"].lower().split()))))
    for field in ("patch","test_patch"):
        lines = [s.rstrip() for s in raw[field].splitlines()
                 if s.startswith(("+","-")) and not s.startswith(("+++","---")) and s[1:].strip()]
        if lines:
            sig.add(("delta",digest("\n".join(lines))))
    return sig


def exclusions(data):
    old = [read(CONFIG/(s+".json")) for s in LEGACY]
    splits = [read(CONFIG/("split-"+s+".json")) for s in SPLITS]
    ids = {t for s in old+splits for t in s["eval"]} | set(old[1]["train"])
    return ids, {repo(data[t]) for t in ids}, {k for t in ids for k in keys(data[t])}


def scope(proof):
    lines = proof["changed_lines"]
    n = len(proof["editable"])
    if n == 1 and lines <= 8:
        return "compact"
    if n <= 3 and lines <= 60:
        return "medium"
    return "broad"


def rank(row):
    # Absence of model data is neutral. Prefer observed mixed outcomes, then tasks
    # with observable partial progress and a modest implementation surface.
    return (not row["observed_mixed_success"], row["scope"] == "broad",
            row["f2p"] == 1, row["scope"] == "compact", row["mean_seconds"], row["task"])


def choose(rows, data, blocked, forbidden, cap=CAP):
    taken = set()
    counts = Counter()
    for r in sorted(rows, key=rank):
        task = r["task"]
        tests = keys(data[task]) | {("source",r["source_delta_sha256"])}
        reason = SKIP.get(task)
        if r["repo"] in blocked or tests & forbidden:
            reason = "holdout"
        elif r["reachability"] not in {"all-changes-editable","projected-gold-pass"}:
            reason = "unreachable"
        elif not reason and tests & taken:
            reason = "duplicate"
        elif not reason and counts[r["repo"]] >= cap:
            reason = "repository-cap"
        if not reason:
            counts[r["repo"]] += 1
            taken.update(tests)
        r["decision"] = reason or "selected"
    # A fixed permutation independent of retained/eval performance and filesystem order.
    return sorted((r for r in rows if r["decision"]=="selected"),
                  key=lambda r:digest("pool-local-v1/314159/"+r["task"]))


def entry(t, label, env, paths, raw, histories):
    proof = PROOF/label/(t+".json")
    doc = read(proof)
    original, mean = audit(t,paths)
    assert all(original[k] == v for k,v in raw.items())
    assert doc["task"] == t and doc["batch"] == label and doc["environment"] == env
    assert doc["records"] == [sha256(p) for p in paths] and doc["mean_seconds"] == mean
    assert doc["archive_sha256"] == sha256(ARCH/(t+".tar.gz"))
    if doc["status"] == "projected-gold-pass":
        check = doc["projection"]
        assert check["solved"] and not check["rc"] and not check["missing"]
        assert check["results"] == read(paths[1])["checks"][1]["results"]
    evidence = [ROOT/"data/raw"/(t+".json"),*paths]
    past = histories.get(t,{})
    updates = [name for name,stats in past.items() if stats["updates"]]
    return dict(task=t,repo=repo(raw),base_commit=raw["base_commit"],batch=label,environment=env,
                archive_sha256=doc["archive_sha256"], proof=proof.relative_to(ROOT).as_posix(),
                proof_sha256=sha256(proof), inputs=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha256(p)) for p in evidence],
                source_delta_sha256=doc["source_delta_sha256"], reachability=doc["status"],
                issue_chars=len(raw["problem_statement"]),scope=scope(doc),changed_lines=doc["changed_lines"],
                editable_files=len(doc["editable"]),f2p=len(raw["FAIL_TO_PASS"]),p2p=len(raw["PASS_TO_PASS"]),
                mean_seconds=mean,history=past, updated_in=updates,
                observed_mixed_success=any(s["success_variation"] for s in past.values()))


def configs(ids):
    result = {"split-pool-local.json":dict(train=ids,eval=[])}
    for arm in ("full","zero"):
        cfg = read(CONFIG/f"scale-{arm}.json")
        cfg.pop("paired_retries")
        cfg.update(split="configs/split-pool-local.json",passes=1,max_updates=len(ids))
        result[f"pool-local-{arm}.json"] = cfg
    full, zero = (result[f"pool-local-{a}.json"] for a in ("full","zero"))
    assert full["lam"] == .2 and zero["lam"] == 0 and dict(full,lam=0) == zero
    return result


def overview(rows):
    return dict(tasks=len(rows), repos=len(set(r["repo"] for r in rows)),
                distribution=Counter(r["repo"] for r in rows), scope=Counter(r["scope"] for r in rows),
                multi_f2p=sum(r["f2p"]>1 for r in rows), multi_file=sum(r["editable_files"]>1 for r in rows),
                projected=sum(r["reachability"]=="projected-gold-pass" for r in rows),
                reused_scale=sum(r["batch"]=="scale" for r in rows),
                historical_updates=sum(bool(r["updated_in"]) for r in rows),
                historical_scale_updates=sum(bool({"scale-full","scale-zero"} & set(r["updated_in"])) for r in rows),
                pilot_mixed=sum(bool(r["history"].get(PILOT,{}).get("mixed")) for r in rows),
                historical_mixed_success=sum(r["observed_mixed_success"] for r in rows),
                historical_reward_variation=sum(any(s["mixed"] for s in r["history"].values()) for r in rows),
                no_model_history=sum(not r["history"] for r in rows),
                environments=Counter(r["environment"] for r in rows))

def stage(rows):
    for row in rows:
        for part, obj in zip(PARTS,row["inputs"],strict=True):
            path = OVERLAY/"data"/part/(row["task"]+".json")
            if not path.exists():
                content = (ROOT/obj["path"]).read_bytes()
                path.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as dst:
                    dst.write(content)
                try:
                    os.link(dst.name,path)
                finally:
                    path.with_name(os.path.basename(dst.name)).unlink()
            if sha256(path) != obj["sha256"]:
                raise ValueError(f"Overlay conflict: {path}")


def create(publish=False):
    data, retained = shard()
    held, blocked, forbidden = exclusions(data)
    h, metrics, logs = history()
    tries, batches = attempts()
    scale = set(read(CONFIG/"split-scale.json")["train"])
    sensitivity = set(read(ROOT/"data/next/a-target-check/summary.json")["tasks"])
    assert not set(tries) & scale and all(v["seconds"] for v in batches.values())
    rows = sorted([entry(t,l,e,p,data[t],h) for t,l,e,p in strict_inputs()],key=lambda r:r["task"])
    strict = {r["task"] for r in rows}
    assert len(strict)==len(rows) and not strict & sensitivity
    assert strict == ({t for t in scale if repo(data[t]) not in blocked} |
                      {t for t,v in tries.items() if any(a["result"]=="strict" for a in v)})
    selected = choose(rows,data,blocked,forbidden)
    ids = [r["task"] for r in selected]
    assert not set(ids)&held
    decisions = {r["task"]:r["decision"] for r in rows}
    screening = []
    for t in sorted(set(tries)|scale):
        rec = data[t]
        trials = tries.get(t,[])
        why = decisions.get(t, "holdout" if t in scale else
                            "sensitivity-only" if t in sensitivity else "not-qualified")
        screening.append(dict(task=t,repo=repo(rec),commit=rec["base_commit"],decision=why,
                              source="scale" if t in scale else trials[0]["batch"],
                              filternorm=t in retained,attempts=trials))
    recovered = {t for t in strict-scale if tries[t][0]["result"]!="strict"}
    stats = dict(source=read(OLD/"inventory.json"),held_ids=len(held),blocked_repos=sorted(blocked),
                 candidates=len(tries),scale_reviewed=len(scale),total_reviewed=len(screening),
                 first_status=Counter(v[0]["diagnosis"] for v in tries.values()),
                 attempts=sum(map(len,tries.values())),sensitivity_only=sorted(sensitivity),
                 historical_runs=metrics,history_sha256=logs,batches=batches,recovered=sorted(recovered),
                 recovered_selected=len(recovered & set(ids)),strict=overview(rows),selected=overview(selected),
                 decisions=Counter(r["decision"] for r in screening),repository_cap=CAP)
    print(json.dumps({k:stats[k] for k in ["candidates","total_reviewed","attempts","decisions","recovered_selected","selected"]},
                     ensure_ascii=False),flush=True)
    print("recovered",len(recovered),"nonselected",[(r["task"],r["decision"]) for r in rows
          if r["decision"] not in ("selected","repository-cap") and r["task"] not in SKIP],flush=True)
    if not publish:
        print("order",ids)
        return
    assert len(ids) >= 80 and max(stats["selected"]["distribution"].values()) <= len(ids)*.10
    files = {}
    for env in sorted({r["environment"] for r in rows}):
        path = OUT/"fingerprints"/(env+".json")
        files[path.relative_to(ROOT).as_posix()] = sha256(path)
    for name,doc in configs(ids).items():
        write_once(CONFIG/name,doc)
        files["configs/"+name] = sha256(CONFIG/name)
    for name,doc in (("screening",screening),("manifest",rows),("summary",stats)):
        path = FINAL/(name+".json")
        write_once(path,doc)
        files[path.relative_to(ROOT).as_posix()] = sha256(path)
    stage(selected)
    for path in [*sorted((ROOT/"mile").glob("*.py")), *sorted((ROOT/"scripts").glob("pool_*.py")),
                 *(CONFIG/f"{s}.json" for s in LEGACY), *(CONFIG/f"split-{s}.json" for s in SPLITS),
                 *sorted((OUT/"plans").glob("*.json")), *sorted((OUT/"runs").glob("*.json"))]:
        files[path.relative_to(ROOT).as_posix()] = sha256(path)
    write_once(FINAL/"lock.json", dict(files=files,upstream=stats["source"]["upstream"],
                                       order_sha256=digest("\n".join(ids)),count=len(ids)))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze",action="store_true",help="Publish once, default only prints a preview")
    with lock("pool-v1"):
        create(parser.parse_args().freeze)
