"""No model, worker or training run. Fixed scripted tool calls in temporary directories."""
import copy
import gzip
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mile import agent, credit, guided, run, sandbox, target_identity, validity as v, verified_rollout as VR
from pool_local import ROOT, read
from v2_freeze import FINAL
from verified_release import RELEASE, EXCLUDED, load_release, config_path
from v2_pathcheck import calls_for
import verified_controller as controller

TASK={"instance_id":"test","FAIL_TO_PASS":["f"],"PASS_TO_PASS":["p"]}
BASE=dict(rc=1,results={"f":"FAILED","p":"PASSED"},fixed=0,stable=1,f2p=1,p2p=1,
          missing=[],duration=.1,diagnostic="",log_sha256="0"*64,solved=False)
ABORT=dict(BASE,rc=2,results={"f":"MISSING","p":"MISSING"},missing=["f","p"],stable=0,
           diagnostic='E     File "/repo/x.py", line 1\nE   SyntaxError: invalid syntax\nInterrupted: 1 error during collection')
FROZEN_ID="pycqa__flake8-1642"


def test_baseline_fails_closed():
    v.require_base(TASK,BASE,BASE)
    with pytest.raises(RuntimeError):
        v.require_base(TASK,ABORT,BASE)
    with pytest.raises(RuntimeError):
        v.require_base(TASK,dict(BASE,rc=0),BASE)
    with pytest.raises(ValueError):
        v.contract_error(dict(TASK,PASS_TO_PASS=["f"]),BASE)


@pytest.mark.parametrize("change,expected",[
    (dict(stable=0),"summary_mismatch"),(dict(rc=0),"exit_result_conflict"),
    (dict(rc=137),"infrastructure"),(dict(rc=-9),"infrastructure"),
    (dict(diagnostic="PermissionError: denied"),"infrastructure"),
    (dict(duration=float("nan")),"malformed_evidence"),
    (dict(duration=False),"malformed_evidence"),(dict(fixed=False),"summary_mismatch"),
    (dict(results={"f":["FAILED"],"p":"PASSED"}),"untested_or_ambiguous_status"),
    (dict(identity_error="member_count"),"ambiguous_targets"),
    (dict(results={"f":"SKIPPED","p":"PASSED"}),"untested_or_ambiguous_status"),
    (dict(results={"bad":"FAILED","p":"PASSED"}),"target_set"),
    (dict(missing=["p"]),"summary_mismatch"),(dict(solved=True),"summary_mismatch")
])
def test_no_bad_or_missing_labels(change,expected):
    assert v.contract_error(TASK,dict(BASE,**change))==expected


@pytest.mark.parametrize("version",["3.8","3.9","3.10"])
def test_compile_only_in_actual_sandbox(version):
    # A deliberate exception proves that compile does not execute the supplied source.
    assert v.syntax_check("raise RuntimeError('must not execute')",version)==("OK",0)
    assert v.syntax_check("a = }",version)==("SyntaxError",1)
    assert v.syntax_check("x = 0\n    y = 1",version)==("IndentationError",2)
    assert v.probe_evidence(TASK,ABORT,"x.py","x = 0","x = }",version)["kind"]=="model_syntax"


def test_no_string_only_attribution(monkeypatch):
    def check(**kw):
        return v.probe_evidence(TASK,dict(ABORT,**kw),"x.py","x = 0","x = 1","3.10")["kind"]
    assert check()=="unattributed_abort"  # traceback without a real syntax error
    assert check(diagnostic=ABORT["diagnostic"].replace("x.py","wrong.py"))=="unattributed_abort"
    assert check(diagnostic=ABORT["diagnostic"].replace("SyntaxError","TypeError"))=="unattributed_abort"
    assert check(diagnostic=ABORT["diagnostic"].replace("SyntaxError","ModuleNotFoundError"))=="unattributed_abort"
    assert check(rc=1)=="unexplained_missing"
    assert check(results={"f":"MISSING","p":"PASSED"},missing=["f"],stable=1)=="partial_collection"
    assert check(diagnostic=ABORT["diagnostic"]+"\nMemoryError")=="infrastructure"
    def timeout(*args):
        raise subprocess.TimeoutExpired("compile",6)
    monkeypatch.setattr(v,"syntax_check",timeout)
    assert check()=="infrastructure"
    with pytest.raises(ValueError):
        v.score_attempt(TASK,BASE,{"validity":{"eligible":False}},.2)


def attempt(steps,final,files):
    return dict(task="test",steps=steps,final=final,state=agent.hashes(files))


def edit(old,new,probe):
    return dict(changed=["x.py"],valid=True,ok=True,tool="edit_file",
                text=json.dumps(dict(tool="edit_file",path="x.py",old=old,new=new)),
                before=agent.hashes({"x.py":old}),after=agent.hashes({"x.py":new}),probe=probe)


def test_state_identity_drift_and_nonrecoverable_gap():
    base={"x.py":"x = 0"}
    bad=edit("x = 0","x = }",ABORT)
    fix=edit("x = }","x = 0",BASE)
    a=attempt([bad,fix],BASE,base)
    assert v.inspect_attempt(TASK,BASE,a,base)["eligible"]
    a["steps"][0]["probe"]=dict(ABORT,diagnostic="unknown error")
    assert not v.inspect_attempt(TASK,BASE,a,base)["eligible"]
    a["steps"][0]["probe"]=dict(environment_error="timeout")
    assert v.inspect_attempt(TASK,BASE,a,base)["category"]=="infrastructure"
    bad["probe"]=ABORT
    wrong=dict(BASE,solved=True,fixed=1,rc=0,results={"f":"PASSED","p":"PASSED"})
    a["final"]=wrong
    assert "terminal_drift" in v.inspect_attempt(TASK,BASE,a,base)["reasons"]
    fix["probe"]=wrong
    assert "state_drift" in v.inspect_attempt(TASK,BASE,a,base)["reasons"]
    fix["after"]="corrupt"
    with pytest.raises(ValueError):
        v.inspect_attempt(TASK,BASE,a,base)
    assert not v.inspect_attempt(TASK,BASE,attempt([],BASE,base),base)["eligible"]


def test_sibling_drift():
    def member(probe):
        return dict(steps=[edit("x = 0","x = 1",probe)],validity=dict(eligible=True,reasons=[]))
    a,b=member(BASE),member(dict(BASE,rc=0,results={"f":"PASSED","p":"PASSED"}))
    v.invalidate_conflicts([a,b])
    assert all(t["validity"]["reasons"]==["sibling_drift"] for t in (a,b))


def members(rewards):
    return [dict(task="t",slot=i,reward=r,validity=dict(eligible=r is not None),
                 steps=[dict(credit=dict(process=.02))]) for i,r in enumerate(rewards,1)]


def test_minimum_rloo_and_dynamic_filter():
    a=members([1,0,0,0,0,None])
    good,kind=v.decide(a)
    assert len(good)==5 and kind=="mixed"
    assert [r["rloo"] for r in good]==pytest.approx([1,-.25,-.25,-.25,-.25])
    assert sum(r["rloo"] for r in good)==pytest.approx(0)
    assert "rloo" not in a[-1] and "advantage" not in a[-1]["steps"][0]
    for n in range(5):
        batch=members(([1.]+[0.]*5)[:n]+[None]*(6-n))
        assert v.decide(batch)[1]=="insufficient_valid"
        assert all("rloo" not in r for r in batch)
    assert v.decide(members([0]*5+[None]))[1]=="hard"
    assert v.decide(members([1]*5+[None]))[1]=="easy"
    assert v.decide(members([1]*4+[.6,None]))[1]=="mixed"
    with pytest.raises(ValueError):
        v.decide(members([1,0]))
    batch=members([0]*4+[1,None])
    batch[0]["steps"][0]["credit"]["process"]=math.inf
    with pytest.raises(RuntimeError):
        v.decide(batch)


def test_unrun_never_clears_a_confirmed_p2p_regression():
    t=agent.load_task("kayak__pypika-96")
    base=read(ROOT/"data/scale/recheck"/(t["instance_id"]+".json"))["checks"][0]
    reg=copy.deepcopy(base)
    reg["results"][t["PASS_TO_PASS"][0]]="FAILED"
    reg["stable"]-=1
    hole=dict(base,rc=2,missing=list(base["results"]),stable=0,
              results=dict.fromkeys(base["results"],"MISSING"))
    def make(i,p):
        return dict(tool="edit_file",valid=True,ok=True,observation="Edited source.",changed=["pypika/enums.py"],
                    before=str(i),after=str(i+1),probe=p)
    path=[make(i,p) for i,p in enumerate([reg,hole,base])]
    credits=credit.process_credit(t,base,path,.2)
    assert credits[0]["veri"]<0 and credits[1]["veri"]==credits[0]["veri"]
    assert credits[1]["delta"]==0 and credits[-1]["veri"]==0
    assert sum(c["delta"] for c in credits)==pytest.approx(0)
    assert credits[1]["backward"]==pytest.approx(.2*.9*credits[-1]["delta"])


def test_authorization_and_profile_cleanup(monkeypatch):
    monkeypatch.delenv("MILE_WORKER",raising=False)
    monkeypatch.delenv("MILE_STOP_AT",raising=False)
    with pytest.raises(RuntimeError):
        controller.launch("full",{})
    original=guided.GuidedAgent,agent.grade
    with pytest.raises(RuntimeError):
        with VR.guided_training(TASK,BASE,{}):
            raise RuntimeError("failure before generation")
    assert original==(guided.GuidedAgent,agent.grade)
    with pytest.raises(ValueError):
        VR.make_recorder({},{},"h",None)(None,"task",6,False,{},0,None,None,None)


def fixture_calls(row):
    raw=read(ROOT/row["inputs"][0]["path"])
    path=ROOT/row["tool_budget"]["chosen"]
    with controller.enter(row),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as d:
        a=guided.GuidedAgent(raw,turns=15,train=False)
        try:
            call,=calls_for(row,a,read(path),path,d)
        finally:
            a.close()
    gold=json.loads(call)
    broken=dict(gold,new="}\n"+gold["new"])
    recovered=dict(gold,old=broken["new"])
    timeout=dict(gold,new=gold["new"]+"\n    # TEST_SIMULATE_TIMEOUT\n")
    finish=dict(tool="submit")
    return [[broken,recovered,finish],[broken,finish],[timeout,finish],[finish],[gold,finish],[finish]]


def test_real_profiles_scripted_six_slots_and_update_payload(tmp_path,monkeypatch):
    # One public fixture, live real shadow tests, fake token ids. No policy or optimizer.
    row=next(r for r in read(RELEASE/"manifest.json") if r["task"]==FROZEN_ID)
    calls=fixture_calls(row)
    paths=read(ROOT/row["proof"])["editable"]
    original=sandbox.grade
    def fail_once_per_target(task,repo):
        if "TEST_SIMULATE_TIMEOUT" in (repo/paths[0]).read_text():
            raise subprocess.TimeoutExpired("pytest",40)
        return original(task,repo)
    # Route through the normal grade for baseline. Inject just the synthetic shadow error.
    def scripted_shadow(task,repo):
        try:
            return fail_once_per_target(task,repo)
        except subprocess.TimeoutExpired:
            return {"environment_error":"TimeoutExpired"}
    monkeypatch.setattr(VR,"shadow",scripted_shadow)
    histories=[]
    for arm in ("full","zero"):
        work=tmp_path/arm
        work.mkdir()
        cfg=read(config_path(arm))
        # Use the real task seed and index with a one-element offline test iterator.
        def fixture_order(*args,**kwargs):
            return [[(row["index"],FROZEN_ID)]]
        monkeypatch.setattr(run,"training_rounds",fixture_order)
        seen=[]
        payloads=[]
        def scripted(op,**kw):
            if op=="reset":
                return {"policy":"fixture"}
            if op=="sample":
                turn=kw["seed"]-row["group_seed"]
                active=[(i,c) for i,c in enumerate(calls,1) if len(c)>turn]
                assert len(kw["messages"])==len(active)
                seen.extend(kw["messages"])
                return [dict(text=json.dumps(c[turn]),prompt_ids=[1],output_ids=[i]*i,
                             policy="fixture",sample_seed=kw["seed"],truncated=False) for i,c in active]
            assert op=="update"
            payloads.append(kw["items"])
            return dict(policy_before="fixture",policy="new-fixture")
        manifest={FROZEN_ID:row}
        with controller.instrument(manifest,cfg,"fixture",arm):
            run.train(scripted,cfg,{"train":[FROZEN_ID]},work,"fixture-"+arm)
        assert len(payloads)==1
        items=payloads[0]
        assert {s["output_ids"][0] for s in items}=={1,2,4,5,6}
        assert all(set(s)=={"prompt_ids","output_ids","advantage","policy"} for s in items)
        public=json.dumps(seen)
        assert "test_find_config_ignores_unknown_homedir" not in public
        assert "SyntaxError" not in public and "TimeoutExpired" not in public
        path,=work.glob("train-*.json.gz")
        g=VR.read_record(path,{"protocol":"fixture"})
        assert len(g["baseline_recheck_sha256"])==64
        cached=VR.make_recorder({FROZEN_ID:row},cfg,"fixture",controller.enter)
        again=cached(None,FROZEN_ID,6,True,cfg,row["group_seed"],work,path.name[:-8],"fixture")
        assert again["validity"]==g["validity"] and "quarantine" not in again
        with pytest.raises(RuntimeError):
            VR.read_record(path,{"protocol":"different"})
        with pytest.raises(FileExistsError):
            VR.store_once(path,g)
        assert g["validity"]["eligible"]==5 and g["resolution"]=="mixed"
        assert g["validity"]["update_tokens"]==sum(len(s["output_ids"]) for s in items)
        assert g["quarantine"][0]["slot"]==3 and "reward" not in g["quarantine"][0]
        assert g["quarantine"][0]["validity"]["category"]=="infrastructure"
        fixed,bad,*_=g["trajectories"]
        assert fixed["reward"]==1 and bad["reward"]==0
        assert fixed["validity"]["category"]==bad["validity"]["category"]=="model_syntax"
        assert fixed["steps"][0]["credit"]["delta"]==0
        assert fixed["steps"][0]["credit"]["backward"]==pytest.approx(.9*.2*cfg["lam"])
        assert bad["rloo"]<0 and sum(r["rloo"] for r in g["trajectories"])==pytest.approx(0)
        assert "quarantine" not in read(work/"train.json")[0]
        path.write_bytes(b"test tamper in pytest temp directory")
        with pytest.raises(RuntimeError):
            VR.read_record(path,{})
        histories.append(g)
    assert histories[0]["validity"]==histories[1]["validity"]
    assert histories[0]["summary"]==histories[1]["summary"]
    assert all(s["credit"]["backward"]==0 for r in histories[1]["trajectories"] for s in r["steps"])


def test_position_preserving_release_and_reserve_filter():
    old=read(FINAL/"candidates.json")
    new=read(RELEASE/"candidates.json")
    schedule=load_release()
    assert set(old["order"])-set(new["order"])==set(EXCLUDED)
    assert list(schedule)==new["train"] and len(schedule)==200
    assert len(new["reserve"])==8 and not set(new["reserve"])&set(schedule)
    cfg=[controller.config_for(arm,schedule) for arm in controller.ARMS]
    assert dict(cfg[0],lam=0)==cfg[1]
    assert sum(a==b for a,b in zip(old["train"],schedule,strict=True))==190
    for i,t in enumerate(schedule):
        assert schedule[t]["group_seed"]==cfg[0]["seed"]+100*i
        assert t==old["train"][i] or t in old["reserve"]
    with pytest.raises(ValueError):
        controller.config_for("full",dict(reversed(list(schedule.items()))))
    with pytest.raises(ValueError):
        config_path("base")


def test_full_names_fail_closed_and_public_runner_untouched(monkeypatch):
    aliases={"p":["p first]","p second]"]}
    lines="FAILED f - AssertionError\nPASSED p first]\nPASSED p second]"
    target_identity.verify_log(lines,TASK,aliases)
    target_identity.verify_log(lines.replace("PASSED p second]","FAILED p second] - error"),TASK,aliases)
    with pytest.raises(ValueError,match="aggregate_conflict"):
        target_identity.verify_log(lines.replace("PASSED p first]","FAILED p first]"),TASK,aliases)
    with pytest.raises(ValueError,match="member_count"):
        target_identity.verify_log(lines.split("\nPASSED p second]")[0],TASK,aliases)
    with pytest.raises(ValueError,match="member_identity"):
        target_identity.verify_log(lines.replace("second","first"),TASK,aliases)
    with pytest.raises(ValueError,match="ambiguous_f2p"):
        target_identity.verify_log(lines,TASK,dict(aliases,f=["f A","f B"]))
    private=lambda *args,**kwargs:(1,lines,.1)
    monkeypatch.setattr(sandbox,"run_tests",private)
    public=agent.run_tests
    with target_identity.hidden_only(TASK,aliases):
        assert agent.run_tests is public
        assert sandbox.run_tests()[1]==lines
    with target_identity.hidden_only(TASK,{}),pytest.raises(target_identity.TargetConflict):
        sandbox.run_tests()
    assert sandbox.run_tests is private


def test_legacy_update_receipt_and_rejections():
    history=read(ROOT/"runs/scale-full/train.json")
    event=next(e for e in history if "audit" in e)
    with gzip.open(ROOT/"runs/scale-full"/(event["name"]+".json.gz"),"rt") as f:
        trace=json.load(f)
    audit=event["audit"]
    cfg=read(ROOT/"runs/scale-full/config.json")
    trace["validity"]={"update_tokens":audit["trained_tokens"]}
    controller.validate_audit(trace,audit,cfg,1)
    for change in (dict(trained_tokens=1),dict(step=0),dict(weight_delta_l2=0),
                   dict(max_reload_logp_error=.01),dict(policy_before="bad"),dict(masked_prompt_tokens=1)):
        with pytest.raises(RuntimeError):
            controller.validate_audit(trace,dict(audit,**change),cfg,1)


def test_fail_closed_stop_does_not_skip_group(tmp_path,monkeypatch):
    def factory(*args):
        def fail(*args):
            raise sandbox.EnvironmentError("baseline")
        return fail
    monkeypatch.setattr(VR,"make_recorder",factory)
    previous=run.record_group,run.Client,sys.argv
    with controller.instrument({},{},"p","full"):
        with pytest.raises(RuntimeError,match="repair"):
            run.record_group(None,"t",6,True,{},1,tmp_path,"fixture","initial")
    assert previous==(run.record_group,run.Client,sys.argv)
    assert not (tmp_path/"train.json").exists()
    assert json.loads((tmp_path/"events.jsonl").read_text())["event"]=="group_stopped"


def test_unidentified_runtime_error_does_not_become_syntax_or_success():
    result=dict(ABORT,diagnostic=ABORT["diagnostic"].replace("SyntaxError","TypeError"))
    broken=edit("x = 0","x = 1",result)
    fix=edit("x = 1","x = 0",BASE)
    initial={"x.py":"x = 0"}
    outcome=v.inspect_attempt(TASK,BASE,attempt([broken,fix],BASE,initial),initial)
    assert not outcome["eligible"] and outcome["category"]=="unknown"
    assert outcome["final_kind"]=="complete"
    assert outcome["events"][0]["exception"]=="TypeError"


def test_controller_end_to_end_without_model(tmp_path,monkeypatch):
    # A one-task copy in pytest storage. Neither the pinned schedule nor runs/ is written.
    row=next(r for r in read(RELEASE/"manifest.json") if r["task"]==FROZEN_ID)
    cfg=read(config_path("full"))
    row=dict(row,index=0,group_seed=cfg["seed"])
    split={"train":[FROZEN_ID],"eval":[]}
    data={FROZEN_ID:row}
    broken_and_fixed=fixture_calls(row)[0]
    scripts=[broken_and_fixed]+[[{"tool":"submit"}] for _ in range(5)]
    (tmp_path/cfg["split"]).parent.mkdir(parents=True)
    (tmp_path/cfg["split"]).write_text(json.dumps(split))
    config=tmp_path/"configuration.json"
    config.write_text(json.dumps(cfg))
    monkeypatch.setattr(controller,"config_path",lambda arm:config)
    monkeypatch.setattr(run,"ROOT",tmp_path)
    monkeypatch.setattr(controller,"ROOT",tmp_path)
    seen=[]
    class ScriptedClient:
        def __init__(self,root):
            self.ready=dict(policy="fixture",step=0,trainable=42,torch="cpu-fixture")
        def __call__(self,op,**kw):
            seen.append(op)
            if op=="reset":
                return dict(policy="fixture",step=0) if not kw["checkpoint"] else dict(policy="next",step=1)
            if op=="status":
                return {"step":1}
            if op=="sample":
                i=kw["seed"]-cfg["seed"]
                return [dict(text=json.dumps(c[i]),prompt_ids=[3,4],output_ids=[5],
                             policy="fixture",sample_seed=kw["seed"],truncated=False)
                        for c in scripts if len(c)>i]
            assert op=="update" and kw["epochs"]==2
            n=len(kw["items"])
            loss=-math.fsum(i["advantage"] for i in kw["items"])/n
            epochs=[dict(epoch=i,grad_norm=1.,loss=loss,kl=0.,clipped_fraction=0.,mean_abs_logp_delta=0.,
                         ratio_mean=1.) for i in (1,2)]
            return dict(policy="next",policy_before="fixture",trained_tokens=n,turns=n,
                        max_reload_logp_error=0.,masked_prompt_tokens=2*n,step=1,weight_delta_l2=.1,epochs=epochs)
        def close(self):
            pass
    monkeypatch.setattr(run,"Client",ScriptedClient)
    root=tmp_path/"runs"/controller.run_name("full")
    for _ in range(2):
        with controller.instrument(data,cfg,"fixture","full"):
            run.run_main()
        assert controller.check_history(root,data,cfg,"fixture")==1
    assert seen.count("update")==1 and seen.count("sample")==3
    assert seen.count("reset")==2 and seen.count("status")==2
    history=read(root/"train.json")
    history[0]["checkpoint"]="runs/other-arm/step-001"
    (root/"train.json").write_text(json.dumps(history))
    with pytest.raises(RuntimeError,match="checkpoint chain"):
        controller.check_history(root,data,cfg,"fixture")
