"""An account on Codex (item codex-worker): its settings and what they refuse, the routes and the name
its sessions get, a cut-off session of one that is gone, and adding one from the command line and
the page. No codex is run: its login status is stubbed."""
import json
import threading
from pathlib import Path

import pytest

from agentloop import cli, config, engine, loop, server
from agentloop.config import ConfigError

from fake_accounts import account, put_on, settings_of, table, worker
from test_check_usage import call
from test_choose import auto_run, home  # noqa: F401 - home is a fixture
from test_resume import bare_run, repo  # noqa: F401 - repo is a fixture

READY = {"handle": "it", "stage": "ready", "complexity": "low", "points": "1", "title": "T"}


def parsed(tmp_path: Path, **given) -> config.Account:
    raw = {"format": 2, "accounts": [{"name": "w", **given}], "workers": [], "loops": [], "defaults": {}}
    return config.parse_settings(raw, tmp_path / "settings.json").accounts[0]


# Its settings

def test_it_is_read_from_the_settings(tmp_path):
    w = parsed(tmp_path, engine="codex", codex="~/.codex-b", claude=None, signIn={"apiKey": "MY_KEY"})
    assert engine.of(w) is engine.CODEX and engine.CODEX.account(w) == "~/.codex-b"
    assert engine.of(parsed(tmp_path)) is engine.CLAUDE


@pytest.mark.parametrize("given, where", [
    ({"engine": "gemini"}, "engine"),
    ({"engine": "codex", "claude": "~/.claude-account2"}, "claude"),
    ({"codex": "~/.codex"}, "codex"),
    ({"engine": "codex", "codex": 3}, "codex"),
    ({"engine": "codex", "signIn": {"token": "MY_TOKEN"}}, "signIn"),
    ({"routes": {"low": {"model": "x"}}}, "routes"),
])
def test_what_its_settings_refuse(tmp_path, given, where):
    with pytest.raises(ConfigError, match=f"settings.json: accounts\\[0\\].{where}: "):
        parsed(tmp_path, **given)


def test_the_machines_codex(tmp_path):
    raw = {"format": 2, "accounts": [], "workers": [], "loops": [], "codex": str(tmp_path / "codex.exe")}
    settings = config.parse_settings(raw, tmp_path / "settings.json")
    assert engine.CODEX.setting(settings) == raw["codex"] and engine.CLAUDE.setting(settings) is None
    with pytest.raises(ConfigError, match="codex"):
        config.parse_settings({**raw, "codex": 1}, tmp_path / "settings.json")


# What its sessions run on

def on_account(tmp_path, monkeypatch, repo, its: config.Account, project: dict | None = None, model: str | None = None, **rows) -> loop.Run:
    """A run on the one account, every row on its engine but those given, `project` saying the rest."""
    run = bare_run(tmp_path, monkeypatch, repo, [], {"it": READY}, model=model)
    put_on(run, monkeypatch, settings_of(tmp_path, its, worker=worker(accounts=(its.name,), work=table(its.engine, **rows))), project)
    return run


def test_no_claude_model_reaches_codex(tmp_path, monkeypatch, repo):
    run = on_account(tmp_path, monkeypatch, repo, account("w", engine="codex"), model="opus",
                     project={"trial": {"until": "2999-01-01", "complexity": "low", "upTo": 8, "route": {"model": "sonnet", "effort": "low"}},
                              "routes": {"high": {"model": "opus", "effort": "max"}}},
                     high=[{"engine": "codex", "model": "gpt-x"}], low=[{"engine": "codex", "effort": "xhigh"}])
    # Neither the project's trial, nor a retry after an earlier go, nor the settings' model.
    monkeypatch.setattr(run, "tried", lambda handle, model: True, raising=False)
    assert run.pick_for(READY).route == {"model": "", "effort": "xhigh"}
    assert run.pick_for({**READY, "complexity": "high"}).route == {"model": "gpt-x", "effort": "max"}
    assert run.pick_for({**READY, "stage": "filed"}).route == {"model": "", "effort": "medium"}
    assert {c.route["model"] for row in config.WORK_ROWS for c in run._choices(row)} == {"", "gpt-x"}
    # One named for this run alone is for whatever it runs on.
    run.overrides = {"model": "gpt-y"}
    assert run.pick_for(READY).route == {"model": "gpt-y", "effort": ""}


def test_the_settings_model_is_for_claude_alone(tmp_path, monkeypatch, repo):
    run = on_account(tmp_path, monkeypatch, repo, account("w"), low=[{"engine": "claude", "effort": "max"}])
    monkeypatch.setattr(run, "tried", lambda handle, model: False, raising=False)
    assert run.pick_for(READY).route == {"model": "sonnet", "effort": "max"}
    assert run.pick_for({**READY, "complexity": "high"}).route == config.DEFAULTS["routes"]["high"]
    assert config.DEFAULTS["routes"]["low"]["effort"] == "high"
    run.settings["model"] = "haiku"
    assert run.pick_for(READY).route == {"model": "haiku", "effort": ""}


def test_a_session_with_no_model_is_signed_codex():
    route = {"model": "", "effort": "high"}
    assert loop.route_name(route) == "codex high" and loop.signature(loop.called(route), route) == "codex (high)"
    assert loop.route_name({"model": "", "effort": ""}) == "codex"
    assert loop.same_model("codex (high)", "codex") and not loop.same_model("codex (high)", "opus")


# A cut-off session

def test_one_cut_off_on_an_account_that_is_gone_is_begun_again_on_another(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    run.read_tracker = lambda *args: dict(READY) if args[0] == "show" else None
    loop.write_json(run.interrupted_file, {"item": "it", "kind": "build", "route": {"model": "", "effort": "high"}, "session": "s1",
                                           "before": {}, "ended": "killed", "worker": "codex"})
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda sid, account=None: None)
    taken = run.take_interrupted()
    assert not taken.resume and taken.route["model"] == "sonnet" and taken.other_account == "codex"
    assert any("which is not one of main's accounts now" in line for line in run.lines)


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


def written(what: str = "accounts") -> list[dict]:
    return json.loads(config.paths().settings.read_text(encoding="utf-8"))[what]


def test_on_the_command_line(machine, capsys, monkeypatch):
    assert cli.main(["accounts", "list"]) == 0
    assert "agentloop accounts add default --engine codex" in capsys.readouterr().out
    assert cli.main(["accounts", "add", "~/.codex", "--engine", "codex"]) == 0
    # With it the first worker, every row on that engine but the build after a failed one.
    made = written("workers")
    assert [(w["name"], w["accounts"]) for w in made] == [("main", ["codex"])]
    assert made[0]["work"] == {row: {"engine": "codex"} for row in config.WORK_ROWS if row != "retry"}
    assert "made with it, for every kind of work" in capsys.readouterr().out
    # The next is one for no worker, which the command says how to change.
    assert cli.main(["accounts", "add", "default"]) == 0
    assert "--worker" in capsys.readouterr().out and written("workers") == made
    assert written() == [{"name": "codex", "engine": "codex", "codex": None}, {"name": "default", "engine": "claude", "claude": None}]
    # A second on the same folder is the same account.
    assert cli.main(["accounts", "add", "default", "--engine", "codex", "--name", "again"]) == 2
    capsys.readouterr()

    # One program missing does not hide the other's accounts.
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
        assert call(page, "POST", "/api/accounts", {"claude": None, "worker": "main"})[1] == {"added": "default"}
        assert call(page, "POST", "/api/accounts", {"claude": "~/.claude-x", "worker": "nobody"})[0] in (400, 404)
        assert call(page, "POST", "/api/accounts", {"engine": "gemini"})[0] == 400
        said = call(page, "GET", "/api/accounts")[1]
        assert [(a["name"], a["engine"], a["codex"], a["login"]["line"], a["workers"]) for a in said["accounts"]] == [
            ("modeller", "codex", "~/.codex-modeller", "logged in (CODEX)", ["main"]),
            ("default", "claude", None, "logged in (CLAUDE)", ["main"])]
        assert [(w["name"], w["accounts"], w["default"]) for w in said["workers"]] == [("main", ["modeller", "default"], True)]
        assert "codex login" in said["accounts"][0]["loginCommand"]
    finally:
        page.shutdown()
        page.server_close()
