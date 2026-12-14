"""Prepare a fixed supplemental panel in new repositories without changing the main split."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import sys

from audit import ROOT, read, dump
from compare import write_csv
from manifest import exclusion
from scale_manifest import verify
from scale_plan import lock_json

sys.path.insert(0,str(ROOT))
from mile.prepare import sha, save
from mile.sandbox import qualify, ARCHIVES
from mile.upstream import metadata


def recheck(t):
    raw = read(ROOT/"data/raw"/(t+".json"))
    first = read(ROOT/"data/qualification"/(t+".json"))
    dst = ROOT/"data/scale/recheck"/(t+".json")
    if not first["eligible"]:
        return t,raw,first,None
    verify(t,raw,first)
    if not dst.exists():
        audit = qualify(raw)
        audit.update(sha256=sha(ARCHIVES/(t+".tar.gz")),relevant_files=metadata(raw)["relevant_files"])
        save(dst,audit)
    result = read(dst)
    if result["eligible"]:
        verify(t,raw,result)
    return t,raw,first,result


def main():
    first = read(ROOT/"configs/split-scale.json")
    dev = read(ROOT/"configs/split-scale-dev.json")
    known = first["train"]+first["eval"]+dev["eval"]
    previous = [read(ROOT/"data/raw"/(t+".json")) for t in known]
    repos = {r["repo"].lower() for r in previous}
    candidates = read(ROOT/"configs/candidates-reserve.json")["eval"]
    assert not set(candidates) & set(known)
    included, seen, report = [],set(),[]
    assert len(candidates)==len(set(candidates))==39
    with ThreadPoolExecutor(max_workers=2) as pool:
        for t, raw, a, b in pool.map(recheck,candidates):
            repo = raw["repo"].lower()
            assert repo not in repos
            excluded = exclusion(a)
            if not excluded:
                if not b["eligible"]:
                    excluded = "repeat-"+exclusion(b)
                elif max(sum(c["duration"] for c in obj["checks"])/3 for obj in (a,b))>8:
                    excluded = "slow-tests"
                else:
                    for key in ("patch","test_patch","problem_statement"):
                        assert not any(raw[key].strip()==r[key].strip() for r in previous)
                    previous.append(raw)
                    seen.add(repo)
                    included.append(t)
            report.append(dict(task=t,repo=repo,excluded=excluded,commit=raw["base_commit"],
                               f2p=len(raw["FAIL_TO_PASS"]),p2p=len(raw["PASS_TO_PASS"]),sha256=a.get("sha256","")))
    root = ROOT/"results/reserve-data"
    root.mkdir(exist_ok=True,parents=True)
    lock_json(ROOT/"configs/split-reserve.json",dict(train=first["train"],eval=included))
    write_csv(root/"candidates.csv",report)
    info=dict(candidates=len(candidates),accepted=len(included),new_repos=len(seen),
              excluded=Counter(r["excluded"] for r in report if r["excluded"]))
    dump(root/"summary.json",info)
    print(info)


if __name__=="__main__":
    main()
