"""blender.py against a real Blender, two at a time as two loops would have them. Skipped where no
Blender with the MCP add-on is installed, as on the machines that run the suite elsewhere."""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agentloop import tools

TOOL = str(tools.path("blender.py"))


def call(scratch: Path, *args: str, given: str | None = None, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, TOOL, *args], input=given, capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, "AGENT_SCRATCH": str(scratch), **env}, timeout=120)


@pytest.fixture
def scratch(tmp_path):
    yield tmp_path
    for state in tmp_path.rglob("blender.json"):
        call(state.parent, "stop")


@pytest.fixture(scope="module")
def blender(tmp_path_factory):
    folder = tmp_path_factory.mktemp("probe")
    done = call(folder, "start")
    call(folder, "stop")
    if done.returncode:
        pytest.skip("no Blender with the MCP add-on here")


def gone(port: int) -> bool:
    import socket
    for _ in range(60):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=1).close()
        except OSError:
            return True
        time.sleep(0.25)
    return False


def port_of(folder: Path) -> int:
    return json.loads((folder / "blender.json").read_text())["port"]


def test_without_one_it_says_so(tmp_path):
    assert "start it first" in call(tmp_path, "run", "-", given="").stderr
    assert call(tmp_path, "status").stdout.strip() == "not up"
    assert call(tmp_path, "stop").stdout.strip() == "it was not up"


def test_one_that_cannot_start_leaves_nothing(tmp_path):
    done = call(tmp_path, "start", BLENDER=sys.executable)
    assert done.returncode and "did not start" in done.stderr
    assert not (tmp_path / "blender.json").exists()


def test_two_sessions_each_have_their_own_and_keep_their_scene(scratch, blender):
    def session(name: str) -> list[str]:
        here = scratch / name
        assert call(here, "start").returncode == 0
        call(here, "run", "-", given=f"import bpy\nbpy.data.objects.new({name!r}, None)")
        said = call(here, "run", "-", given="import bpy\nprint('héllo')\nresult = {'names': [o.name for o in bpy.data.objects]}").stdout
        assert said.startswith("héllo")
        return json.loads(said.split("\n", 1)[1])["names"]

    with ThreadPoolExecutor(2) as both:
        assert list(both.map(session, ["one", "two"])) == [["one"], ["two"]]
    ports = [port_of(scratch / name) for name in ("one", "two")]
    assert "already" in call(scratch / "one", "start").stderr
    bad = call(scratch / "one", "run", "-", given="raise ValueError('oops')")
    assert bad.returncode == 1 and "ValueError: oops" in bad.stderr
    # Ending one leaves the other.
    assert call(scratch / "one", "stop").stdout.strip() == "stopped" and gone(ports[0])
    assert call(scratch / "two", "status").stdout.startswith("up")


def test_one_left_behind_ends_by_itself(scratch, blender):
    assert call(scratch, "start", BLENDER_IDLE="4").returncode == 0
    assert gone(port_of(scratch))


def test_one_busy_is_not_taken_for_gone_and_stop_ends_it(scratch, blender):
    assert call(scratch, "start").returncode == 0
    port = port_of(scratch)
    with ThreadPoolExecutor(1) as other:
        working = other.submit(call, scratch, "run", "-", given="import time\ntime.sleep(60)")
        time.sleep(2)
        assert "busy" in call(scratch, "status").stdout
        assert call(scratch, "stop").stdout.strip() == "stopped" and gone(port)
        assert "ended during the run" in working.result().stderr
