"""Repeat target-test-complete candidates whose unrelated suite returned nonzero."""
from __future__ import annotations
import argparse
from pathlib import Path
from audit import ROOT, dump, read
from scale_plan import lock_json


TASKS = (
    "alteryx__woodwork-1199",
    "kmyk__online-judge-tools-589",
    "rigetticomputing__pyquil-166",
    "rigetticomputing__pyquil-177",
)
OUT = ROOT / "data/next/a-target-check"


def target_contract(result, task):
    checks = result.get("checks", [])
    if len(checks) != 3 or [c["phase"] for c in checks] != ["base", "gold", "reset"]:
        return False
    base, gold, reset = checks
    if any(c["rc"] not in (0, 1) or c["missing"] for c in checks):
        return False
    if not (base["p2p"] == gold["p2p"] == reset["p2p"] > 0):
        return False
    if not (base["stable"] == gold["stable"] == reset["stable"] == base["p2p"]):
        return False
    if not (base["fixed"] == reset["fixed"] == 0 and gold["fixed"] == gold["f2p"] > 0):
        return False
    if not (base["results"] == reset["results"]):
        return False
    if set(base["results"]) != set(gold["results"]) or set(base["results"]) != set(reset["results"]):
        return False
    return (all(base["results"][k] == "FAILED" and reset["results"][k] == "FAILED"
                and gold["results"][k] == "PASSED" for k in task["FAIL_TO_PASS"])
            and all(base["results"][k] == gold["results"][k] == reset["results"][k] == "PASSED"
                    for k in task["PASS_TO_PASS"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for task_id in TASKS:
        original_path = ROOT / "data/next/a/first" / f"{task_id}.json"
        original = read(original_path)
        assert not original["eligible"]
        assert len(original["checks"]) == 3
        assert original["checks"][1]["rc"] == 1
        task = read(ROOT / "data/raw" / f"{task_id}.json")
        runs = []
        for repeat in (1, 2):
            dst = OUT / f"{task_id}-repeat-{repeat}.json"
            if dst.exists():
                raise FileExistsError(dst)
            if not args.run:
                raise RuntimeError("Pass --run to execute this separate repeat qualification")
            from mile.sandbox import qualify
            result = qualify(task)
            lock_json(dst, result)
            runs.append(result)
        assert original["checks"][0]["results"] == runs[0]["checks"][0]["results"]
        assert original["checks"][1]["results"] == runs[0]["checks"][1]["results"]
        assert original["checks"][2]["results"] == runs[0]["checks"][2]["results"]
        stable = all(r["checks"][i]["results"] == runs[0]["checks"][i]["results"]
                     for r in runs for i in range(3))
        accepted = stable and all(target_contract(r, task) for r in runs)
        rows.append(dict(task=task_id, strict_eligible=0, first_target_contract=int(target_contract(original, task)),
                         repeat_target_contract=int(target_contract(runs[0], task)), repeat2_target_contract=int(target_contract(runs[1], task)),
                         repeated_outcomes_stable=int(stable), sensitivity_eligible=int(accepted),
                         return_codes="/".join(str(c["rc"]) for c in runs[0]["checks"]),
                         fixed="/".join(str(c["fixed"]) for c in runs[0]["checks"]),
                         f2p="/".join(str(c["f2p"]) for c in runs[0]["checks"]),
                         p2p="/".join(str(c["stable"]) for c in runs[0]["checks"])))
        print(task_id, "sensitivity-eligible" if accepted else "rejected", flush=True)
    dump(OUT / "summary.json", {"tasks": list(TASKS), "rows": rows,
                                 "rule": "F2P fail-pass-fail, P2P all pass, complete target results, repeat-stable, unrelated full-suite return code ignored"})
    print("Sensitivity-eligible", sum(r["sensitivity_eligible"] for r in rows), "/", len(rows))


if __name__ == "__main__":
    main()
