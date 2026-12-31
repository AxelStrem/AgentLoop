"""The Godot plugin that files a report from inside a running game (item godot-overlay,
godot/addons/agentloop_feedback): Godot runs a small project of its own, fixtures/godot, with
--headless, whose script presses the overlay's keys and buttons, and the report goes to
overseer-server on loopback, as test_quick_add serves it. Skipped where no Godot is found:
AGENTLOOP_GODOT names it, else PATH. CI has a job that runs these on the official builds."""
import http.server
import json
import os
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_quick_add import RECORDED, TYPED, served, tool  # noqa: F401 - served is the fixture

HERE = Path(__file__).resolve().parent
ADDON = HERE.parent / "godot" / "addons" / "agentloop_feedback"


@pytest.fixture
def game(tmp_path):
    """The project with the plugin in it, and what runs a scenario of its main.gd."""
    named = os.environ.get("AGENTLOOP_GODOT")
    if named and not Path(named).is_file():
        pytest.fail("AGENTLOOP_GODOT names no file")
    program = named or shutil.which("godot")
    if not program:
        pytest.skip("no Godot: set AGENTLOOP_GODOT")
    project = tmp_path / "game"
    shutil.copytree(HERE / "fixtures" / "godot", project)
    shutil.copytree(ADDON, project / "addons" / "agentloop_feedback")
    home = tmp_path / "home"
    home.mkdir()
    # Godot's settings and user folders, on each system.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OVERSEER_", "AGENT", "GAME_"))}
    env.update({k: str(home) for k in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA")})

    def run(*args, engine=(), **more):
        done = subprocess.run([program, "--headless", *engine, "--path", str(project), *(["--", *args] if args else [])],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env={**env, **more},
                              stdin=subprocess.DEVNULL, timeout=90)
        said = done.stdout + done.stderr
        results = [json.loads(line[7:]) for line in done.stdout.splitlines() if line.startswith("RESULT ")]
        assert results, said
        return SimpleNamespace(results=results, result=results[0], said=said)

    return SimpleNamespace(run=run, project=project, home=home)


def _clean(run):
    assert "SCRIPT ERROR" not in run.said and "ERROR:" not in run.said, run.said
    return run.result


def _filed(served):
    """The requests a loop would file, but for those the tracker had already."""
    done = tool(served, "inbox")
    assert done.returncode == 0, done.stderr
    return [r for r in json.loads(done.stdout)["requests"] if r["text"] and r["added"] not in (TYPED, RECORDED)]


def _server(served):
    """The test server's address, and the file of the key the fixture made up for it."""
    return served.env["OVERSEER_URL"], str(served.tmp / "agent.key")


def test_a_report_is_filed_with_words_pictures_and_facts(served, game):
    run = game.run("report", *_server(served), "draw", GAME_REVISION="abc123 + local changes")
    result = _clean(run)
    assert result["paused"] and result["asked_settings"]
    # Typing goes to the overlay and not to the game.
    assert result["typed"].lower() == "x" and result["keys_seen"] == 0
    assert result["lines"] == 4 and result["after_undo"] == 3
    # A key pasted where its file belongs is refused, and kept nowhere.
    assert "not the key itself" in result["pasted"]
    assert result["said"] == "" and not result["open"]
    assert not result["paused_after"]

    [request] = _filed(served)
    assert request["owner"] == "agent"
    text = request["text"]
    # The words are first, and as they were typed: only a part's own text has places for files.
    assert text.startswith('The sun is "too big".\nMake it smaller {{screenshot.webp}}\n\n![the game, with')
    pictures = re.findall(r"!\[[^\]]*\]\((images/proj/[^)]+\.webp)\)", text)
    assert len(pictures) == 2
    marked, clean = ((served.root / "agent" / p).read_bytes() for p in pictures)
    assert marked != clean and all(p[:4] == b"RIFF" and p[8:12] == b"WEBP" for p in (marked, clean))
    assert "- scene: `res://main.tscn`" in text and "- commit: abc123 + local changes" in text
    assert "- engine: Godot 4." in text

    key = Path(_server(served)[1]).read_text(encoding="utf-8")
    kept = [f.read_text(encoding="utf-8", errors="replace") for f in game.home.rglob("settings.cfg")]
    assert len(kept) == 1 and "agent.key" in kept[0]
    assert key not in kept[0] and "osk_" not in kept[0] and key not in run.said and key not in text


def test_a_report_with_nothing_drawn_has_the_clean_picture_only(served, game):
    assert _clean(game.run("report", *_server(served)))["said"] == ""
    [request] = _filed(served)
    assert request["text"].count("](images/proj/") == 1


def test_a_part_adds_a_section_and_a_file_that_fetch_reads(served, game):
    assert _clean(game.run("contributor", *_server(served)))["said"] == ""
    [request] = _filed(served)
    path = re.search(r"The state: `tracker.py fetch (feedback/[\w-]+/state\.txt\.gz)`", request["text"]).group(1)
    assert request["text"].index("The state:") < request["text"].index("Sent from inside the game:")
    done = tool(served, "fetch", path)
    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip()).read_text(encoding="utf-8") == "as it was"


@pytest.fixture
def losing(served):
    """A way to the server that passes everything on, but drops its answer to the first append.
    `asked` holds the route of each request."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def pass_on(self):
            asked.append(self.path.partition("?")[0])
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
            request = urllib.request.Request(served.env["OVERSEER_URL"] + self.path, data=body, method=self.command, headers={
                k: v for k, v in self.headers.items() if k.lower() in ("authorization", "content-type")})
            try:
                with urllib.request.urlopen(request, timeout=10) as answer:
                    code, raw = answer.status, answer.read()
            except urllib.error.HTTPError as error:
                code, raw = error.code, error.read()
            if asked[-1] == "/v1/append" and asked.count("/v1/append") == 1:
                self.close_connection = True
                return
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PUT = pass_on

        def log_message(self, *args):
            pass

    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    yield SimpleNamespace(url=f"http://127.0.0.1:{proxy.server_port}", asked=asked)
    proxy.shutdown()
    proxy.server_close()


def test_trying_again_sends_nothing_twice(served, game, losing):
    result = _clean(game.run("retry", losing.url, _server(served)[1]))
    assert "could not be reached" in result["first"] and "send it again" in result["first"]
    assert result["words"] == "Once only"
    assert result["second"] == "" and not result["open"]
    assert losing.asked.count("/api/save_overseer_image") == 1 and losing.asked.count("/v1/append") == 1
    [request] = _filed(served)
    assert request["text"].startswith("Once only")


def test_a_wrong_key_is_said_and_the_report_stays(served, game, tmp_path):
    wrong = tmp_path / "wrong.key"
    wrong.write_text("osk_not_a_key_of_theirs", encoding="utf-8")
    run = game.run("report", _server(served)[0], str(wrong))
    assert run.result["open"] and "does not accept the key" in run.result["said"]
    assert "osk_not_a_key_of_theirs" not in run.said and _filed(served) == []


def test_closing_puts_the_game_back_and_asks_before_losing_words(game):
    assert _clean(game.run("cancel")) == {
        "opened": True, "empty_closed": True, "still_paused": True, "nothing_said": "Say what it is about first.",
        "asked": True, "closed": True, "paused": False}


def test_the_editor_turns_it_on_and_off(game):
    file = game.project / "project.godot"
    text = file.read_text(encoding="utf-8")
    text = re.sub(r"\[autoload\]\n\n.*\n", '[editor_plugins]\n\nenabled=PackedStringArray("res://addons/tester/plugin.cfg")\n', text)
    file.write_text(text, encoding="utf-8")
    run = game.run(engine=("--editor",))
    assert "SCRIPT ERROR" not in run.said, run.said
    on, off = run.results
    assert on["autoload"].endswith("addons/agentloop_feedback/feedback.gd") and on["hotkey"] == "F9"
    assert off["autoload"] == ""
