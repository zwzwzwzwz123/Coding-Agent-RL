"""Verify the expanded split against independent three-state tests in its own environment."""
from collections import Counter
import hashlib
import json
from pathlib import Path

from audit import ROOT, dump, read
from checkpoints import sha256
from compare import write_csv
from manifest import exclusion


def verify(task, raw, rec):
    assert rec["eligible"] and rec["id"] == task
    assert rec["commit"] == raw["base_commit"]
    assert rec["sha256"] == sha256(ROOT/"data/archives"/(task+".tar.gz"))
    f, p = raw["FAIL_TO_PASS"], raw["PASS_TO_PASS"]
    assert f and p and set(f).isdisjoint(p)
    assert [c["phase"] for c in rec["checks"]] == ["base","gold","reset"]
    for i, c in enumerate(rec["checks"]):
        assert c["rc"] == (0 if i == 1 else 1) and not c["missing"]
        assert c["solved"] == (i == 1) and set(c["results"]) == set(f+p)
        assert all(c["results"][x] == "PASSED" for x in p)
        assert all(c["results"][x] == ("PASSED" if i==1 else "FAILED") for x in f)


def main():
    cfg = ROOT/"configs"
    old, extra = [read(cfg/f"split-{s}.json") for s in ("v1","extra")]
    split, dev = [read(cfg/f"split-{s}.json") for s in ("scale","scale-dev")]
    assert dev["train"] == split["train"] and dev["eval"] == extra["train"]
    assert set(old["train"]) <= set(split["train"])
    assert split["eval"][:22] == old["eval"]+extra["eval"]
    role = {t:"train-original" if t in old["train"] else "train-new" for t in split["train"]}
    role.update({t:"development" for t in dev["eval"]})
    role.update({t:"eval-original" if i<22 else "eval-new" for i,t in enumerate(split["eval"])})
    assert len(role) == len(set(split["train"]+dev["eval"]+split["eval"])) == 101
    assert (len(split["train"]),len(split["eval"]),len(dev["eval"])) == (60,32,9)
    rows, repos, unique, taken = [], {}, {}, {}
    for t, tag in role.items():
        raw = read(ROOT/"data/raw"/(t+".json"))
        original = read(ROOT/"data/qualification"/(t+".json"))
        audit = read(ROOT/"data/scale/recheck"/(t+".json"))
        for record in (original, audit):
            verify(t, raw, record)
        assert audit["relevant_files"] == original["relevant_files"]
        repo = raw["repo"].lower()
        repos.setdefault(tag,set()).add(repo)
        # Identify accidental duplicates across both repositories and task IDs.
        for field in ("problem_statement","patch","test_patch"):
            h = hashlib.sha256(raw[field].strip().encode()).hexdigest()
            duplicate = unique.setdefault((field,h),t)
            if duplicate != t:
                assert role[duplicate].startswith("eval") == tag.startswith("eval")
        rows.append(dict(task=t, role=tag, repo=repo, revision=raw["base_commit"],
            f2p=len(raw["FAIL_TO_PASS"]), p2p=len(raw["PASS_TO_PASS"]),
            statuses="1/0/1", sha256=original["sha256"]))
    tr, te = (repos[a+"-original"]|repos[a+"-new"] for a in ("train","eval"))
    assert not (tr|repos["development"]) & te
    assert not repos["eval-original"] & repos["eval-new"]
    for batch in "abc":
        for t in read(cfg/f"candidates-scale-{batch}.json")["train"]:
            assert t not in taken
            rec = read(ROOT/"data/qualification"/(t+".json"))
            repeat = ROOT/"data/scale/recheck"/(t+".json")
            second = read(repeat) if repeat.exists() else None
            why = exclusion(rec)
            avg = sum(c["duration"] for c in rec.get("checks",[]))/max(1,len(rec.get("checks",[])))
            if rec["eligible"] and t not in role:
                assert second
                why = "recheck-drift" if not second["eligible"] else "slow-tests"
                assert why == "recheck-drift" or avg > 8
            assert (not why) == (t in role)
            taken[t] = dict(task=t, batch=batch, assigned=role.get(t,""), exclusion=why,
                            three_state_pass=int(rec["eligible"]), mean_seconds=round(avg,3))
    assert {t for t,v in role.items() if v.endswith("-new")} <= taken.keys()
    dest = ROOT/"results"/"scale-data"
    dest.mkdir(exist_ok=True, parents=True)
    write_csv(dest/"split.csv", rows)
    write_csv(dest/"candidates.csv", list(taken.values()))
    stats = dict(tasks=Counter(role.values()),train_repos=len(tr),eval_repos=len(te),
                 new_eval_repos=len(repos["eval-new"]),overlap=sorted(tr&te),
                 candidates=len(taken),pass_initial=sum(v["three_state_pass"] for v in taken.values()),
                 excluded=Counter(v["exclusion"] for v in taken.values() if v["exclusion"]),
                 split_sha256=sha256(cfg/"split-scale.json"),dependencies_sha256=sha256(ROOT/"requirements-scale.txt"))
    dump(dest/"summary.json",stats)
    print(stats["tasks"],len(tr),len(te),len(taken))


if __name__ == "__main__":
    main()
