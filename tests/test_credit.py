import json
import math
import pytest

from mile.agent import Agent, load_task
from mile.credit import process_credit, outcome, assign_group
from mile.sandbox import ROOT, grade, apply_patch

TASK_ID = "kayak__pypika-96"


@pytest.fixture
def actor():
    a = Agent(load_task(TASK_ID))
    try:
        yield a
    finally:
        a.close()


def test_increment_and_regression(actor):
    """Controlled trajectory, separate from policy samples. Real files and tests."""
    base = grade(actor.task, actor.repo)
    assert base["fixed"] == 0 and base["stable"] == 36
    path = "pypika/enums.py"
    steps = [
        actor.act(json.dumps({"tool":"search", "query":"JoinType"})),
        actor.act(json.dumps({"tool":"read_file", "path": path, "start":42})),
        actor.act(json.dumps({"tool":"read_file", "path": path, "start":42})),
        actor.act("bad format"),
        actor.act(json.dumps(dict(tool="edit_file",path=path,old="outer = 'OUTER'",
            new="outer = 'OUTER'\n    left_outer = 'LEFT OUTER'\n    right_outer = 'RIGHT OUTER'\n    full_outer = 'FULL OUTER'"))),
        actor.act(json.dumps(dict(tool="edit_file",path=path,old="left = 'LEFT'",new="left = 'LEFT_WRONG'"))),
        actor.act('{"tool":"submit"}')]
    assert steps[4]["probe"]["solved"]
    assert steps[5]["probe"]["fixed"] == 3 and steps[5]["probe"]["stable"] < 36
    assert not steps[5]["probe"]["solved"]
    assert "test_left_outer_join" not in steps[4]["observation"]
    rewards = process_credit(actor.task, base, steps)
    no = process_credit(actor.task, base, steps, 0)
    # Independent implementation of the paper's equations, for validation only.
    delta = [0.01, 0.04, 0, 0, 0.2, -0.2*(0.1+0.5*(1-steps[5]["probe"]["stable"]/36)), 0]
    fmt = [0,0,0,-1,0,0,0]
    for t, (r, n) in enumerate(zip(rewards, no)):
        backward = 0.2*sum(0.9**(u-t)*delta[u] for u in range(t+1, len(steps)))
        assert r["delta"] == n["delta"] == pytest.approx(delta[t])
        assert r["fmt"] == n["fmt"] == fmt[t]
        assert r["backward"] == pytest.approx(backward)
        assert n["backward"] == 0
        assert r["process"] == pytest.approx(delta[t]+backward+0.25*fmt[t])
        assert n["process"] == pytest.approx(delta[t]+0.25*fmt[t])
    assert sum(delta) == pytest.approx(0.05+rewards[-1]["veri"]*0.2)
    assert outcome(True, "turns", steps[:6]) == pytest.approx(5/6)
    assert outcome(False, "submit", steps) == 0
    assert outcome(True, "submit", steps) == 1
    (ROOT / "logs/credit-proof.json").write_text(json.dumps({
        "source":"controlled integration check, no policy sampling", "instance": TASK_ID,
        "F2P": [s["probe"]["fixed"] for s in steps if "probe" in s],
        "P2P": [s["probe"]["stable"] for s in steps if "probe" in s],
        "full":rewards, "lambda_zero":no, "paper_delta":delta}, indent=2))


def test_bad_requests_and_isolation(actor):
    for name in ["../../etc/passwd", "/etc/passwd", "pypika/tests/test_joins.py", "new.py"]:
        assert not actor.act(json.dumps(dict(tool="edit_file",path=name,old="a",new="b")))["ok"]
    assert not actor.act('{"tool":"execute_bash","command":"pytest -p bad"}')["ok"]
    assert not actor.act('{"tool":"read_file","path":"missing"}')["exposures"]
    assert not actor.act('{"tool":"search","query":"test_left_outer_join"}')["exposures"]
    assert all("test_left_outer_join" not in m["content"] for m in actor.messages)
    assert "36 passed" in actor.public_test("pytest pypika/tests/test_joins.py")
    assert "test_left_outer_join" not in (actor.repo / "pypika/tests/test_joins.py").read_text()


def test_rloo():
    attempts = [dict(task="x", reward=v, steps=[dict(credit={"process": 0.1})]) for v in (0,1,0,1)]
    assert assign_group(attempts) == "mixed"
    assert [a["rloo"] for a in attempts] == pytest.approx([-2/3,2/3,-2/3,2/3])
    assert attempts[0]["steps"][0]["advantage"] == pytest.approx(0.1-2/3)
    assert assign_group(attempts[1::2]) == "easy"
    assert assign_group(attempts[::2]) == "hard"


def test_split():
    split = json.loads((ROOT / "configs/split-v1.json").read_text())
    assert not set(split["train"]) & set(split["eval"])
    assert not {load_task(i)["repo"] for i in split["train"]} & {load_task(i)["repo"] for i in split["eval"]}
    for i in split["train"] + split["eval"]:
        audit = json.loads((ROOT / f"data/qualification/{i}.json").read_text())
        assert audit["eligible"]
        assert [x["solved"] for x in audit["checks"]] == [False, True, False]
