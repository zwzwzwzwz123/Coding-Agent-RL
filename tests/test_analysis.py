"""Reporting invariants. Synthetic rows here never contribute to experiment results."""
import json
from pathlib import Path
import sys
import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from aggregate import compare_rows, reduce_panel, sign_test
from compare import score, paired
from optimization import inspect_update, credit_sign


def make_row(task, passed):
    return dict(task=task, passed=passed, seconds=1,
                summary=dict(generated=100,turns=5,edits=2,invalid=0,tool_errors=1,stops={"submit":1}))


def test_rates_and_pairing():
    a = [make_row("r__one-1",[1,0,0,0]), make_row("r__two-2",[0,0,0,0])]
    b = [make_row("r__one-1",[0,0,0,0]), make_row("r__two-2",[0,1,1,1])]
    summary = score([*a, {"task":"r__three-3", "environment_error":"timeout"}])
    assert summary["first_rate"] == summary["any_rate"] == 0.5
    assert summary["avg_rate"] == 0.125
    assert reduce_panel(b)["first_rate"] == 0
    x = compare_rows(a,b)
    assert x["delta_avg"] == 0.25
    assert x["more"] == x["less"] == 1
    assert x["tied"] == 0
    assert x["gain_any"] == ["r__two-2"] and x["lost_any"] == ["r__one-1"]
    assert x["paired_interval"] == [-0.25,0.75]
    assert x["repo_macro_delta"] == 0.25
    assert x["leave_one_repo_out"] == {"r__one":0.75,"r__two":-0.25}
    assert sign_test(0,0) == sign_test(1,1) == 1
    assert sign_test(0,5) == 0.0625
    with pytest.raises(AssertionError):
        paired(a,list(reversed(b)))


def test_frozen_comparisons():
    def config(name):
        return json.loads((ROOT/"configs"/(name+".json")).read_text())
    full = config("full")
    assert config("noback") == dict(full, lam=0)
    assert config("guided") == dict(full, scaffold="guided")
    assert config("extra") == dict(full, split="configs/split-extra.json")
    assert config("guided-extra") == dict(config("extra"), scaffold="guided")
    assert config("replica") == dict(full, seed=161803, stable_train_timings=True)
    assert config("replica-noback") == dict(config("replica"), lam=0)
    a,b = config("split-v1"),config("split-extra")
    parts = [a["train"], a["eval"], b["train"], b["eval"]]
    assert len(set(sum(parts,[]))) == sum(map(len,parts))
    assert not {k.rsplit("-",1)[0] for k in a["train"]+b["train"]} & {k.rsplit("-",1)[0] for k in a["eval"]+b["eval"]}


def test_recompute_token_weighted_ppo_loss():
    group = {"task":"t", "trajectories":[{"steps":[
        {"output_ids":[1,2,3], "advantage":1., "credit":{"backward":.03}},
        {"output_ids":[4], "advantage":-1., "credit":{"backward":0.}}]}]}
    first = dict(epoch=1, grad_norm=.1, ratio_mean=1., mean_abs_logp_delta=0.,
                 clipped_fraction=0., kl=.1, loss=-.4999)
    audit = dict(epochs=[first], trained_tokens=4, turns=2)
    cfg = dict(epochs=1, lam=.2, kl=.001)
    r = inspect_update(group, audit, cfg)
    assert r["abs_error"] < 1e-10 and r["affected_tokens"] == 3
    with pytest.raises(AssertionError):
        inspect_update(group, audit, dict(cfg, lam=0))
    first["loss"] = .0001  # Incorrect: equal weight for each action.
    with pytest.raises(AssertionError):
        inspect_update(group, audit, cfg)


def test_credit_cancellation_is_distinct_from_reversal():
    # Near-zero difference from the real Amaranth edit, a genuine PyPika
    # reversal, then a synthetic cancellation of the post-credit advantage.
    cases = [(64,-.032399999999999984,-.032400000000000005),
             (25,.015243999999999949,.03524400000000001),
             (2,1e-17,.01)]
    assert cases[0][1] - cases[0][2] > 0
    steps = [dict(output_ids=[0]*n,advantage=a,credit=dict(backward=b)) for n,a,b in cases]
    tokens = sum(n for n,_,_ in cases)
    loss = -sum(n*a for n,a,_ in cases)/tokens
    audit = dict(epochs=[dict(epoch=1,grad_norm=.1,ratio_mean=1.,mean_abs_logp_delta=0.,
                             clipped_fraction=0.,kl=0.,loss=loss)],trained_tokens=tokens,turns=3)
    stats = inspect_update(dict(trajectories=[dict(steps=steps)]),audit,dict(lam=.2,kl=.001,epochs=1))
    assert (stats["from_zero_tokens"],stats["flipped_tokens"],stats["to_zero_tokens"]) == (64,25,2)
    assert credit_sign(1e-12) == credit_sign(-1e-12) == 0
    with pytest.raises(ValueError):
        credit_sign(float("nan"))
