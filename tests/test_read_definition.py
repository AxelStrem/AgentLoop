"""A loop that is not running reads its definition again on demand (item 4rw6): a copy whose
`systems` leaves this OS out, put right on the server, no longer keeps the loop from starting."""

import json
import threading
import urllib.error
import urllib.request

import pytest

from agentloop import cli, config, definition, server

HERE = config.this_system()
ELSEWHERE = next(s for s in ("windows", "macos", "linux") if s != HERE)
TRACKER = "alice/projects/game.os"


def raw(systems):
    return {"description": "A game.", "repos": [{"name": "game", "about": ""}], "places": [],
            "systems": systems, "settings": {}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    key = tmp_path / "key.txt"
    key.write_text("k" * 20, encoding="utf-8")
    repo = tmp_path / "game"
    repo.mkdir()
    return {"key": key, "repo": repo}


def machine_and_loop(home, mode):
    settings = config.empty_settings()
    settings["workers"].append({"name": "me", "claude": None,
                                "overseer": {"server": "http://127.0.0.1:1", "keyFile": str(home["key"])}})
    settings["loops"].append({"name": "game", "worker": "me", "repos": {"game": str(home["repo"])},
                              "settings": {"acceptDefinition": mode}, "tracker": TRACKER,
                              "overseer": {"server": "http://127.0.0.1:1", "keyFile": str(home["key"])}})
    path = config.paths().settings
    config.save_settings(settings, path)
    machine = config.load_machine(path)
    return machine, machine.settings.loop("game")


def serve_definition(monkeypatch, answer):
    """The server's definition, as `fetch` and `source_tag` would give it; never a real server."""
    def fetch(server_url, key, tracker, timeout=30.0):
        if isinstance(answer["raw"], Exception):
            raise answer["raw"]
        return answer["raw"]

    def source_tag(server_url, key, tracker, since, timeout=30.0):
        if isinstance(answer["raw"], Exception):
            raise answer["raw"]
        return True, definition.version(answer["raw"])

    monkeypatch.setattr(definition, "fetch", fetch)
    monkeypatch.setattr(definition, "source_tag", source_tag)


def folder_of(found):
    from agentloop import loop as loop_mod
    return loop_mod.loop_dir(found.project, found.name)


def test_auto_takes_the_fixed_systems_at_once(home, monkeypatch):
    machine, found = machine_and_loop(home, "auto")
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    with pytest.raises(config.ConfigError, match="systems"):
        config.check_system(definition.project_for(machine, found, folder, read=False).project)

    answer = {"raw": raw([ELSEWHERE, HERE])}
    serve_definition(monkeypatch, answer)
    loaded = definition.refresh(machine, found, folder)
    config.check_system(loaded.project)
    assert definition.kept(folder, TRACKER)["definition"]["systems"] == [ELSEWHERE, HERE]


def test_ask_keeps_the_fix_pending(home, monkeypatch):
    machine, found = machine_and_loop(home, "ask")
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    serve_definition(monkeypatch, {"raw": raw(None)})
    loaded = definition.refresh(machine, found, folder)
    assert loaded.pending
    assert definition.pending(folder, TRACKER)["definition"]["systems"] is None
    # The copy stays the one accepted until the change is.
    assert definition.kept(folder, TRACKER)["definition"]["systems"] == [ELSEWHERE]


def test_a_server_away_is_said_and_the_copy_left(home, monkeypatch):
    machine, found = machine_and_loop(home, "auto")
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    serve_definition(monkeypatch, {"raw": definition.Unreachable("the server could not be reached (URLError)")})
    with pytest.raises(definition.Unreachable):
        definition.refresh(machine, found, folder)
    # A start still falls back on the copy.
    assert definition.project_for(machine, found, folder).note
    assert definition.kept(folder, TRACKER)["definition"]["systems"] == [ELSEWHERE]


def call(page, method, path, body=None):
    request = urllib.request.Request(f"http://127.0.0.1:{page.port}{path}", method=method,
                                     data=json.dumps(body or {}).encode() if method != "GET" else None,
                                     headers={"Authorization": f"Bearer {page.token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


@pytest.mark.parametrize("mode", ["auto", "ask"])
def test_the_page_reads_it_again_and_the_start_is_no_longer_blocked(home, monkeypatch, mode):
    machine, found = machine_and_loop(home, mode)
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    monkeypatch.setattr(server.runner, "remembered_top", lambda path: path.resolve())
    page = server.Server(0, token="t" * 24)
    thread = threading.Thread(target=page.serve_forever, daemon=True)
    thread.start()
    try:
        status, before = call(page, "GET", "/api/loops/game")
        assert status == 200
        assert [m["field"] for m in before["missing"]] == ["systems"]

        answer = {"raw": definition.Unreachable("the server could not be reached (URLError)")}
        serve_definition(monkeypatch, answer)
        status, away = call(page, "POST", "/api/loops/game/read-definition")
        assert status == 502 and "127.0.0.1" not in away["error"]

        answer["raw"] = raw([HERE])
        status, after = call(page, "POST", "/api/loops/game/read-definition")
        assert status == 200, after
        assert after["missing"] == []
        assert (after["definitionChange"] or {}).get("pending", False) == (mode == "ask")
    finally:
        page.shutdown()
        page.server_close()


def test_the_command_reads_it_and_shows_it(home, monkeypatch, capsys):
    machine, found = machine_and_loop(home, "auto")
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    assert cli.main(["show-definition", "game"]) == 0
    assert f"not {HERE}" in capsys.readouterr().out

    serve_definition(monkeypatch, {"raw": raw([HERE])})
    assert cli.main(["read-definition", "game"]) == 0
    out = capsys.readouterr().out
    assert "Read alice/projects/game.os's definition again." in out
    assert f"~ systems: {ELSEWHERE} -> {HERE}" in out
    assert f"not {HERE}" not in out


def test_a_start_under_ask_judges_the_system_on_the_change_waiting(home, monkeypatch):
    """Held for Accept, not refused: the run would otherwise never show the fix it waits on."""
    import subprocess

    from agentloop import loop as loop_mod
    from agentloop import session

    # A Run looks for claude on PATH, which CI has none of; no session is started here.
    monkeypatch.setattr(session, "find_claude", lambda *a, **k: "claude")
    subprocess.run(["git", "init", "-q", str(home["repo"])], check=True)
    machine, found = machine_and_loop(home, "ask")
    folder = folder_of(found)
    definition.keep(folder, TRACKER, raw([ELSEWHERE]))
    answer = {"raw": raw([ELSEWHERE])}
    serve_definition(monkeypatch, answer)
    with pytest.raises(loop_mod.LoopError, match="systems"):
        loop_mod.Run(machine, found, out=lambda line: None)

    answer["raw"] = raw([HERE])
    run = loop_mod.Run(machine, found, out=lambda line: None)
    assert definition.pending(folder, TRACKER)["definition"]["systems"] == [HERE]
    assert run.project_def.systems == [ELSEWHERE]
