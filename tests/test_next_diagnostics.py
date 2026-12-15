import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from next_diagnostics import classify


def test_classify_missing_dependency_as_environment_failure():
    row = {"eligible": False, "checks": [{"rc": 2,
        "diagnostic": "ModuleNotFoundError: No module named 'django'"}]}
    assert classify(row) == {
        "classification": "missing-dependency", "modules": "django",
        "evidence": "ModuleNotFoundError: No module named 'django'",
    }


def test_classify_archive_download_failure_separately():
    result = classify({"eligible": False, "error": "ChunkedEncodingError connection broken"})
    assert result["classification"] == "archive-acquisition-failure"


def test_classify_unresolved_import_and_contract_failures_without_calling_them_hard():
    collection = classify({"eligible": False, "checks": [{"rc": 4,
        "diagnostic": "ConftestImportFailure: pytest collection failed"}]})
    contract = classify({"eligible": False, "checks": [{"rc": 1,
        "diagnostic": "one expected test result differed"}]})
    assert collection["classification"] == "collection-or-import-failure"
    assert contract["classification"] == "tri-state-contract-failure"


def test_first_pass_is_not_counted_until_recheck_and_speed_gate_pass():
    first = {"eligible": True, "checks": [{"duration": 1.0}] * 3}
    assert classify(first)["classification"] == "awaiting-independent-recheck"
    assert classify(first, {"eligible": False})["classification"] == "independent-recheck-failure"
    second = {"eligible": True, "checks": [{"duration": 1.0}] * 3}
    assert classify(first, second)["classification"] == "strict-qualified"
    slow = {"eligible": True, "checks": [{"duration": 10.0}] * 3}
    assert classify(slow, slow)["classification"] == "slow-tests-excluded"


def test_final_qualification_keeps_sensitivity_separate_from_strict():
    first = {"eligible": False, "checks": []}
    final = {"eligible": "0", "reason": "gold-return-code"}
    assert classify(first, final=final, sensitivity=True)["classification"] == "sensitivity-only"
    assert classify(first, final=final)["classification"] == "reference-command-return-code"
    strict = {"eligible": "1", "reason": ""}
    assert classify(first, final=strict)["classification"] == "strict-qualified"
