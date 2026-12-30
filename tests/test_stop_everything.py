"""Every loop stopped at once, and the page with them (item stop-everything). The loops here are small
processes that hold the lock and look at the stop and kill files as a loop does."""
import json
import sys
import threading
import time
from pathlib import Path

import pytest

from agentloop import cli, config, loop, runner, server

from test_read_definition import call

SRC = str(Path(loop.__file__).resolve().parents[1])

# `slow` is at work on an item, and looks at the stop file only once told that it is done.
LOOP = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
from agentloop import loop
name = sys.argv[2]
folder = loop.loop_dir(name, name)
time.sleep(0.5 if name == "late" else 0)
with loop.file_lock(loop.lock_path(name, name)):
    for left in ("stop", "kill"):
        loop.remove(folder / left)
    loop.write_json(folder / "status.json", {"state": "running", "pid": os.getpid()})
    while True:
        time.sleep(0.05)
        by = "kill" if (folder / "kill").exists() else "stop" if (folder / "stop").exists() and (name != "slow" or (folder / "done").exists()) else ""
        if by:
            break
    loop.remove(folder / by)
    loop.write_json(folder / "status.json", {"state": "stopped", "pid": os.getpid(), "endedBy": by})
# A process is a moment in exiting once its lock is let go of, longer on a busy machine.
time.sleep(0.5)
"""


@pytest.fixture
def machine(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PYTHONUTF8", "1")
    monkeypatch.setattr(runner, "command", lambda name, setup=False: [sys.executable, "-c", LOOP, SRC, name])
    monkeypatch.setattr(runner, "SWEEP_EVERY", 0.1)
    config.paths().settings.parent.mkdir(parents=True)
    config.paths().settings.write_text(json.dumps({"format": 1, "workers": [{"name": "w", "claude": str(tmp_path)}], "loops": [
        {"name": n, "tracker": f"me/projects/{n}.os", "worker": "w", "settings": {"autoStart": True}} for n in ("quick", "slow", "late")]}))
    r = runner.Runner()
    yield r
    runner.ask_stop_all(kill=True)
    until(lambda: not r.stop_all({"at": time.time(), "kill": True}))


def until(what, seconds: float = 20):
    deadline = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < deadline, "it did not happen in time"
        time.sleep(0.05)


def begin(r, *names):
    for name in names:
        r.start(name)
    until(lambda: all(r.status(n).state == "running" for n in names))


def ended(r, *names) -> bool:
    """Whether the loops have ended: their locks let go of by now, and their processes gone soon
    after. `quit` goes by the lock, while the runner that started a loop counts it as alive until
    its process has exited."""
    settings = config.load_settings()
    if any(runner.held(settings.loop(n)) for n in names):
        return False
    until(lambda: not any(r.status(n).alive for n in names))
    return True


def folder(name: str) -> Path:
    return loop.loop_dir(name, name)


@pytest.fixture
def page(machine):
    made = server.Server(0, token="t" * 24, the_runner=machine)
    serving = threading.Thread(target=made.serve_forever, daemon=True)
    serving.start()
    threading.Thread(target=made.follow_stop_all, args=(0.1,), daemon=True).start()
    made.serving = serving
    yield made
    made.shutdown()
    made.server_close()


def test_quit_ends_every_loop_with_no_page_running(machine, capsys):
    begin(machine, "quick", "slow")
    threading.Timer(1.0, (folder("slow") / "done").touch).start()
    assert cli.main(["quit"]) == 0
    assert "Waiting for 1 to finish: slow" in capsys.readouterr().out
    assert ended(machine, "quick", "slow", "late")
    assert machine.come_back() == []


def test_killed_at_once_whatever_is_at_work(machine):
    begin(machine, "quick", "slow")
    assert cli.main(["quit", "--kill"]) == 0
    assert ended(machine, "quick", "slow", "late")


def test_a_loop_only_just_started_ends_too(machine):
    # It clears the stop file it finds as it begins, so it has to be asked again.
    machine.start("late")
    assert cli.main(["quit"]) == 0
    assert ended(machine, "late")


def test_a_loop_moving_to_a_newer_build_is_not_started_on_it(machine):
    begin(machine, "quick")
    machine.stop("quick")
    until(lambda: not machine.status("quick").alive)
    loop.write_json(folder("quick") / "status.json", {"state": "stopped", "endedBy": "update"})
    assert [name for name, _ in machine.come_back()] == ["quick"]
    runner.ask_stop_all()
    assert machine.come_back() == []
    with pytest.raises(runner.RunnerError, match="every loop was asked to stop"):
        machine.start_after("quick", 2 ** 22 + 1)
    begin(machine, "quick")  # A person may, and it is left alone.
    assert machine.stop_all(runner.stop_all_asked()) == [] and machine.status("quick").alive


def test_the_page_stops_the_loops_and_then_ends(machine, page):
    begin(machine, "quick", "slow")
    status, said = call(page, "POST", "/api/stop-all", {"quit": True})
    assert status == 200 and said["stopAll"] == {"kill": False, "quit": True}
    until(lambda: not machine.status("quick").alive)
    assert machine.status("slow").alive and page.serving.is_alive()
    assert call(page, "POST", "/api/loops/quick/start", {})[0] == 409
    # Not waited for after all.
    call(page, "POST", "/api/stop-all", {"quit": True, "kill": True})
    page.serving.join(20)
    assert not page.serving.is_alive() and ended(machine, "quick", "slow")


def test_the_page_may_be_kept_open(machine, page):
    begin(machine, "slow")
    call(page, "POST", "/api/stop-all", {"quit": True})
    assert call(page, "POST", "/api/stop-all/stay", {})[1]["stopAll"] == {"kill": False, "quit": False}
    (folder("slow") / "done").touch()
    until(lambda: page.stopping_all() is None)
    assert page.serving.is_alive() and ended(machine, "slow")
    (folder("slow") / "done").unlink()
    assert call(page, "POST", "/api/loops/slow/start", {})[0] == 200
    until(lambda: machine.status("slow").state == "running")
    time.sleep(0.5)
    assert machine.status("slow").alive


def test_a_page_opened_after_all_was_stopped_stays(machine):
    runner.ask_stop_all(quit=True)
    later = server.Server(0, token="t" * 24, the_runner=machine)
    later.began = time.time() + 1
    assert later.stopping_all() == {"kill": False, "quit": False}
    later.server_close()


def test_what_is_asked_is_checked(page):
    assert call(page, "POST", "/api/stop-all", {"kill": "yes"})[0] == 400
