import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from next_requalify import target_contract


def example():
    f2p = "test_bug"
    p2p = "test_stable"
    return {"checks": [
        dict(phase="base", rc=1, missing=[], fixed=0, f2p=1, stable=1, p2p=1,
             results={f2p: "FAILED", p2p: "PASSED"}),
        dict(phase="gold", rc=1, missing=[], fixed=1, f2p=1, stable=1, p2p=1,
             results={f2p: "PASSED", p2p: "PASSED"}),
        dict(phase="reset", rc=1, missing=[], fixed=0, f2p=1, stable=1, p2p=1,
             results={f2p: "FAILED", p2p: "PASSED"}),
    ]}, {"FAIL_TO_PASS": [f2p], "PASS_TO_PASS": [p2p]}


def test_unrelated_suite_failure_does_not_hide_repeatable_target_contract():
    result, task = example()
    assert target_contract(result, task)


def test_missing_target_test_rejects_sensitivity_qualification():
    result, task = example()
    result["checks"][1]["results"].pop("test_bug")
    result["checks"][1]["missing"] = ["test_bug"]
    assert not target_contract(result, task)
