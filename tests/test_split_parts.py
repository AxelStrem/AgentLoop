"""An item split into parts (item split-parts): `tracker.py file --complexity` files one ready to
build, on the stub server of test_tracker.py; and the loop, on the bare Run of test_resume with its
tracker calls going to overseer-server, whose build splits its item: the parts are built with no
triage, and then the item on its own route, as the split was no go at building it."""
import json
import subprocess

import pytest

from agentloop import loop

from test_quick_add import served, shown, tool  # noqa: F401 - served is a fixture
from test_resume import attempts, bare_run, done, repo  # noqa: F401 - repo is a fixture
from test_tracker import DOC, V3_FLAGS, _filing, _review_server, tracker


# tracker.py

@pytest.fixture
def stub(monkeypatch):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    monkeypatch.delenv("AGENTIC_LOOP", raising=False)
    return _review_server(3, V3_FLAGS)


def test_a_part_is_ready_only_once_its_plan_is_written(stub, monkeypatch, capsys):
    order = []
    monkeypatch.setattr(tracker, "add_comment", lambda *given, **named: order.append("plan") or "comment added")
    monkeypatch.setattr(tracker.Tracker, "set_field", lambda self, *given: order.append(given))
    tracker.file(tracker.Tracker(DOC, stub), _filing(complexity="low", note="The plan."))
    (fields,) = [fields for _, address, fields in stub.appends if address.endswith("/Items")]
    assert fields["complexity"] == {"String": "low"} and "stage" not in fields
    assert order == ["plan", ("followup", "stage", tracker.quoted("ready"))]
    assert "at ready, low" in capsys.readouterr().out


@pytest.mark.parametrize("given, why", [
    ({"complexity": "unassigned", "note": "The plan."}, "no complexity unassigned"),
    ({"complexity": "easy", "note": "The plan."}, "no complexity easy"),
    ({"complexity": "low"}, "with no --note"),
    ({"complexity": "low", "note": " "}, "with no --note"),
    ({"complexity": "low", "note": "The plan.", "ask": "Which way?"}, "give one of them"),
])
def test_what_is_refused_files_nothing(stub, given, why):
    with pytest.raises(SystemExit, match=why):
        tracker.file(tracker.Tracker(DOC, stub), _filing(**given))
    assert stub.appends == [] and stub.sets == []


def test_another_projects_item_is_not_filed_ready(stub):
    with pytest.raises(SystemExit, match="planned there"):
        tracker.file_in(tracker.Tracker(DOC, stub), _filing(complexity="low", note="The plan."), into=True)
    assert stub.appends == []


# The loop

def test_a_split_item_is_built_after_its_parts_on_its_own_route(tmp_path, monkeypatch, repo, served):
    def said(*args):
        ended = tool(served, *args)
        assert ended.returncode == 0, ended.stderr
        return ended.stdout

    said("move", "alpha", "ready", "--complexity", "low", "--note", "The plan.")

    def splits(spec):
        for part in ("one", "two"):
            said("file", part, f"Part {part}", "--parent", "alpha", "--complexity", "trivial", "--note", f"The plan of {part}.")
        said("move", "alpha", "ready", "--note", "Putting <#one> and <#two> together is left.")
        return done("COMMIT: alpha: split")

    def builds(handle):
        def session(spec):
            said("move", handle, "testing", "--note", "Built.")
            return done(f"COMMIT: {handle}: built")
        return session

    run = bare_run(tmp_path, monkeypatch, repo, [splits, builds("one"), builds("two"), builds("alpha")], {}, trial=None)

    def tracker_call(*args):
        ended = tool(served, *args)
        return subprocess.CompletedProcess(args, ended.returncode, ended.stdout.encode(), ended.stderr.encode())

    def read_tracker(*args):
        ended = tool(served, *args)
        return json.loads(ended.stdout) if ended.returncode == 0 else None

    run._tracker = tracker_call
    run.read_tracker = read_tracker
    run.read_next = lambda *args: read_tracker("next", *args)
    assert run._loop() == 0, run.lines

    went = [(a["handle"], a["kind"], a["model"]) for a in attempts(run)]
    assert went == [("alpha", "split", "sonnet"), ("one", "build", "sonnet"), ("two", "build", "sonnet"), ("alpha", "build", "sonnet")]
    assert all("Splitting an item" in spec.prompt for spec in run.specs)
    assert [w["kind"] for w in shown(served, "alpha")["work"]] == ["split", "build"]


def test_only_open_parts_make_a_split():
    part = {"relation": "part", "handle": "p"}
    assert loop._split({"waiting": ["p"], "related": [part]})
    # A closed part, and an item it comes after, which is none of its parts.
    assert not loop._split({"waiting": [], "related": [part]})
    assert not loop._split({"waiting": ["x"], "related": [part, {"relation": "after", "handle": "x"}]})
    assert not loop._split(None)
