import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_pilot
from next_pilot import select_pilot
from next_pilot_analysis import group_features, write_feature_tables


def test_pilot_selector_is_deterministic_and_keeps_repo_diversity():
    rows = [
        {"task": f"t{i}", "repo": f"repo{i}", "cohort": "retained", "eligible": "1"}
        for i in range(4)
    ]
    assert select_pilot(rows, 3, 17) == select_pilot(rows, 3, 17)
    assert len({r["repo"] for r in select_pilot(rows, 3, 17)}) == 3


def test_pilot_selector_skips_duplicate_repositories_across_cohorts():
    rows = [
        {"task": "a1", "repo": "shared", "cohort": "retained", "eligible": "1"},
        {"task": "a2", "repo": "shared", "cohort": "prior-easy", "eligible": "1"},
        {"task": "b", "repo": "other", "cohort": "retained", "eligible": "1"},
        {"task": "c", "repo": "third", "cohort": "prior-hard-or-conflict", "eligible": "1"},
    ]
    selected = select_pilot(rows, 3, 17)
    assert len(selected) == 3
    assert len({r["repo"] for r in selected}) == 3


def test_selector_rejects_sensitivity_or_unqualified_candidates():
    row = {"task": "t", "repo": "repo", "cohort": "strict", "eligible": "0"}
    try:
        select_pilot([row], 1, 1)
    except ValueError as exc:
        assert "non-strict" in str(exc)
    else:
        raise AssertionError("unqualified task entered pilot")


def test_strict_task_loader_reads_csv_and_excludes_sensitivity(tmp_path, monkeypatch):
    monkeypatch.setattr(next_pilot, "ROOT", tmp_path)
    folder = tmp_path / "results/next-pool"
    folder.mkdir(parents=True)
    (folder / "x-summary.json").write_text(json.dumps({"eligible": ["strict-task"]}))
    with (folder / "x-qualification.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=["task", "repo", "cohort", "eligible"])
        writer.writeheader()
        writer.writerows([
            {"task": "strict-task", "repo": "repo-a", "cohort": "retained", "eligible": "1"},
            {"task": "sensitivity-task", "repo": "repo-b", "cohort": "sensitivity", "eligible": "0"},
        ])
    assert [r["task"] for r in next_pilot.strict_tasks("x")] == ["strict-task"]


def test_group_features_separate_reward_progress_and_reference_behavior():
    group = {"task": "repo__pkg-1", "seconds": 12.5, "trajectories": [
        {"solved": True, "steps": [
            {"tool": "read_file", "exposures": [["pkg/core.py", "read"]], "changed": []},
            {"tool": "edit_file", "exposures": [], "changed": ["pkg/core.py"]},
        ]},
        {"solved": False, "steps": [
            {"tool": "search", "exposures": [["pkg/core.py", "search"]], "changed": []},
        ]},
    ]}
    trajectories = [
        {"solved": 1, "ever_fixed": 1, "partial_f2p": 0, "max_f2p": 1.0, "edit_checks": 1, "public_green": 1},
        {"solved": 0, "ever_fixed": 0, "partial_f2p": 0, "max_f2p": 0.0, "edit_checks": 0, "public_green": 0},
    ]
    result = group_features(group, ["pkg/core.py"], trajectories)
    assert result["terminal_reward_difference"] == 1
    assert result["any_reference_read"] == 1
    assert result["any_reference_search"] == 1
    assert result["any_reference_modified"] == 1
    assert result["any_reference_read_and_modified"] == 1
    assert result["public_green_trajectories"] == 1
    assert result["seconds"] == 12.5


def test_feature_tables_keep_environment_errors_separate(tmp_path):
    tasks = [
        {"task": "good", "environment_stable": 1, "successes": 1},
        {"task": "bad", "environment_stable": 0, "environment_error": "sandbox launch"},
    ]
    write_feature_tables(tmp_path, tasks, [{"task": "good", "solved": "1 0"}])
    with (tmp_path / "task-features.csv").open(newline="", encoding="utf8") as f:
        rows = {r["task"]: r for r in csv.DictReader(f)}
    assert rows["good"]["environment_error"] == ""
    assert rows["bad"]["environment_error"] == "sandbox launch"
