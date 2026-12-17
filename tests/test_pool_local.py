"""Model-free contract tests for frozen local pool preparation."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))

import pool_controller as controller
from pool_freeze import choose, configs, stage
from pool_local import read, sha256, write_once
from pool_profile import profile
from mile import agent, sandbox, run


def sample(t):
    return dict(task=t,repo="demo/repo",reachability="all-changes-editable",
                observed_mixed_success=False,f2p=2,scope="medium",mean_seconds=1,
                source_delta_sha256="source"+t)


def raw(t):
    return dict(repo="demo/repo",base_commit=t,problem_statement="issue "+t,
                patch="+"+t,test_patch="+check "+t)


def test_dedup_holdout_and_cap_without_sampling():
    data = {t:raw(t) for t in "abcdef"}
    data["b"]["problem_statement"] = "Issue   a"
    data["c"]["patch"] = data["a"]["patch"]
    rows = [sample(t) for t in data]
    rows[3]["reachability"] = "projected-gold-failed"
    assert [r["task"] for r in choose(rows,data,set(),set(),1)] == ["a"]
    assert [r["decision"] for r in rows] == [
        "selected","duplicate","duplicate","unreachable","repository-cap","repository-cap"]
    assert choose(rows,data,{"demo/repo"},set()) == []
    assert all(r["decision"]=="holdout" for r in rows)


def test_identical_training_order_and_budget(tmp_path):
    spec = configs(["task-"+str(i) for i in range(105)])
    split = spec["split-pool-local.json"]
    a,b = (spec[f"pool-local-{arm}.json"] for arm in ("full","zero"))
    assert a["lam"] == .2 and b["lam"] == 0 and dict(a,lam=0)==b
    assert split["eval"] == []
    for cfg in [a,b]:
        assert run.training_rounds(cfg,split,tmp_path)==[list(enumerate(split["train"]))]
        assert cfg["max_updates"] >= 105 and cfg["k"]==6 and cfg["turns"]==15


def test_profile_restores_controller_on_failure(monkeypatch,tmp_path):
    monkeypatch.setenv("HOME",str(tmp_path))
    (tmp_path/".local/share/swe-mile-next-async1/deps").mkdir(parents=True)
    saved = agent.ROOT, agent.CACHE, sandbox.CACHE, agent.run_tests, sandbox.run_tests
    with pytest.raises(ValueError,match="interrupt"):
        with profile("swe-mile-next-async1",tmp_path):
            assert agent.ROOT==tmp_path and sandbox.CACHE==agent.CACHE
            assert agent.run_tests is sandbox.run_tests
            with pytest.raises(RuntimeError,match="mix"):
                with profile("swe-mile-next-async1"):
                    pass
            raise ValueError("interrupt")
    assert saved == (agent.ROOT,agent.CACHE,sandbox.CACHE,agent.run_tests,sandbox.run_tests)


@pytest.mark.parametrize("rc,missing,solved",[(1,["x"],False),(139,[],False),(1,[],True)])
def test_incomplete_grade_does_not_enter_training(monkeypatch,rc,missing,solved):
    result = dict(rc=rc,missing=missing,solved=solved,log_sha256="abc")
    monkeypatch.setattr(sandbox,"grade",lambda *args:result)
    with pytest.raises(sandbox.EnvironmentError):
        controller.checked_grade(None,None)


def test_staging_never_overwrites(tmp_path,monkeypatch):
    monkeypatch.setattr("pool_freeze.ROOT",tmp_path)
    monkeypatch.setattr("pool_freeze.OVERLAY",tmp_path/"overlay")
    p = tmp_path/"sample.json"
    write_once(p,{"x":1})
    with pytest.raises(RuntimeError):
        write_once(p,{"x":2})
    rows = [dict(task="t",inputs=[dict(path=p.name,sha256=sha256(p))]*3)]
    stage(rows)
    stage(rows)
    out = tmp_path/"overlay/data/raw/t.json"
    out.write_text("{}")
    with pytest.raises(ValueError,match="conflict"):
        stage(rows)
    assert read(out)=={} and read(p)=={"x":1}


def test_launch_requires_explicit_worker_and_budget(monkeypatch):
    monkeypatch.delenv("MILE_WORKER",raising=False)
    monkeypatch.delenv("MILE_STOP_AT",raising=False)
    with pytest.raises(RuntimeError,match="deadline"):
        controller.launch("zero",{})
