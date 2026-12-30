"""What a session leaves running is ended with it (item 9g45): claude starts each command in a session
of its own, which the end of claude's process group does not reach. The processes here are real, and
sleep; the loop is the bare Run of test_resume."""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agentloop import loop, runner, session

from test_held_items import READY, shown
from test_resume import bare_run, done, repo  # noqa: F401 - a fixture
from test_start_afresh import SRC, folder  # noqa: F401 - a fixture

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows ends a tree, and finds none that lost its parent")

# Starts a command in a session of its own, as claude does, whose own child is in it too; writes both
# pids, and then waits for them or, told to, leaves them without a parent.
CLAUDE = """
import subprocess, sys, time
inner = "import subprocess, sys, time; p = subprocess.Popen(['sleep', '120']); print(p.pid, flush=True); time.sleep(120)"
command = subprocess.Popen([sys.executable, "-c", inner], stdout=subprocess.PIPE, text=True, start_new_session=True)
print(command.pid, command.stdout.readline().strip(), flush=True)
if sys.argv[1] == "waits":
    time.sleep(120)
"""


def running(pid: int) -> bool:
    """Alive, and not a zombie nobody has reaped, as in a container whose init does not."""
    said = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(said) and not said.startswith("Z")


def gone(*pids: int) -> bool:
    deadline = time.monotonic() + 10
    while any(running(pid) for pid in pids):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


@pytest.fixture
def begin():
    """Starts the stand-in for claude with the scratch folder given, and ends all it started."""
    pids, processes = [], []

    def start(scratch: Path | None, how: str) -> tuple[subprocess.Popen, list[int]]:
        process = subprocess.Popen([sys.executable, "-c", CLAUDE, how], stdout=subprocess.PIPE, text=True,
                                   env=session.build_env({"AGENT_SCRATCH": scratch and scratch.as_posix()}), **session._popen_options())
        processes.append(process)
        mine = [int(pid) for pid in process.stdout.readline().split()]
        pids.extend(mine)
        if how == "leaves":
            process.wait()
        assert len(mine) == 2 and all(map(running, mine))
        return process, mine

    yield start
    for pid in [*pids, *(p.pid for p in processes if p.poll() is None)]:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    for process in processes:
        process.wait()
        process.stdout.close()


def test_a_kill_ends_the_commands_in_sessions_of_their_own(begin):
    process, pids = begin(None, "waits")
    runner.end_tree(process.pid)
    assert process.wait(10) == -signal.SIGKILL and gone(*pids)


def test_what_lost_its_parent_is_known_by_its_scratch_folder(begin, tmp_path):
    _, mine = begin(tmp_path / "loop" / "s1", "leaves")
    _, others = begin(tmp_path / "loop-2" / "s1", "leaves")
    _, unmarked = begin(None, "leaves")
    ended = runner.end_left(tmp_path / "loop")
    assert {pid for _, pid in ended} == set(mine) and "sleep" in {name for name, _ in ended}
    assert gone(*mine) and all(map(running, others + unmarked))
    assert runner.end_left(tmp_path / "loop") == []


def test_never_the_process_that_asks_or_one_it_descends_from(tmp_path):
    asks = "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from agentloop import runner; print(runner.end_left(Path(sys.argv[2])))"
    outer = "import subprocess, sys; sys.exit(subprocess.run([sys.executable, '-c', *sys.argv[1:]]).returncode)"
    ran = subprocess.run([sys.executable, "-c", outer, asks, SRC, str(tmp_path)], capture_output=True, text=True, timeout=60,
                         env=session.build_env({"AGENT_SCRATCH": str(tmp_path / "s1")}))
    assert ran.returncode == 0 and ran.stdout.strip() == "[]", ran.stderr


def test_macos_ps_lines():
    home = Path("/Users/me/Application Support/loop/scratch")
    lines = [
        f"  11   501 godot -d A=1 AGENT_SCRATCH={home}/s1 B=2",
        f"  12   501 godot AGENT_SCRATCH={home} B=2",
        f"  13   501 godot AGENT_SCRATCH={home}",
        f"  14   501 godot AGENT_SCRATCH={home} 2/s1 B=2",
        f"  15   501 godot AGENT_SCRATCH={home}-2/s1",
        f"  16   502 godot AGENT_SCRATCH={home}/s1",
        f"  17   501 godot MY_AGENT_SCRATCH={home}/s1",
        "  18   501",
    ]
    assert runner._marked_by_ps(lines, (home,), 501) == {11, 12, 13}


def test_the_processes_read_with_ps_are_those_read_from_proc(monkeypatch):
    if sys.platform != "linux":
        pytest.skip("there is no /proc to compare with")
    mine = runner._parents()[os.getpid()]
    monkeypatch.setattr(sys, "platform", "darwin")
    assert runner._parents()[os.getpid()] == mine == os.getppid()


# The loop

def test_the_loop_ends_it_once_done_with_the_session_not_before_the_build(tmp_path, monkeypatch, repo, begin):
    left, at_build = [], []

    def triage(spec):
        left.extend(begin(run.scratch, "leaves")[1])
        return done("COMMIT: item: planned")

    def build(spec):
        at_build.extend(map(running, left))
        return done()

    run = bare_run(tmp_path, monkeypatch, repo, [triage, build], shown())
    picks = [dict(READY, title="T", stage="filed", complexity="unassigned")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert len(run.specs) == 2 and at_build == [True, True]
    assert gone(*left) and any("Ended what the session left running" in line and str(left[0]) in line for line in run.lines)


def test_a_killed_session_leaves_nothing(tmp_path, monkeypatch, repo, begin):
    left = []

    def killed(spec):
        left.extend(begin(run.scratch, "leaves")[1])
        run.kill_file.touch()
        return session.SessionResult(final=None)

    run = bare_run(tmp_path, monkeypatch, repo, [killed], shown())
    run.read_next = lambda *args: dict(READY, title="T")
    run._loop()
    assert run.killed and gone(*left)


@pytest.mark.parametrize("fails", [False, True])
def test_a_start_ends_what_a_crash_left_and_an_error_what_its_session_did(tmp_path, monkeypatch, repo, begin, fails):
    run = bare_run(tmp_path, monkeypatch, repo, [], shown())
    _, left = begin((run.scratch_of("s2") if fails else run.loop_dir / "scratch" / "s1"), "leaves")

    class Reached(Exception):
        pass

    def first(folder):
        # The start's own look has been: only what a session begun since left is there to end.
        assert gone(*left)
        if fails:
            left[:] = begin(run.scratch_of("s2"), "leaves")[1]
            run.scratch = run.scratch_of("s2")
        raise Reached

    monkeypatch.setattr(loop, "release_left", first)
    monkeypatch.setattr(loop.Run, "_status", lambda self, **changes: None)
    monkeypatch.setattr(loop.Run, "_leave_choice", lambda self: None)
    run.lock_file, run.lock_wait, run.auto = tmp_path / "run.lock", 0.0, False
    with pytest.raises(Reached):
        run.run()
    assert gone(*left)


def test_a_loop_ended_by_force_has_its_sessions_ended_too(folder, tmp_path, begin):
    _, own = begin(folder / "scratch" / "s1", "leaves")
    _, placed = begin(tmp_path / "roomy" / "s1", "leaves")
    loop.write_json(loop.interrupted_path(folder), {"item": "it", "scratch": (tmp_path / "roomy" / "s1").as_posix()})
    stays = ("import os, sys, time; sys.path.insert(0, sys.argv[1]); from agentloop import loop\n"
             "with loop.file_lock(loop.lock_path('p', 'l')):\n"
             "    loop.write_json(loop.loop_dir('p', 'l') / 'status.json', {'state': 'running', 'pid': os.getpid()})\n"
             "    time.sleep(120)\n")
    process = subprocess.Popen([sys.executable, "-c", stays, SRC])
    try:
        deadline = time.monotonic() + 20
        while not (folder / "status.json").exists():
            assert time.monotonic() < deadline and process.poll() is None
            time.sleep(0.05)
        assert runner.Runner().kill("l", grace=0.3).ended_loop
        assert gone(*own, *placed)
    finally:
        process.kill()
        process.wait()
