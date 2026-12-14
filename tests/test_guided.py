import json

import pytest

from mile.agent import Agent, load_task, strip_test_timing
from mile.guided import GuidedAgent
from mile.credit import process_credit
from mile.sandbox import grade


@pytest.fixture
def guided():
    agent = GuidedAgent(load_task("kayak__pypika-96"))
    try:
        yield agent
    finally:
        agent.close()


def test_only_public_data_used(guided):
    altered = dict(guided.task, patch="FAKE_GOLD", test_patch="FAKE_TEST",
                   FAIL_TO_PASS=["FAKE_TARGET"], PASS_TO_PASS=["FAKE_ORIGINAL"])
    other = GuidedAgent(altered, train=False)
    try:
        assert guided.messages == other.messages
        assert guided.suggestions("JoinType") == other.suggestions("JoinType")
        assert guided.find("pypika/query.py", "") == other.find("pypika/query.py", "")
        assert "test_left_outer_join" not in other.suggestions("JoinType")
        assert "FAKE_" not in json.dumps(other.messages)
    finally:
        other.close()


def test_guided_public_test(guided):
    def invoke(path):
        return guided.act(json.dumps({"tool":"run_test", "path":path}))
    path = "pypika/tests/test_joins.py"
    test = invoke(path)
    assert test["ok"] and test["tool"] == "execute_bash"
    assert "36 passed" in test["observation"]
    assert not test["changed"] and "probe" not in test
    for p in ["../" + path, path + " | head", "pypika/enums.py", "/tmp/test.py", "--help"]:
        assert not invoke(p)["ok"]


def test_guided_search_and_reward(guided):
    base = grade(guided.task, guided.repo)
    steps = [
        guided.act('{"tool":"read_file","path":"pypika/enum.py"}'),
        guided.act('{"tool":"search","query":"pypika/enum.py"}'),
        guided.act('{"tool":"read_file","path":"pypika/enums.py"}'),
        guided.act(json.dumps(dict(tool="edit_file",path="pypika/enums.py",
            old="outer = 'OUTER'",new="outer = 'OUTER'\n    left_outer = 'LEFT OUTER'"))),
    ]
    assert not steps[0]["ok"] and not steps[0]["exposures"]
    assert steps[1]["ok"] and "pypika/enums.py" in steps[1]["observation"]
    assert "Public test options" in steps[3]["observation"]
    assert "test_left_outer_join" not in steps[3]["observation"]
    assert steps[3]["probe"]["fixed"] == 1
    rows = process_credit(guided.task, base, steps)
    assert [r["nav"] for r in rows] == [0, 0.2, 1.0, 1.0]
    assert rows[3]["veri"] == pytest.approx(1 / 3)


def test_object_address_normalization_avoids_literal_hex():
    from mile.agent import strip_repr_address
    noisy = "expected 0xDEADBEEF, got <module.Widget object at 0x7f3a312f12a0>"
    assert strip_repr_address(noisy) == "expected 0xDEADBEEF, got <module.Widget object at <address>>"
    assert strip_repr_address("file at 0xDEADBEEF here") == "file at 0xDEADBEEF here"


def test_timing_normalization_is_train_only(monkeypatch):
    assert strip_test_timing("36 passed in 0.07s\n") == "36 passed\n"
    assert strip_test_timing("1.07s delay in 0.08s expected") == "1.07s delay in 0.08s expected"
    message = "pytest exit 0\n36 passed in 0.06s\n"
    for train,enabled in [(False,True), (True,False), (False,False), (True,True)]:
        a = Agent(load_task("kayak__pypika-96"), train=train)
        try:
            a.stable_train_timings = enabled
            monkeypatch.setattr(a,"public_test", lambda cmd:message)
            a.consume(dict(text='{"tool":"execute_bash","command":"pytest pypika/tests/test_joins.py"}'))
            assert ("0.06s" not in a.messages[-1]["content"]) == (train and enabled)
        finally:
            a.close()
