"""Which items a worker may take, by their level (item worker-levels): the worker's setting; what
tracker.py's `next` and `queue` make of it and say of what is held; and the loop, on the Run of
test_worker_tags.py, with the workers' levels in the settings."""
import dataclasses
import json
from argparse import Namespace

import pytest

from agentloop import config, loop

from test_choose import home  # noqa: F401 - a fixture
from test_resume import repo  # noqa: F401 - a fixture
from test_same_session import run_with, triage
from test_tracker import DOC, tracker
from test_worker_tags import NOT_UI, UI, items, reports, tag_run  # noqa: F401 - items is a fixture


# The setting

def parsed(tmp_path, levels) -> list[str] | None:
    raw = {"format": 1, "workers": [{"name": "w1", "levels": levels}]}
    return config.parse_settings(raw, tmp_path / "settings.json").workers[0].levels


def test_it_is_one_or_more_of_the_levels(tmp_path):
    assert parsed(tmp_path, ["high", "low"]) == ["low", "high"]
    assert parsed(tmp_path, None) is None
    # All of them is no limit.
    assert parsed(tmp_path, list(config.COMPLEXITIES)) is None
    for wrong in ([], ["huge"], "low", [["low"]], {"low": True}):
        with pytest.raises(config.ConfigError, match=r"workers\[0\].levels"):
            parsed(tmp_path, wrong)


# tracker.py

def test_an_item_is_taken_at_one_of_the_levels():
    may = lambda levels, complexity: tracker.may_take({"levels": levels}, {"complexity": complexity})
    assert may(["low", "high"], "low") and not may(["low", "high"], "medium")
    # One with no level yet is unassigned.
    assert may(["unassigned"], None) and not may(["low"], None)
    # With tags, both must suit.
    both = {"require": ["ui"], "levels": ["low"]}
    assert tracker.may_take(both, {"labels": "ui", "complexity": "low"})
    assert not tracker.may_take(both, {"labels": "ui", "complexity": "high"})
    assert not tracker.may_take(both, {"labels": "", "complexity": "low"})


def test_what_keeps_an_item_is_named():
    item = {"labels": "ui", "complexity": "high"}
    by = lambda *rules: tracker.kept_by(rules, item)
    assert by({"levels": ["low"]}) == ["level"]
    assert by(NOT_UI) == ["tags"]
    assert by({**NOT_UI, "levels": ["low"]}) == ["tags", "level"]
    # Each worker is kept from it by something else.
    assert by(NOT_UI, {"levels": ["low"]}) == ["tags", "level"]
    assert by({**NOT_UI, "levels": ["high"]}, {"levels": ["low"], **NOT_UI}) == ["tags"]
    assert by() == []


def ask(server, capsys, command, takers):
    getattr(tracker, command)(tracker.Tracker(DOC, server), Namespace(owner=None, prefer=None, assigned_only=False, takers=json.dumps(takers)))
    return capsys.readouterr().out


def test_next_and_queue_say_what_the_levels_hold(items, capsys):
    # The fixture's items have no level yet.
    said = json.loads(ask(items, capsys, "next_item", {"a": {"levels": ["low"]}, "b": UI}))
    assert said["handle"] == "page" and said["takers"] == ["b"] and said["barred"] == {"a": ["level"]}
    assert said["taggedBy"]["loop"] == ["tags", "level"]
    said = json.loads(ask(items, capsys, "next_item", {"a": {"levels": ["low"]}}))
    assert said["signal"] and said["taggedBy"]["page"] == ["level"]
    lines = ask(items, capsys, "queue", {"a": {"levels": ["low"]}}).splitlines()
    assert any(line.split()[:3] == ["level", "ready", "page"] and "unassigned" in line and line.endswith("by its level") for line in lines)


def test_levels_that_are_no_list_are_refused():
    with pytest.raises(SystemExit, match="--takers"):
        tracker.takers_of(Namespace(takers='{"a": {"levels": "low"}}'))


# The loop

def level_run(tmp_path, monkeypatch, repo, home, items: list[tuple], levels: dict, rules=None, **more) -> loop.Run:
    """tag_run with the workers' levels, and items as (handle, complexity[, tags])."""
    run = tag_run(tmp_path, monkeypatch, repo, home, [(i[0], i[2] if len(i) > 2 else "") for i in items], rules or {}, **more)
    for item, given in zip(run.left, items):
        item["complexity"] = given[1]
        item["stage"] = "filed" if given[1] == "unassigned" else "ready"
    set_levels(run, levels)
    return run


def set_levels(run, levels: dict) -> None:
    settings = run.machine.settings
    settings.workers[:] = [dataclasses.replace(w, levels=levels.get(w.name)) for w in settings.workers]
    run.worker = settings.worker(run.worker.name)


def test_a_loop_on_one_worker_takes_only_its_levels(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("new", "unassigned"), ("big", "high"), ("small", "low")],
                    {"w1": ["trivial", "low"]}, auto=False)
    run._over = run._refused = lambda: None
    assert run._loop() == 0
    assert run.worked == [("small", "w1")]
    assert run.status["tagged"] == 2 and run.status["taggedBy"] == ["level"]
    assert " 2 items are free, but kept by their levels from w1, as its levels say." in run.lines


def test_each_item_goes_to_a_worker_of_its_level(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high"), ("small", "low"), ("new", "unassigned")],
                    {"w1": ["low"], "w2": ["high", "unassigned"]})
    reports(w1=0.1, w2=0.9)
    assert run._loop() == 0
    assert run.worked == [("big", "w2"), ("small", "w1"), ("new", "w2")]
    assert " Auto: big is not for w1, by its level; it is for w2." in run.lines


def test_it_goes_with_the_tag_rules(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("page", "low", "ui"), ("core", "low", "core")],
                    {"w1": ["low"], "w2": ["high"]}, {"w1": NOT_UI})
    reports(w1=0.1, w2=0.1)
    assert run._takers() == {"w1": {**NOT_UI, "levels": ["low"]}, "w2": {"levels": ["high"]}}
    assert run._loop() == 0
    assert run.worked == [("core", "w1")] and run.status["taggedBy"] == ["tags", "level"]


def test_a_blocked_worker_of_the_level_is_waited_for(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {"w1": ["low"]})
    reports(w1=0.1, w2=1.0)
    awaited = []
    run._idle = lambda awaiting=None: awaited.append(awaiting)
    assert run._loop() == 0
    assert run.worked == [] and awaited == [["w2"]] and run.status["awaitingBy"] == ["level"]
    assert any("big is only for w2, by its level, none of them free now" in line for line in run.lines)


def test_a_change_reaches_the_next_look(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {}, auto=False)
    assert run._takers() is None
    # The settings alone: the run keeps the worker it began with.
    settings = run.machine.settings
    settings.workers[:] = [dataclasses.replace(w, levels=["low"]) for w in settings.workers]
    assert run.worker.levels is None and run._takers() == {"w1": {"levels": ["low"]}}


def test_the_levels_of_a_worker_it_never_picks_are_no_rule(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high")], {"w2": ["low"]}, autoWorkers={"w2": "exclude"})
    monkeypatch.setattr(run, "_auto_modes", lambda settings: {"w2": "exclude"})
    assert run._takers() is None


def test_a_session_goes_on_only_to_an_item_of_its_workers_levels(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("big", "high"), ("small", "low")], {"w1": ["low"]})
    run._over = run._refused = lambda: None
    run.tried = lambda *a: False
    run.suggested = "big"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0) is None
    assert any("not in this session: its level keeps it from w1" in line for line in run.lines)
    run.suggested = "small"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0)[0]["handle"] == "small"


# A triage and its build

@pytest.mark.parametrize("levels, built", [(["unassigned"], False), (["unassigned", "high"], True), (None, True)])
def test_a_triage_is_built_in_its_session_only_at_a_level_its_worker_takes(tmp_path, levels, built):
    run = run_with(tmp_path)
    run._worker_now = lambda: config.Worker("w", None, None, levels=levels)
    assert bool(triage(run, "high")) is built
    assert any("a is at level high, which w does not take: its build is left to a new session" in line for line in run.lines) is not built


def test_a_build_left_is_taken_by_the_worker_of_its_level(tmp_path, monkeypatch, repo, home):
    run = level_run(tmp_path, monkeypatch, repo, home, [("new", "unassigned")], {"w1": ["unassigned"], "w2": ["high"]})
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
