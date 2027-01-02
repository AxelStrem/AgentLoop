"""The route a session goes on to a build with (item same-session-model-effort): its own triage's
build, and an item at ready it asked to go on to. Driven on the bare Run of test_hear_first, with
the real plan of each item."""
from pathlib import Path

import pytest

from agentloop import engine, loop, session
from fake_accounts import account, put_on, settings_of
from test_hear_first import TRIAGED, bare_run

MEDIUM = {"model": "opus", "effort": "medium"}


def route(model: str, effort: str = "") -> dict:
    return {"model": model, "effort": effort}


@pytest.mark.parametrize("mine, its, carried", [
    (MEDIUM, route("opus", "high"), route("opus", "high")),
    (route("opus", "high"), MEDIUM, route("opus", "high")),
    (MEDIUM, MEDIUM, MEDIUM),
    # An alias and the full name are one model: the session keeps the name it has.
    (MEDIUM, route("claude-opus-5-6", "high"), route("opus", "high")),
    (route("claude-opus-5-6", "medium"), route("opus", "high"), route("claude-opus-5-6", "high")),
    # An effort only one of them names is the one used.
    (route("opus"), route("opus", "high"), route("opus", "high")),
    (MEDIUM, route("opus"), MEDIUM),
    # Never down to a lower model.
    (MEDIUM, route("sonnet", "high"), MEDIUM),
    (MEDIUM, route("claude-haiku-5-5", "max"), MEDIUM),
    # Never up to a higher one, or across to one whose order is not known.
    (MEDIUM, route("fable", "low"), None),
    (route("sonnet", "high"), route("claude-opus-5-6", "medium"), None),
    (route("claude-opus-5-5", "medium"), route("claude-opus-5-6", "medium"), None),
    (route("gpt-6-luna", "medium"), route("gpt-6.3-astra", "high"), None),
    (route("", "medium"), route("gpt-6.3-astra", "high"), None),
    # Codex on its own default model.
    (route("", "medium"), route("", "ultra"), route("", "ultra")),
])
def test_the_route_carried(mine, its, carried):
    assert loop.carried_route(mine, its) == carried


def run_with(tmp_path: Path, monkeypatch, answers=({"signal": "EMPTY"},), its=None, **routes) -> loop.Run:
    """On one account, `its` or one on Claude, with the routes the project gives."""
    run = bare_run(tmp_path, monkeypatch, answers, engine="off")
    del run.route_here
    put_on(run, monkeypatch, settings_of(tmp_path, its or account("w")), {"routes": routes})
    run.on = []

    def complete_session(prompt_kind, kind, item, route, session_id, resume, from_):
        run.on.append((prompt_kind, route, session_id, resume))
        return True

    run.complete_session = complete_session
    return run


def triage(run: loop.Run, complexity: str, points: str = "3") -> list:
    run.last_shown = {**run.last_shown, "complexity": complexity, "points": points}
    assert run.invoke_item(TRIAGED, "triage", MEDIUM, "s1", None)
    assert run.on[0] == ("triage", MEDIUM, "s1", False)
    return run.on[1:]


def test_a_triage_rated_high_is_built_in_its_session_at_high(tmp_path, monkeypatch):
    run = run_with(tmp_path, monkeypatch)
    assert triage(run, "high") == [("continue", route("opus", "high"), "s1", True)]
    assert any("in the same session, now on opus high" in line for line in run.lines)


def test_a_triage_rated_at_its_own_level_is_built_as_it_was(tmp_path, monkeypatch):
    run = run_with(tmp_path, monkeypatch)
    assert triage(run, "medium") == [("continue", MEDIUM, "s1", True)]
    assert any(line.endswith("in the same session") for line in run.lines)


def test_a_triage_rated_for_a_higher_model_is_left_to_a_new_session(tmp_path, monkeypatch):
    run = run_with(tmp_path, monkeypatch, high=route("fable", "medium"))
    # Said before any wait for the worker's limits: nothing is run in this session.
    run._pause = lambda between=True: pytest.fail("waited for a build it does not run")
    assert triage(run, "high") == []
    assert any("a is for fable medium" in line for line in run.lines)


def test_a_small_item_rated_low_stays_on_the_triages_model(tmp_path, monkeypatch):
    assert triage(run_with(tmp_path, monkeypatch), "low", points="1") == [("continue", MEDIUM, "s1", True)]


def test_a_larger_item_rated_low_is_still_for_a_new_session(tmp_path, monkeypatch):
    assert triage(run_with(tmp_path, monkeypatch), "low", points="3") == []


def going_on(tmp_path: Path, monkeypatch, began: dict, routes: dict | None = None, **item) -> tuple[loop.Run, object]:
    asked = {"handle": "n", "stage": "ready", "complexity": "high", "preferred": True, **item}
    run = run_with(tmp_path, monkeypatch, [asked], **(routes or {}))
    run.suggested = "n"
    going = run.next_in_session(began, 0)
    return run, going and (going[0]["handle"], going[1])


def test_an_item_gone_on_to_is_built_at_its_own_effort(tmp_path, monkeypatch):
    assert going_on(tmp_path, monkeypatch, MEDIUM)[1] == ("n", route("opus", "high"))


def test_an_item_for_a_higher_model_is_not_gone_on_to(tmp_path, monkeypatch):
    run, going = going_on(tmp_path, monkeypatch, route("sonnet", "high"))
    assert going is None
    assert any("it is for opus high, and this session is on sonnet high" in line for line in run.lines)


@pytest.mark.parametrize("item", [{"stage": "filed", "complexity": "unassigned"}, {"discuss": True}])
def test_an_item_with_nothing_to_build_is_gone_on_to_as_the_session_is(tmp_path, monkeypatch, item):
    began = route("sonnet", "high")
    assert going_on(tmp_path, monkeypatch, began, **item)[1] == ("n", began)


def test_claude_is_given_the_new_effort_as_it_is_resumed(tmp_path, monkeypatch):
    spec = session.SessionSpec(
        engine=engine.CLAUDE, program="claude", session_id="s1", resume=True, prompt="p",
        route=session.Route("opus", "high"), workdir=tmp_path, system_file=tmp_path / "system.md",
        settings=tmp_path / "settings.json", log=tmp_path / "log.jsonl", variables={},
        state_file=tmp_path / "state.json", item="a", loop_dir=tmp_path)
    argv = engine.CLAUDE.command_line(spec)
    assert argv[argv.index("--resume") + 1] == "s1" and argv[argv.index("--effort") + 1] == "high"
