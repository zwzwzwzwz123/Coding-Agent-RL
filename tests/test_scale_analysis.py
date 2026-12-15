import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from dev_scale import ranking
from effective_delta import compare_factors, product
from training_diagnostics import extra_brace


def test_effective_weights_matched_to_dense_product():
    rng = np.random.default_rng(42)
    a,b,c,d = [rng.normal(size=shape) for shape in [(3,9),(11,3),(3,9),(11,3)]]
    dense_one, dense_two = b @ a, d @ c
    assert product((a,b),(c,d)) == pytest.approx(np.vdot(dense_one,dense_two))
    values = compare_factors({"x":(a,b)},{"x":(c,d)})
    assert values["distance"] == pytest.approx(np.linalg.norm(dense_one-dense_two))
    assert values["relative_to_full"] == pytest.approx(np.linalg.norm(dense_one-dense_two)/np.linalg.norm(dense_one))
    assert compare_factors({"x":(a,b)},{"x":(a*2,b/2)})["cosine"] == pytest.approx(1.)


def test_dev_tiebreak():
    base = dict(solved_attempts=3,solved_any=2,edited_complete_verdict=8,generated=600)
    assert ranking(dict(base,solved_attempts=4,solved_any=1)) > ranking(base)
    assert ranking(dict(base,solved_any=3,edited_complete_verdict=3)) > ranking(base)
    assert ranking(dict(base,edited_complete_verdict=9,generated=800)) > ranking(base)
    assert ranking(dict(base,generated=400)) > ranking(base)


def test_trailing_brace_count_only():
    assert extra_brace('{"tool":"search","query":"a"}}') == "search"
    assert extra_brace('{"tool":"search","query":"a"}') == ""
    assert extra_brace('{"tool":"search","query":"a"}} more') == ""

def test_training_rounds_are_locked(tmp_path,monkeypatch):
    import json
    import mile.run as runner
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    cfg = dict(paired_retries="retries.json",passes=2,seed=4332)
    split = dict(train=["a","b","c"],eval=["e"])
    assert runner.training_rounds(cfg,split,tmp_path,True) == [[(0,"a"),(1,"b"),(2,"c")]]
    plan = dict(train=split["train"],seed=4332,tasks=["c","a"])
    p = tmp_path/"retries.json"
    p.write_text(json.dumps(plan))
    assert runner.training_rounds(cfg,split,tmp_path)[1] == [(2,"c"),(0,"a")]
    p.write_text(json.dumps(dict(plan,tasks=["b"])))
    with pytest.raises(ValueError,match="changed"):
        runner.training_rounds(cfg,split,tmp_path)
    p.write_text(json.dumps(dict(plan,tasks=["e"])))
    with pytest.raises(ValueError,match="invalid"):
        runner.training_rounds(cfg,split,tmp_path)
    assert runner.training_rounds(dict(passes=2),split,tmp_path)[1] == [(0,"a"),(1,"b"),(2,"c")]


def test_scale_rank_is_symmetric():
    from scale_plan import priority
    a = dict(updated=True,best=1.,edited=5,easy=False)
    b = dict(updated=False,best=0.,edited=2,easy=False)
    partial = dict(b,best=.5)
    assert priority(a,b,3) == priority(b,a,3)
    assert priority(b,a,3) < priority(b,partial,3) < priority(a,a,3) < priority(b,b,3)
    assert priority(dict(b,easy=True),dict(b,easy=True),3)[0] == 5

def test_budget_guard_keeps_everything_else_fixed():
    import copy
    from scale_plan import configs
    from scale_eval import validate_design, normalized
    good = configs("focused", 5e-5, 6, 314159)
    validate_design(good)
    for key in ("scaffold", "seed", "eval_seed", "stable_test_timings", "eval_k", "eval_temperature"):
        bad = copy.deepcopy(good)
        bad["scale-short"][key] = "tampered"
        with pytest.raises(AssertionError):
            validate_design(bad)
    def message(n):
        return [{"role":"system","content":f"Use {n} turns."},{"role":"user","content":"keep 10 turns in issue"}]
    assert normalized(message(15),15) == normalized(message(10),10)
    with pytest.raises(AssertionError):
        normalized(message(15),10)


def test_cluster_resamples_whole_repositories():
    from scale_eval import cluster
    tasks = ["x__a-1","x__a-2","y__b-1"]
    def panel(rates):
        return [dict(task=t,passed=[v]) for t,v in zip(tasks,rates)]
    a = panel([0,1,0])
    assert cluster(a,a,1000)==[0.,0.]
    assert cluster(a,panel([1,0,1]),1000)==[0.,1.]
    with pytest.raises(AssertionError):
        cluster(a,list(reversed(a)),1000)

def test_horizon_decomposition_and_ablation():
    from horizon import components
    def step(nav,veri,delta,backward):
        return dict(credit=dict(nav=nav,veri=veri,delta=delta,backward=backward))
    steps=[step(1,0,.05,.2*(.9*.2-.81*.1)),step(1,1,.2,-.018),step(1,.5,-.1,0)]
    rows=list(components(steps,.2))
    assert rows[0][1][2] == pytest.approx(-.0162)
    assert rows[1][0][2] == pytest.approx(-.018)
    with pytest.raises(AssertionError):
        list(components(steps,0))


def test_elapsed_time_excludes_interleaved_work():
    from evidence import completed_seconds
    rows = [dict(event=name,time=f"2026-12-15T00:00:{second:02d}+08:00")
            for name,second in [("start",0),("start",5),("completed",20),("start",40),("completed",55)]]
    rows.insert(2,dict(task="training row"))
    assert completed_seconds(rows)==30


def test_progress_is_disjoint_and_repeat_tasks_are_not_double_counted():
    from scale_coverage import aggregate, path_status
    trajectory = dict(solved=False,steps=[])
    assert path_status(trajectory) == "never_changed"
    for fixed,solved,result in [(0,False,"no_f2p_progress"),(1,False,"partial_or_regressed"),(1,True,"lost_repair")]:
        trajectory["steps"].append(dict(probe=dict(fixed=fixed,solved=solved)))
        assert path_status(trajectory) == result
    assert path_status(dict(trajectory,solved=True)) == "solved"
    row = dict(task="a__repo-1",updated=1,trained=2,epoch=0,result="mixed")
    stats = aggregate([row, dict(row,epoch=1), dict(row,task="b__other-2",trained=4)])
    assert (stats["updated"], stats["independent_updated"], stats["trained"]) == (3,2,8)
    assert stats["inverse_token_concentration"] == pytest.approx(2)
    assert aggregate([])["largest_task_token_fraction"] is None


def test_second_evaluation_seed_retains_task_unit():
    from scale_repeat import joined, cost
    sample = dict(task="repo__x-1", policy="locked", seed=4, passed=[1,0,0,0], seconds=100)
    other = dict(sample,seed=5,passed=[0,0,1,1])
    initial = {"full":[sample]}
    assert joined(initial, {"full":[other]})["full"] == [dict(task=sample["task"],passed=sample["passed"]+other["passed"])]
    assert cost(initial) == (100,420)
    for bad in (sample, dict(other,policy="different"), dict(other,task="bad")):
        with pytest.raises(AssertionError):
            joined(initial,{"full":[bad]})


def test_interaction_uses_signed_paired_contrasts_and_excludes_missing_tasks():
    from scale_interaction import contrasts, threshold
    tasks = ["repo__a-1","repo__b-2","repo__c-3"]
    def arm(*passed):
        return {t:dict(seed=i, passed=[1]*n+[0]*(4-n)) for i,(t,n) in enumerate(zip(tasks,passed))}
    short = dict(base=arm(2,2,1),full=arm(0,4,0))
    long = dict(base=arm(1,3,0),full=arm(4,2))
    result, rows = contrasts(long,short,tasks,"base","full")
    assert result["common"] == 2 and result["intended"] == 3
    assert [r["interaction"] for r in rows] == [1.25,-.75]
    assert result["delta_avg"] == .25 and result["short_delta"] == 0
    assert result["more"] == result["less"] == 1 and "gain_any" not in result
    assert threshold([dict(seconds=20)]*32) == 1280
    long["full"][tasks[0]]["seed"] = 12
    with pytest.raises(AssertionError):
        contrasts(long,short,tasks,"base","full")
