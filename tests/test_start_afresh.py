"""A new session asked for in the place of a cut-off one (item start-afresh), as a loop is killed or
started: what the runner, the server and the command line do of it. What the loop then does with the
mark is in test_resume.py. The loop here is a small process that holds the lock as one does, never
a real one."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import cli, loop, runner, server

from test_read_definition import call

SRC = str(Path(loop.__file__).resolve().parents[1])
RECORD = {"item": "it", "kind": "build", "session": "s1", "resumes": 1}

# Takes the lock and says it runs; told to, ends as a killed loop does - its record rewritten as it
# ends - and else goes on, whatever it is asked.
LOOP = """
import json, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from agentloop import loop
folder = loop.loop_dir("p", "l")
with loop.file_lock(loop.lock_path("p", "l")):
    import os
    loop.write_json(folder / "status.json", {"state": "running", "pid": os.getpid()})
    while not (sys.argv[2] == "ends" and (folder / "kill").exists()):
        time.sleep(0.05)
    record = loop.read_record(loop.interrupted_path(folder))
    if record:
        loop.write_json(loop.interrupted_path(folder), dict(record, ended="killed"))
    (folder / "kill").unlink()
    loop.write_json(folder / "status.json", {"state": "stopped", "pid": os.getpid()})
"""


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    found = SimpleNamespace(project="p", name="l")
    monkeypatch.setattr(runner.Runner, "_loop", lambda self, name: found)
    monkeypatch.setattr(runner, "busy", lambda found: None)
    monkeypatch.setattr(runner, "comes_back", lambda *a: None)
    monkeypatch.setattr(runner.config, "load_settings", lambda *a: None)
    path = loop.loop_dir("p", "l")
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture
def working(folder):
    """Starts the stand-in loop, and ends it whatever the test did."""
    begun = []

    def begin(how: str) -> None:
        begun.append(subprocess.Popen([sys.executable, "-c", LOOP, SRC, how]))
        deadline = time.monotonic() + 20
        while not (folder / "status.json").exists():
            assert time.monotonic() < deadline and begun[0].poll() is None
            time.sleep(0.05)

    yield begin
    for process in begun:
        if process.poll() is None:
            process.kill()
        process.wait()


def keep(folder: Path, **more) -> None:
    loop.write_json(loop.interrupted_path(folder), dict(RECORD, **more))


def kept(folder: Path) -> dict:
    return json.loads(loop.interrupted_path(folder).read_text(encoding="utf-8"))


@pytest.mark.parametrize("fresh", [True, False])
def test_a_kill_marks_the_record_the_loop_leaves(folder, working, fresh):
    keep(folder)
    working("ends")
    killed = runner.Runner().kill("l", grace=20, fresh=fresh)
    assert killed.fresh is fresh and not killed.ended_loop
    assert kept(folder) == {**RECORD, "ended": "killed", **({"fresh": True} if fresh else {})}


def test_a_kill_by_force_marks_it_too(folder, working):
    keep(folder)
    working("stays")
    killed = runner.Runner().kill("l", grace=0.3, fresh=True)
    assert killed.ended_loop and killed.fresh and kept(folder)["fresh"] is True


def test_a_kill_between_items_has_nothing_to_mark(folder, working):
    working("ends")
    assert runner.Runner().kill("l", grace=20, fresh=True).fresh is False
    assert not loop.interrupted_path(folder).exists()


@pytest.mark.parametrize("before, asked, after", [(False, True, True), (True, False, False), (True, None, True),
                                                  (False, None, False), (True, True, True)])
def test_a_start_marks_it_clears_it_or_leaves_it(folder, monkeypatch, before, asked, after):
    keep(folder, **({"fresh": True} if before else {}))
    monkeypatch.setattr(runner, "command", lambda name, setup=False: [sys.executable, "-c", "pass"])
    r = runner.Runner()
    r.start("l", fresh=asked)
    r._started["l"].wait()
    assert kept(folder) == {**RECORD, **({"fresh": True} if after else {})}


def test_a_start_with_none_cut_off_is_as_any(folder, monkeypatch):
    monkeypatch.setattr(runner, "command", lambda name, setup=False: [sys.executable, "-c", "pass"])
    r = runner.Runner()
    r.start("l", fresh=True)
    r._started["l"].wait()
    assert not loop.interrupted_path(folder).exists()


def test_a_refused_start_leaves_the_record(folder, working):
    keep(folder)
    working("stays")
    with pytest.raises(runner.RunnerError, match="already working"):
        runner.Runner().start("l", fresh=True)
    assert kept(folder) == RECORD


def test_the_status_names_the_cut_off_session_only_while_it_is_not_running(folder, working):
    r = runner.Runner()
    assert r.status("l").cutOff is None
    keep(folder, fresh=True)
    assert r.status("l").cutOff == {"item": "it", "fresh": True, "resumes": 1, "since": None}
    working("stays")
    assert r.status("l").alive and r.status("l").cutOff is None


def test_the_server_passes_on_what_it_is_asked(folder):
    asked = []

    class Fake:
        def start(self, name, fresh=None):
            asked.append(("start", fresh))
            return SimpleNamespace(as_dict=lambda: {"state": "starting"})

        def kill(self, name, fresh=False):
            asked.append(("kill", fresh))
            return runner.Killed(True, False, "it", fresh=fresh)

    page = server.Server(0, token="t" * 24, the_runner=Fake())
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        for body in ({}, {"fresh": True}, {"fresh": False}):
            assert call(page, "POST", "/api/loops/l/start", body)[0] == 200
        assert call(page, "POST", "/api/loops/l/kill", {}) == (200, {
            "ended_session": True, "ended_loop": False, "item": "it", "session": None, "resume": None, "fresh": False})
        assert call(page, "POST", "/api/loops/l/kill", {"fresh": True})[1]["fresh"] is True
        assert call(page, "POST", "/api/loops/l/start", {"fresh": "yes"})[0] == 400
        assert call(page, "POST", "/api/loops/l/kill", {"fresh": 1})[0] == 400
    finally:
        page.shutdown()
        page.server_close()
    assert asked == [("start", None), ("start", True), ("start", False), ("kill", False), ("kill", True)]


def test_the_commands_take_fresh(folder, monkeypatch, capsys):
    asked = []
    marked = [True, False]
    monkeypatch.setattr(runner, "output_path", lambda name: Path("output.log"))
    monkeypatch.setattr(runner.Runner, "start", lambda self, name, why=None, fresh=None: asked.append(fresh) or SimpleNamespace(project="p"))
    monkeypatch.setattr(runner.Runner, "kill", lambda self, name, fresh=False: asked.append(fresh) or
                        runner.Killed(True, False, "it", "s1", "claude --resume s1", fresh and marked.pop(0)))
    assert cli.main(["start", "l"]) == 0 and cli.main(["start", "l", "--fresh"]) == 0
    assert cli.main(["kill", "l"]) == 0
    assert "next start" not in capsys.readouterr().out
    assert cli.main(["kill", "l", "--fresh"]) == 0
    assert "The next start begins a new session on it." in capsys.readouterr().out
    assert cli.main(["kill", "l", "--fresh"]) == 0
    assert "No session was cut off" in capsys.readouterr().out
    assert asked == [None, True, False, True, True]
