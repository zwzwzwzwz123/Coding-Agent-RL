import json
import pytest

from mile.agent import load_task
from mile.credit import process_credit
from mile.focused import FocusedAgent, syntax_feedback
from mile.sandbox import grade
from mile.replay import replay_one


@pytest.fixture
def agent():
    a = FocusedAgent(load_task("kayak__pypika-96"), train=False)
    try:
        yield a
    finally:
        a.close()


PATH = "pypika/enums.py"


def edit(a, lo, hi, new, path=PATH):
    return a.act(json.dumps(dict(tool="edit_file",path=path,start=lo,end=hi,new=new)))


def read(a, start, end):
    return a.act(json.dumps(dict(tool="read_file",path=PATH,start=start,end=end)))


def outer(a):
    return next(i for i, line in enumerate(a.files[PATH].splitlines(), 1) if "outer = 'OUTER'" in line)


def test_new_syntax_never_executes_code():
    assert "syntax error" in syntax_feedback("if False\n  x = 0")
    assert not syntax_feedback('raise RuntimeError("never execute")\n')


def test_line_edits_are_visible_and_revision_bound(agent):
    n = outer(agent)
    original = agent.files[PATH]
    assert not edit(agent,n,n,"no")["ok"]
    assert read(agent,n,n)["ok"]
    assert not edit(agent,n,n+1,"no")["ok"]
    assert not edit(agent,True,True,"no")["ok"]
    assert not edit(agent,n,n,"no",path="pypika/tests/test_joins.py")["ok"]
    assert not edit(agent,n,n,"no",path="../" + PATH)["ok"]
    assert not agent.act(json.dumps(dict(tool="edit_file",path=PATH,old="outer",start=n,end=n,new="no")))["ok"]
    assert agent.files[PATH] == original
    ok = edit(agent,n,n,"    outer = 'OUTER'\n    left_outer = 'LEFT OUTER'")
    assert ok["ok"] and ok["changed"] == [PATH] and "probe" not in ok
    assert agent.files[PATH] == original.replace("outer = 'OUTER'", "outer = 'OUTER'\n    left_outer = 'LEFT OUTER'")
    assert not edit(agent,n,n,"no")["ok"]
    assert not agent.displayed[PATH]


def test_edit_requires_complete_display(agent):
    n = outer(agent)
    value = agent.files[PATH].splitlines()[n-1]
    agent.remember(PATH, f"{PATH} (100 lines)\n{n}: {value[:-1]}")
    assert not edit(agent,n,n,"no")["ok"]


def test_format_error_has_no_effect(agent):
    result = agent.act('{"tool":"search","query":"JoinType"}}')
    assert not result["valid"] and not result["ok"] and "brace" in result["observation"]
    assert not result["changed"] and result["exposures"] == []
    assert process_credit(agent.task,grade(agent.task,agent.repo),[result])[0]["fmt"] == -1
    read(agent,outer(agent),outer(agent))
    bad = edit(agent,outer(agent),outer(agent),"    outer = (")
    assert bad["ok"] and "syntax error" in bad["observation"] and "saved" in bad["observation"]


def test_edit_replay_and_credit():
    a = FocusedAgent(load_task("kayak__pypika-96"),train=True)
    try:
        n = outer(a)
        base = grade(a.task, a.repo)
        for item in [dict(tool="read_file",path=PATH,start=n-3,end=n+3),
                     dict(tool="edit_file",path=PATH,start=n,end=n,
                          new="    outer = 'OUTER'\n    left_outer = 'LEFT OUTER'"),
                     dict(tool="submit")]:
            a.consume(dict(text=json.dumps(item),truncated=False))
        t = a.finish(base,0.2)
        assert t["steps"][1]["probe"]["fixed"] == 1
        assert t["steps"][0]["credit"]["backward"] > 0
        assert t["steps"][1]["credit"]["veri"] == pytest.approx(1/3)
        assert t["steps"][1]["credit"]["fmt"] == 0
        replay = replay_one(t)
        assert replay["matched"] and replay["probes"][0]["matched"]
        assert "test_left_outer_join" not in json.dumps(t["messages"])
    finally:
        a.close()


def test_no_hidden_fields_used(agent):
    changed = dict(agent.task, patch="FAKE_GOLD", test_patch="FAKE_TEST",
                   FAIL_TO_PASS=["FAKE_F"], PASS_TO_PASS=["FAKE_P"])
    b = FocusedAgent(changed, train=False)
    try:
        assert b.messages == agent.messages
        assert b.find("JoinType","") == agent.find("JoinType","")
        assert b.suggestions("pypika/enums.py") == agent.suggestions("pypika/enums.py")
    finally:
        b.close()


def test_timing_normalized_at_evaluation(agent,monkeypatch):
    agent.stable_test_timings = True
    monkeypatch.setattr(agent,"public_test",lambda _: "pytest exit 0\n1 passed in 0.26s\n")
    agent.consume(dict(text='{"tool":"run_test","path":"tests/test_x.py"}',truncated=False))
    assert agent.steps[0]["observation"] == "pytest exit 0\n1 passed\n"
    assert "0.26s" not in agent.messages[-1]["content"]
