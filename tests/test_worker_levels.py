"""Which items an account may take, by the kind of work they are (items worker-levels, work-pick): what
tracker.py's `next` and `queue` make of the rows an account runs and say of what is held; and the
loop, on the Run of test_worker_tags.py, with a worker whose rows are shared out among its accounts."""
import json
from argparse import Namespace

import pytest

from agentloop import config, loop

from fake_accounts import account, put_on, settings_of, table, worker
from test_choose import home, reports  # noqa: F401 - home is a fixture
from test_resume import repo  # noqa: F401 - a fixture
from test_same_session import run_with, triage
from test_tracker import DOC, tracker
from test_worker_tags import NOT_UI, UI, items, tag_run  # noqa: F401 - items is a fixture


# tracker.py

@pytest.mark.parametrize("stage, fields, row", [
    ("ready", {"complexity": "low"}, "low"), ("ready", {"complexity": "high", "flags": "first"}, "high"),
    ("ready", {"complexity": "high", "flags": "discuss"}, "triage"), ("ready", {}, "triage"),
    ("ready", {"complexity": "unassigned"}, "triage"), ("filed", {"complexity": "low"}, "triage"), ("planning", {"complexity": "low"}, "triage")])
def test_the_row_an_item_runs_on(stage, fields, row):
    assert tracker.row_of(stage, fields) == row
    # As the loop has it, of the item `next` gives it.
    given = {"stage": stage, "complexity": fields.get("complexity", "unassigned"), "discuss": "discuss" in fields.get("flags", "")}
    assert loop.row_of(given) == row


def test_an_item_is_taken_by_one_that_runs_its_row():
    may = lambda rows, complexity: tracker.may_take({"work": rows}, {"stage": "ready", "complexity": complexity})
    assert may(["low", "high"], "low") and not may(["low", "high"], "medium")
    # One with no level yet is for a triage.
    assert may(["triage"], None) and not may(["low"], None)
    # With tags, both must suit.
    both = {"require": ["ui"], "work": ["low"]}
    assert tracker.may_take(both, {"stage": "ready", "labels": "ui", "complexity": "low"})
    assert not tracker.may_take(both, {"stage": "ready", "labels": "ui", "complexity": "high"})
    assert not tracker.may_take(both, {"stage": "ready", "labels": "", "complexity": "low"})


def test_what_keeps_an_item_is_named():
    item = {"stage": "ready", "labels": "ui", "complexity": "high"}
    by = lambda *rules: tracker.kept_by(rules, item)
    assert by({"work": ["low"]}) == ["level"]
    assert by(NOT_UI) == ["tags"]
    assert by({**NOT_UI, "work": ["low"]}) == ["tags", "level"]
    # Each account is kept from it by something else.
    assert by(NOT_UI, {"work": ["low"]}) == ["tags", "level"]
    assert by({**NOT_UI, "work": ["high"]}, {"work": ["low"], **NOT_UI}) == ["tags"]
    assert by() == []


def ask(server, capsys, command, takers):
    getattr(tracker, command)(tracker.Tracker(DOC, server), Namespace(owner=None, prefer=None, assigned_only=False, takers=json.dumps(takers)))
    return capsys.readouterr().out


def test_next_and_queue_say_what_the_rows_hold(items, capsys):
    # The fixture's items have no level yet: they are for a triage.
    said = json.loads(ask(items, capsys, "next_item", {"a": {"work": ["low"]}, "b": UI}))
    assert said["handle"] == "page" and said["takers"] == ["b"] and said["barred"] == {"a": ["level"]}
    assert said["taggedBy"]["loop"] == ["tags", "level"]
    # An account that runs no such work may still have the build after a failed one, by its tags.
    assert said["suits"] == ["a", "b"]
    said = json.loads(ask(items, capsys, "next_item", {"a": {"work": ["low"]}}))
    assert said["signal"] and said["taggedBy"]["page"] == ["level"]
    lines = ask(items, capsys, "queue", {"a": {"work": ["low"]}}).splitlines()
    assert any(line.split()[:3] == ["level", "ready", "page"] and "unassigned" in line for line in lines), lines


def test_rows_that_are_no_list_are_refused():
    with pytest.raises(SystemExit, match="--takers"):
        tracker.takers_of(Namespace(takers='{"a": {"work": "low"}}'))


# The loop

def share(run, rows: dict) -> None:
    """The worker's rows shared out: each account on those it is given, or on every one."""
    its = run.machine.settings.workers[0]
    on = {row: [name for name in its.accounts if row in rows.get(name, config.WORK_ROWS)] for row in config.WORK_ROWS}
    its.work.clear()
    its.work.update({row: [{"accounts": names}] for row, names in on.items() if names})


def level_run(tmp_path, monkeypatch, repo, home, items: list[tuple], rows: dict, rules=None, **more) -> loop.Run:
    """tag_run with the rows each account runs, and items as (handle, complexity[, tags])."""
    run = tag_run(tmp_path, monkeypatch, repo, home, [(i[0], i[2] if len(i) > 2 else "") for i in items], rules or {}, **more)
    for item, given in zip(run.left, items):
        item["complexity"] = given[1]
        item["stage"] = "filed" if given[1] == "unassigned" else "ready"
    share(run, rows)
    return run


def test_a_loop_with_one_account_takes_only_its_workers_rows(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("new", "unassigned"), ("big", "high"), ("small", "low")],
                    {"w1": ["trivial", "low"]}, alone=True)
    run._over = run._refused = lambda: None
    assert run._loop() == 0
    assert run.worked == [("small", "w1")]
    assert run.status["tagged"] == 2 and run.status["taggedBy"] == ["level"]
    assert " 2 items are free, but kept by their kind of work from w1, as the table of what main's work runs on says." in run.lines


def test_each_item_goes_to_an_account_of_its_row(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high"), ("small", "low"), ("new", "unassigned")],
                    {"w1": ["low"], "w2": ["high", "triage"]})
    reports(w1=0.1, w2=0.9)
    assert run._loop() == 0
    assert run.worked == [("big", "w2"), ("small", "w1"), ("new", "w2")]


def test_it_goes_with_the_tag_rules(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("page", "low", "ui"), ("core", "low", "core")],
                    {"w1": ["low"], "w2": ["high"]}, {"w1": NOT_UI})
    reports(w1=0.1, w2=0.1)
    assert run._takers() == {"w1": {**NOT_UI, "work": ["low"]}, "w2": {"work": ["high"]}}
    assert run._loop() == 0
    assert run.worked == [("core", "w1")] and run.status["taggedBy"] == ["tags", "level"]


def test_a_blocked_account_of_the_row_is_waited_for(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {"w1": ["low"]})
    reports(w1=0.1, w2=1.0)
    awaited = []
    run._idle = lambda awaiting=None: awaited.append(awaiting)
    assert run._loop() == 0
    assert run.worked == [] and awaited == [["w2"]] and run.status["awaitingBy"] == ["level"]
    assert any("big is only for w2, by its kind of work, none of them free now" in line for line in run.lines)


def test_an_item_of_a_row_nobody_runs_does_not_keep_it_waiting(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {"w1": ["low"], "w2": ["triage"]})
    reports(w1=0.1, w2=1.0)
    run._idle = lambda awaiting=None: pytest.fail("nothing is awaited")
    assert run._loop() == 0
    assert run.worked == [] and run.ended_by == "empty" and run.status["taggedBy"] == ["level"]


def test_a_change_reaches_the_next_look(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {}, alone=True)
    assert run._takers() is None
    share(run, {"w1": ["low"]})
    assert run._takers() == {"w1": {"work": ["low"]}}


def test_an_account_of_no_row_is_never_picked(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {"w2": []})
    assert run._takers() is None and run._only_one(run.machine.settings).name == "w1"


def test_a_session_goes_on_only_to_an_item_of_its_accounts_rows(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high"), ("small", "low")], {"w1": ["low"]})
    run._over = run._refused = lambda: None
    run.tried = lambda *a: False
    run.suggested = "big"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0) is None
    assert any("not in this session: its kind of work keeps it from w1" in line for line in run.lines)
    run.suggested = "small"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0)[0]["handle"] == "small"


def test_a_session_does_not_go_on_to_an_item_another_account_is_first_for(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("small", "low")], {})
    reports(w1=0.1, w2=0.9)
    run.tried = lambda *a: False
    run.suggested = "small"
    its = run.machine.settings.workers[0].work
    its["low"] = [{"accounts": ["w2"]}, {"accounts": ["w1"], "priority": 2}]
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0) is None
    assert any("w1 is not the first to run it now" in line for line in run.lines)
    # Nobody is scored against an equal: the session is already at work.
    its["low"] = [{"accounts": ["w1", "w2"]}]
    reports(w1=0.9, w2=0.1)
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0)[0]["handle"] == "small"
    # Nor against one that is blocked.
    its["low"] = [{"accounts": ["w2"]}, {"accounts": ["w1"], "priority": 2}]
    reports(w2=1.0)
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0)[0]["handle"] == "small"


# A triage and its build

@pytest.mark.parametrize("rows, built", [(["triage"], False), (["triage", "high"], True), (None, True)])
def test_a_triage_is_built_in_its_session_only_at_a_level_its_worker_takes(tmp_path, monkeypatch, rows, built):
    run = run_with(tmp_path, monkeypatch)
    if rows is not None:
        share(run, {"w": rows})
    assert bool(triage(run, "high")) is built
    assert any("a is at level high, which main does not take: its build is left to another loop" in line for line in run.lines) is not built


@pytest.mark.parametrize("high, built", [
    ([{"accounts": ["w", "x"]}], True),
    ([{"accounts": ["x"]}, {"accounts": ["w"], "priority": 2}], False),
    ([{"accounts": ["w"]}, {"accounts": ["x"], "priority": 2}], True),
    # A model the session cannot go on to.
    ([{"accounts": ["w"], "model": "fable"}], False)])
def test_a_triage_is_built_in_its_session_only_where_its_account_is_first(tmp_path, monkeypatch, high, built):
    run = run_with(tmp_path, monkeypatch)
    (tmp_path / "x").mkdir()
    accounts_ = [account("w"), account("x", claude=str(tmp_path / "x"))]
    put_on(run, monkeypatch, settings_of(tmp_path, *accounts_, worker=worker(accounts=("w", "x"), work=table(high=high))))
    assert bool(triage(run, "high")) is built
    assert any("a is at level high, which is for x first: its build is left to a new session" in line for line in run.lines) is (high[0]["accounts"] == ["x"])


def test_a_build_left_is_taken_by_the_account_of_its_level(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("new", "unassigned")], {"w1": ["triage"], "w2": ["high"]})
    reports(w1=0.1, w2=0.1)
    work = run.invoke_item

    def invoke_item(item, *args):
        work(item, *args)
        if item["stage"] == "filed":
            run.left.append({**item, "stage": "ready", "complexity": "high"})
        return True

    run.invoke_item = invoke_item
    assert run._loop() == 0
    assert run.worked == [("new", "w1"), ("new", "w2")]
