"""A worker set to run Codex (item codex-worker): its settings and what they refuse, the routes and
the name its sessions get, that `auto` never picks one, and adding one from the command line and
the page. No codex is run: its login status is stubbed."""
import json
import threading
from pathlib import Path

import pytest

from agentloop import choose, cli, config, engine, loop, server
from agentloop.config import ConfigError

from test_check_usage import call
from test_choose import a_loop, auto_run, folders, home, reach, settings_of, worker  # noqa: F401 - home is a fixture
from test_resume import bare_run, repo  # noqa: F401 - repo is a fixture

READY = {"handle": "it", "stage": "ready", "complexity": "low", "points": "1", "title": "T"}


def parsed(tmp_path: Path, **of_worker) -> config.Worker:
    raw = {"format": 1, "workers": [{"name": "w", **of_worker}], "loops": [], "defaults": {}}
    return config.parse_settings(raw, tmp_path / "settings.json").workers[0]


# Its settings

def test_it_is_read_from_the_settings(tmp_path):
    w = parsed(tmp_path, engine="codex", codex="~/.codex-b", claude=None, signIn={"apiKey": "MY_KEY"},
               routes={"low": {"model": "gpt-x", "effort": None}, "high": {"effort": "xhigh"}})
    assert engine.of(w) is engine.CODEX and engine.CODEX.account(w) == "~/.codex-b"
    assert w.routes == {"low": {"model": "gpt-x"}, "high": {"effort": "xhigh"}}
    plain = parsed(tmp_path)
    assert engine.of(plain) is engine.CLAUDE and plain.routes == {}


@pytest.mark.parametrize("given, where", [
    ({"engine": "gemini"}, "engine"),
    ({"engine": "codex", "claude": "~/.claude-account2"}, "claude"),
    ({"codex": "~/.codex"}, "codex"),
    ({"engine": "codex", "codex": 3}, "codex"),
    ({"engine": "codex", "signIn": {"token": "MY_TOKEN"}}, "signIn"),
    ({"routes": ["low"]}, "routes"),
    ({"routes": {"lowest": {"model": "x"}}}, "routes.lowest"),
    ({"routes": {"low": {"effort": ""}}}, "routes.low.effort"),
    ({"routes": {"low": {"modal": "x"}}}, "routes.low.modal"),
])
def test_what_its_settings_refuse(tmp_path, given, where):
    with pytest.raises(ConfigError, match=f"settings.json: workers\\[0\\].{where}: "):
        parsed(tmp_path, **given)


def test_the_machines_codex(tmp_path):
    raw = {"format": 1, "workers": [], "loops": [], "codex": str(tmp_path / "codex.exe")}
    settings = config.parse_settings(raw, tmp_path / "settings.json")
    assert engine.CODEX.setting(settings) == raw["codex"] and engine.CLAUDE.setting(settings) is None
    with pytest.raises(ConfigError, match="codex"):
        config.parse_settings({**raw, "codex": 1}, tmp_path / "settings.json")


# What its sessions run on

def on_worker(tmp_path, monkeypatch, repo, w: config.Worker, **settings) -> loop.Run:
    run = bare_run(tmp_path, monkeypatch, repo, [], {"it": READY}, **settings)
    run.worker, run.overrides = w, {}
    return run


def test_no_claude_model_reaches_codex(tmp_path, monkeypatch, repo):
    w = config.Worker("w", None, None, engine="codex", routes={"high": {"model": "gpt-x"}, "low": {"effort": "xhigh"}})
    trial = {"until": "2999-01-01", "complexity": "low", "upTo": 8, "route": {"model": "sonnet", "effort": "low"}}
    run = on_worker(tmp_path, monkeypatch, repo, w, trial=trial, model="opus")
    # Neither the trial, nor an escalation after an earlier go, nor the settings' model.
    monkeypatch.setattr(run, "tried", lambda handle, model: True, raising=False)
    assert run.plan(READY).route == {"model": "", "effort": "xhigh"}
    assert run.plan({**READY, "complexity": "high"}).route == {"model": "gpt-x", "effort": "high"}
    assert run.plan({**READY, "stage": "filed"}).route == {"model": "", "effort": "medium"}
    assert {r["model"] for r in run.routes.values()} == {"", "gpt-x"}
    # One named for this run alone is for the worker it is on.
    run.overrides = {"model": "gpt-y"}
    assert run.plan(READY).route == {"model": "gpt-y", "effort": ""}


def test_a_claude_workers_own_routes(tmp_path, monkeypatch, repo):
    w = config.Worker("w", None, None, routes={"low": {"effort": "max"}})
    run = on_worker(tmp_path, monkeypatch, repo, w, trial=None)
    monkeypatch.setattr(run, "tried", lambda handle, model: False, raising=False)
    assert run.plan(READY).route == {"model": "sonnet", "effort": "max"}
    assert run.routes["high"] == config.DEFAULTS["routes"]["high"]
    assert config.DEFAULTS["routes"]["low"]["effort"] == "high"


def test_a_session_with_no_model_is_signed_codex():
    route = {"model": "", "effort": "high"}
    assert loop.route_name(route) == "codex high" and loop.signature(loop.called(route), route) == "codex (high)"
    assert loop.route_name({"model": "", "effort": ""}) == "codex"
    assert loop.same_model("codex (high)", "codex") and not loop.same_model("codex (high)", "opus")


# The auto worker

def test_auto_leaves_codex_workers_out_unless_autoworkers_brings_them_in(home):
    f = folders(home, "c1", "x1")
    codex = worker("codex", engine="codex", codex=f["x1"], overseer=reach(home))
    claude = worker("claude", claude=f["c1"], overseer=reach(home))
    both = settings_of(home, codex, claude)
    assert config.auto_base(both, a_loop()).name == "claude"
    assert config.auto_base(both, a_loop(overseer=reach(home))).name == "claude"
    assert [w.name for w in choose.candidates(both, a_loop())] == ["claude"]
    # item auto-select-agent-modes: a Codex worker takes part once autoWorkers says so.
    assert [w.name for w in choose.candidates(both, a_loop(), {"codex": "include"})] == ["codex", "claude"]
    alone = settings_of(home, codex)
    assert choose.candidates(alone, a_loop()) == []
    # With no Claude worker, the base is the Codex one, which reaches the tracker.
    assert config.auto_base(alone, a_loop()).name == "codex"
    assert [w.name for w in choose.candidates(alone, a_loop(), {"codex": "force"})] == ["codex"]


def test_auto_does_not_go_back_to_codex_for_a_cut_off_session(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    run.machine.settings.workers.append(worker("codex", engine="codex", overseer=reach(home)))
    run.read_tracker = lambda *args: dict(READY) if args[0] == "show" else None
    loop.write_json(run.interrupted_file, {"item": "it", "kind": "build", "route": {"model": "", "effort": "high"}, "session": "s1",
                                           "before": {}, "ended": "killed", "worker": "codex"})
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda sid, account=None: None)
    taken = run.take_interrupted()
    assert run.worker.name == "w1" and not taken.resume and taken.route["model"] == "sonnet"


# Adding one

@pytest.fixture
def machine(tmp_path, monkeypatch) -> Path:
    """A machine with a Codex login in its default folder, and neither program to ask."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "auth.json").write_text("{}")
    for its in (engine.CLAUDE, engine.CODEX):
        monkeypatch.setattr(its, "find_program", lambda setting=None, name=its.name: name)
        monkeypatch.setattr(its, "status", lambda program, account, sign_in=None, name=its.name: engine.Login("in", name, name.upper()))
    return tmp_path


def written() -> list[dict]:
    return json.loads(config.paths().settings.read_text(encoding="utf-8"))["workers"]


def test_on_the_command_line(machine, capsys, monkeypatch):
    assert cli.main(["accounts", "list"]) == 0
    assert "agentloop accounts add default --engine codex" in capsys.readouterr().out
    assert cli.main(["accounts", "add", "~/.codex", "--engine", "codex"]) == 0
    assert cli.main(["accounts", "add", "default"]) == 0
    assert written() == [{"name": "codex", "engine": "codex", "codex": None, "overseer": None},
                         {"name": "default", "claude": None, "overseer": None}]
    # A second on the same folder is the same account.
    assert cli.main(["accounts", "add", "default", "--engine", "codex", "--name", "again"]) == 2
    capsys.readouterr()

    # One program missing does not hide the other's workers.
    def missing(setting=None):
        raise engine.SessionError("codex not found")

    monkeypatch.setattr(engine.CODEX, "find_program", missing)
    assert cli.main(["accounts", "list"]) == 0
    said = capsys.readouterr().out
    assert "unknown: codex not found" in said and "logged in (CLAUDE)" in said and "not added" not in said
    assert cli.main(["accounts", "login", "codex"]) == 0
    assert "codex login" in capsys.readouterr().out


def test_on_the_page(machine):
    page = server.Server(0, token="t" * 24)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        status, said = call(page, "GET", "/api/accounts")
        assert status == 200 and said["found"] == [{"name": "codex", "engine": "codex", "codex": None}]
        status, said = call(page, "POST", "/api/accounts", {"engine": "codex", "codex": "~/.codex-modeller"})
        assert (status, said) == (200, {"added": "modeller"})
        assert call(page, "POST", "/api/accounts", {"claude": None})[1] == {"added": "default"}
        assert call(page, "POST", "/api/accounts", {"engine": "gemini"})[0] == 400
        workers = call(page, "GET", "/api/accounts")[1]["workers"]
        assert [(w["name"], w["engine"], w["codex"], w["login"]["line"]) for w in workers] == [
            ("modeller", "codex", "~/.codex-modeller", "logged in (CODEX)"), ("default", "claude", None, "logged in (CLAUDE)")]
        assert "codex login" in workers[0]["loginCommand"]
    finally:
        page.shutdown()
        page.server_close()
