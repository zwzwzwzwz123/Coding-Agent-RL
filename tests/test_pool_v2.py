"""CPU-only checks for the v2 release and training wrapper. Never instantiate a policy."""
import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mile import agent, run, sandbox
import v2_controller as controller
import v2_freeze as freeze
from v2_limits import fits, subset
from v2_replay import edit_sequence
from v2_local import write_once, read, sha256

def entry(n,repo,scope="medium",updated=False):
    return dict(task=str(n),repo=repo,scope=scope,updated_in=["scale-full"] if updated else [],
                history={},mean_seconds=1,f2p=1,tool_budget=dict(edits=2))

def test_stratification_preserves_repo_and_history():
    rows=[entry(1,"a","compact",True),entry(2,"a","compact"),entry(3,"b"),entry(4,"b"),entry(5,"c")]
    rows[2]["history"]={"pilot":{"mixed":1}}
    result=freeze.arm_order(rows,size=3)
    assert [r["task"] for r in result]==["1","3","5"]

def test_common_config_and_seed_order(tmp_path):
    ids=["task"+str(i) for i in range(200)]
    cfg=freeze.configs(ids)
    full,zero=(cfg[f"pool-v2-{a}.json"] for a in ("full","zero"))
    assert full["lam"]==.2 and dict(full,lam=0)==zero
    for c in (full,zero):
        assert c["seed"]==314159 and c["max_updates"]==200
        assert run.training_rounds(c,cfg["split-pool-v2.json"],tmp_path)==[list(enumerate(ids))]
    with pytest.raises(AssertionError):freeze.configs(ids[:-1]+ids[:1])

def test_budget_includes_eos_and_full_generation_reserve():
    q=dict(edits=12,tokens={"replies":[767]*15,"prompts":[9472]*15})
    assert fits(q)
    q["tokens"]["prompts"][2]+=1
    assert not fits(q)
    q["tokens"]["prompts"][2]-=1
    q["tokens"]["replies"][3]+=1
    assert not fits(q)
    assert not fits(dict(q,edits=13))

def test_edit_calls_are_exact_and_hunks_unchanged():
    before="alpha\nbeta\nalpha\n"
    after="alpha\nnew\nalpha\nextra\n"
    result=before
    for raw in edit_sequence("file.py",before,after):
        d=json.loads(raw)
        assert d["tool"]=="edit_file" and result.count(d["old"])==1
        result=result.replace(d["old"],d["new"],1)
    assert result==after
    fragment="diff --git a/f.py b/f.py\n--- a/f.py\n+++ b/f.py\n"
    a="@@ -1 +1 @@\n-a\n+A\n"
    b="@@ -10 +10 @@\n-b\n+B\n"
    assert subset(fragment+a+b,{"f.py":[10]})==fragment+b
    with pytest.raises(KeyError):subset(fragment+a,{"f.py":[10]})

def test_reject_missing_targets(monkeypatch):
    monkeypatch.setattr(sandbox,"grade",lambda *_:dict(rc=1,missing=["f"],solved=False,log_sha256="x"))
    with pytest.raises(sandbox.EnvironmentError):controller.checked_grade(None,None)

def test_overlay_never_replaces_existing_files(tmp_path,monkeypatch):
    monkeypatch.setattr(freeze,"ROOT",tmp_path)
    monkeypatch.setattr(freeze,"OVERLAY",tmp_path/"out")
    raw=tmp_path/"x.json"
    write_once(raw,dict(immutable=True))
    obj=dict(path="x.json",sha256=sha256(raw))
    rows=[dict(task="id",inputs=[obj]*3)]
    freeze.stage(rows)
    freeze.stage(rows)
    with pytest.raises(RuntimeError):write_once(raw,dict(immutable=False))
    path=freeze.OVERLAY/"data/raw/id.json"
    path.write_text("{}")
    with pytest.raises(ValueError):freeze.stage(rows)
    assert read(raw)==dict(immutable=True)

def test_entry_rejects_wrong_order_and_no_credentials(monkeypatch):
    monkeypatch.delenv("MILE_WORKER",raising=False)
    monkeypatch.delenv("MILE_STOP_AT",raising=False)
    with pytest.raises(RuntimeError):controller.launch("full",{})
    cfg=dict(k=6,seed=314159)
    group=controller.group_for({"t":dict(group_seed=314159)},cfg)
    for args in [("t",5,True,cfg,314159),("t",6,True,cfg,314160),("x",6,True,cfg,314159),
                 ("t",6,False,cfg,314159),("t",6,True,dict(cfg,lam=.2),314159)]:
        with pytest.raises(ValueError):group(None,*args)

def test_group_uses_exact_arm_and_restores_context(tmp_path,monkeypatch):
    from contextlib import contextmanager
    active=[]
    @contextmanager
    def enter(row):
        active.append(row["task"])
        try:yield
        finally:active.pop()
    def offline(*args):
        assert active==["t"] and args[0] is None and args[2:4]==(6,True)
        return True
    cfg=dict(k=6,seed=314159)
    monkeypatch.setattr(controller,"enter",enter)
    monkeypatch.setattr(agent,"roll_group",offline)
    group=controller.group_for({"t":dict(task="t",group_seed=314159)},cfg)
    assert group(None,"t",6,True,cfg,314159)
    assert not active

def test_legacy_paths_are_isolated():
    import pool_freeze
    import pool_proof
    assert pool_freeze.FINAL!=freeze.FINAL and pool_freeze.OVERLAY!=freeze.OVERLAY
    assert pool_proof.PROOF.parent.name=="pool-local"
    assert pool_freeze.PROOF==pool_proof.PROOF
