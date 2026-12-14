"""Validate the frozen splits, summarize every pre-training exclusion and archive hash."""
from __future__ import annotations

from collections import Counter, defaultdict

from audit import ROOT, read, dump
from compare import write_csv
from checkpoints import sha256


def exclusion(row):
    if row["eligible"]:
        return ""
    if row.get("error"):
        return row["error"].split(" ", 1)[0].rstrip(":")
    for i, r in enumerate(row["checks"]):
        phase = r["phase"]
        if r["rc"] not in (0, 1):
            return phase+"-execution"
        if r["missing"]:
            return phase+"-missing"
        if r["stable"] != r["p2p"]:
            return phase+"-p2p"
        if r["fixed"] != (r["f2p"] if i == 1 else 0):
            return phase+"-f2p"
        if r["rc"] != (0 if i == 1 else 1):
            return phase+"-return-code"
    return "status-mismatch"


def qualification_table():
    rows, ids = [], set()
    repos = defaultdict(set)
    for label, suffix, split in [("main","","-v1"),("extra","-extra","-extra")]:
        candidates = read(ROOT / f"configs/candidates{suffix}.json")
        frozen = read(ROOT / f"configs/split{split}.json")
        for group in ("train", "eval"):
            accepted = []
            for name in candidates[group]:
                assert name not in ids
                ids.add(name)
                raw = read(ROOT / f"data/raw/{name}.json")
                row = read(ROOT / f"data/qualification/{name}.json")
                assert row["id"] == name == raw["instance_id"]
                digest = sha256(ROOT / f"data/archives/{name}.tar.gz")
                if "sha256" in row:
                    assert digest == row["sha256"]
                f2p = raw["FAIL_TO_PASS"]
                p2p = raw["PASS_TO_PASS"]
                if row["eligible"]:
                    accepted.append(name)
                    repos[group].add(raw["repo"].lower())
                    assert raw["base_commit"] == row["commit"]
                    assert f2p and p2p and set(f2p).isdisjoint(p2p)
                    assert [r["phase"] for r in row["checks"]] == ["base","gold","reset"]
                    assert [r["rc"] for r in row["checks"]] == [1,0,1]
                    assert row["checks"][0]["results"] == row["checks"][2]["results"]
                    for i, r in enumerate(row["checks"]):
                        assert r["solved"] == (i == 1)
                        assert not r["missing"] and r["stable"] == len(p2p)
                        assert set(r["results"]) == set(f2p+p2p)
                        assert all(r["results"][key] == ("PASSED" if i==1 else "FAILED") for key in f2p)
                        assert all(r["results"][key] == "PASSED" for key in p2p)
                role = "dev" if group=="train" and label=="extra" else group
                rows.append(dict(partition=label, role=role, task=name, repo=raw["repo"], eligible=int(row["eligible"]),
                    reason=exclusion(row), f2p=len(f2p), p2p=len(p2p), commit=raw["base_commit"],
                    statuses=" / ".join(f"{r['fixed']}+{r['stable']} ({r['rc']})" for r in row.get("checks",[])),
                    archive_sha256=digest))
            assert frozen[group] == accepted, (group, label)
    assert repos["train"].isdisjoint(repos["eval"])
    dest = ROOT / "results" / "dataset"
    dest.mkdir(exist_ok=True, parents=True)
    write_csv(dest/"qualification.csv",rows)
    summary = {}
    for label in ("main","extra","all"):
        subset = [r for r in rows if r["partition"] == label or label == "all"]
        keep = [r for r in subset if r["eligible"]]
        summary[label] = dict(candidates=len(subset), accepted=len(keep),
            excluded=dict(Counter(r["reason"] for r in subset if r["reason"])),roles={})
        for role in sorted({r["role"] for r in keep}):
            valid = [r for r in keep if r["role"] == role]
            summary[label]["roles"][role] = dict(tasks=len(valid),repos=len({r["repo"] for r in valid}),
                f2p=sum(r["f2p"] for r in valid), p2p=sum(r["p2p"] for r in valid))
    dump(dest/"summary.json",summary)
    print(summary["all"])


if __name__ == "__main__":
    qualification_table()
