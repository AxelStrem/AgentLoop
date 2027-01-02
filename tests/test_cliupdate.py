"""claude and codex kept up to date (item brew-cli-updates): which command updates a program, by
where it is; the move from Homebrew's claude-code to claude-code@latest, and what puts claude back
when it is cut off; and that no update happens under a session, or keeps a loop from running.
`brew`, `claude` and `codex` are made up: the commands are caught where the module runs them."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from agentloop import cliupdate, config, loop, server, session

from fake_accounts import own_workers


class Machine:
    """A made-up Homebrew prefix and home. `bin/<name>` stands for the link brew makes: what it
    leads to is in `real`, so that no test needs the right to make links, which Windows withholds."""

    def __init__(self, tmp: Path):
        self.prefix = tmp / "brew"
        self.bin = self.prefix / "bin"
        self.bin.mkdir(parents=True)
        self.brew = self.bin / "brew"
        self.brew.touch()
        self.real: dict[str, Path] = {}
        self.versions: dict[str, str] = {}
        self.ran: list[str] = []
        self.said: list[str] = []
        self.fails: set[str] = set()
        self.newest = "2.0"

    def program(self, name: str, real: Path) -> str:
        path = self.bin / name
        path.touch()
        self.real[str(path)] = real
        self.versions[str(path)] = "1.0"
        return str(path)

    def cask(self, token: str, name: str) -> str:
        return self.program(name, self.prefix / "Caskroom" / token / "1.0" / name)

    def run(self, argv, on_start=None, stopped=None, **more) -> str:
        line = " ".join([Path(argv[0]).name, *argv[1:]])
        self.ran.append(line)
        if stopped and stopped():
            raise cliupdate.Stopped
        if line in self.fails:
            raise cliupdate.UpdateError(f"{line} failed")
        claude = self.bin / "claude"
        if "uninstall" in argv:
            claude.unlink()
        elif "install" in argv:
            self.cask(argv[-1], "claude")
            self.versions[str(claude)] = self.newest
        elif "upgrade" in argv or argv[1:] == ["update"]:
            for path in self.versions:
                self.versions[path] = self.newest
        return ""

    def update(self, program: str, engine: str = "claude", **more) -> bool:
        return cliupdate.update(program, engine, self.said.append, **more)


@pytest.fixture
def machine(tmp_path, monkeypatch) -> Machine:
    made = Machine(tmp_path)
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    monkeypatch.setenv("AGENTLOOP_UPDATE_CLIS", "1")
    for name in ("CODEX_RELEASE", "AGENTLOOP_CODEX", "DISABLE_UPDATES", "DISABLE_AUTOUPDATER",
                 "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"):
        monkeypatch.delenv(name, raising=False)
    real = os.path.realpath
    monkeypatch.setattr(cliupdate.os.path, "realpath", lambda p, **k: str(made.real.get(str(p)) or real(p, **k)))
    monkeypatch.setattr(cliupdate, "_run", made.run)
    monkeypatch.setattr(cliupdate, "version", lambda p: made.versions.get(p) if os.path.exists(p) else None)
    return made


UPDATED = "claude was updated: 1.0 to 2.0."


@pytest.mark.parametrize("token, name", [("claude-code@latest", "claude"), ("codex", "codex")])
def test_a_cask_is_upgraded_alone(machine, token, name):
    assert machine.update(machine.cask(token, name), name)
    assert machine.ran == ["brew update --quiet", f"brew upgrade --cask {token}"]
    assert machine.said[-1] == f"{name} was updated: 1.0 to 2.0."


def test_a_formula_is_upgraded_as_one(machine):
    machine.update(machine.program("codex", machine.prefix / "Cellar" / "codex" / "1.0" / "bin" / "codex"), "codex")
    assert machine.ran == ["brew update --quiet", "brew upgrade --formula codex"]


def test_the_programs_own_installs_update_themselves(machine, tmp_path):
    machine.update(machine.program("claude", tmp_path / ".local/share/claude/versions/1.0"))
    machine.update(machine.program("codex", tmp_path / ".codex/packages/standalone/bin/codex"), "codex")
    assert machine.ran == ["claude update", "codex update"]


def test_in_the_container_codex_is_updated_by_the_images_script(machine, tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_CODEX", "1")
    monkeypatch.setattr(cliupdate.shutil, "which", lambda name: f"/usr/local/bin/{name}")
    machine.update(machine.program("codex", tmp_path / ".codex/packages/standalone/bin/codex"), "codex")
    assert machine.ran == ["agentloop-ensure-codex"]


def test_any_other_install_is_left_and_said_once(machine, tmp_path, monkeypatch):
    program = machine.program("codex", tmp_path / "npm" / "codex.js")
    machine.update(program, "codex")
    monkeypatch.setattr(cliupdate, "EVERY", 0)
    machine.update(program, "codex")
    assert machine.ran == [] and len(machine.said) == 1 and "not updated by AgentLoop" in machine.said[0]


# claude-code to claude-code@latest

MOVE = ["brew update --quiet", "brew fetch --cask claude-code@latest", "brew uninstall --cask claude-code",
        "brew install --cask claude-code@latest"]


def test_the_stable_cask_is_replaced_by_the_latest(machine):
    program = machine.cask("claude-code", "claude")
    machine.update(program)
    assert machine.ran == MOVE
    assert machine.said[-1] == UPDATED and "claude-code@latest" in machine.said[-2]
    assert cliupdate.kind_of(program, "claude").token == "claude-code@latest"
    assert not cliupdate._replacing().exists()


def test_a_failed_download_removes_nothing(machine):
    program = machine.cask("claude-code", "claude")
    machine.fails = {MOVE[1]}
    machine.update(program)
    assert machine.ran == MOVE[:2] and os.path.exists(program)
    assert "stays at 1.0" in machine.said[-1]


def test_a_failed_install_puts_the_stable_one_back(machine):
    program = machine.cask("claude-code", "claude")
    machine.fails = {MOVE[3]}
    machine.update(program)
    assert machine.ran == [*MOVE, "brew install --cask claude-code"]
    assert cliupdate.kind_of(program, "claude").token == "claude-code"
    assert "was put back" in machine.said[-1] and not cliupdate._replacing().exists()


def test_a_claude_lost_in_the_move_is_installed_at_the_next_start(machine):
    program = machine.cask("claude-code", "claude")
    machine.fails = {MOVE[3], "brew install --cask claude-code"}
    machine.update(program)
    assert not os.path.exists(program) and "is missing" in machine.said[-1]
    # Offline still: kept for the start after.
    cliupdate.settle(machine.said.append)
    assert cliupdate._replacing().exists() and "by hand" in machine.said[-1]
    machine.fails = set()
    cliupdate.settle(machine.said.append)
    assert os.path.exists(program) and not cliupdate._replacing().exists()


# When

def test_it_looks_once_in_six_hours_but_at_each_deploy_for_homebrews(machine, tmp_path):
    program = machine.cask("codex", "codex")
    assert machine.update(program, "codex")
    assert not machine.update(program, "codex")
    assert len(machine.ran) == 2
    assert machine.update(program, "codex", deploy=True)
    own = machine.program("claude", tmp_path / ".local/share/claude/versions/1.0")
    assert machine.update(own) and not machine.update(own, deploy=True)
    checked = json.loads((cliupdate._folder() / "checked.json").read_text())
    checked[program]["at"] = time.time() - cliupdate.EVERY - 1
    (cliupdate._folder() / "checked.json").write_text(json.dumps(checked))
    assert machine.update(program, "codex")


def test_a_session_on_the_program_holds_its_update_back(machine):
    claude, codex = machine.cask("claude-code@latest", "claude"), machine.cask("codex", "codex")
    with cliupdate.in_use("claude"):
        assert not machine.update(claude)
        assert machine.ran == []
        assert machine.update(codex, "codex")
    assert list(cliupdate._sessions().iterdir()) == []
    # Not counted as looked at: the next item's try is not six hours off.
    assert machine.update(claude)


def test_a_dead_sessions_file_holds_nothing_back(machine):
    cliupdate._sessions().mkdir(parents=True)
    (cliupdate._sessions() / "claude-1-dead.lock").touch()
    assert machine.update(machine.cask("claude-code@latest", "claude"))
    assert list(cliupdate._sessions().iterdir()) == []


def test_a_session_waits_for_an_update_and_an_update_for_no_one(machine, monkeypatch):
    monkeypatch.setattr(cliupdate, "WAIT", 0.3)
    program = machine.cask("codex", "codex")
    with loop.file_lock(cliupdate._update_lock()):
        assert not machine.update(program, "codex")
        began = time.monotonic()
        # A wait that runs out keeps no session from running.
        with cliupdate.in_use("codex"):
            assert time.monotonic() - began >= 0.3


def test_an_error_in_a_session_comes_out_of_it(machine):
    with pytest.raises(session.SessionError):
        with cliupdate.in_use("claude"):
            raise session.SessionError("no")
    assert list(cliupdate._sessions().iterdir()) == []


# Off

@pytest.mark.parametrize("name, value, engine", [
    ("AGENTLOOP_UPDATE_CLIS", "0", "claude"), ("CODEX_RELEASE", "0.178.0", "codex"), ("DISABLE_UPDATES", "1", "claude"),
    ("DISABLE_AUTOUPDATER", "true", "claude"), ("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "0", "claude")])
def test_a_switch_leaves_the_program_alone(machine, monkeypatch, name, value, engine):
    monkeypatch.setenv(name, value)
    assert not machine.update(machine.cask("codex", engine), engine)
    assert machine.ran == machine.said == []


def test_the_containers_latest_is_no_pin(machine, monkeypatch):
    monkeypatch.setenv("CODEX_RELEASE", "latest")
    assert machine.update(machine.cask("codex", "codex"), "codex")


def test_the_setting(machine):
    raw = config.empty_settings()
    config.save_settings({**raw, "updateClis": False})
    assert not cliupdate.enabled()
    config.save_settings({**raw, "updateClis": True})
    assert cliupdate.enabled()
    with pytest.raises(config.ConfigError, match="updateClis"):
        config.parse_settings({**raw, "updateClis": "no"}, config.paths().settings)


# Failures, and a kill

def test_a_failed_update_is_said_and_the_version_kept(machine):
    machine.fails = {"brew update --quiet"}
    assert machine.update(machine.cask("codex", "codex"), "codex")
    assert machine.said[-1] == "codex could not be updated, and stays at 1.0: brew update --quiet failed"


def test_a_kill_between_commands_stops_it_unstamped(machine):
    program = machine.cask("claude-code", "claude")
    assert not machine.update(program, stopped=lambda: True)
    assert machine.ran == MOVE[:1] and os.path.exists(program)
    assert machine.update(program)


def python(code: str) -> list[str]:
    return [sys.executable, "-c", code]


def test_a_command_is_named_for_a_kill_only_while_it_runs():
    named = []
    assert cliupdate._run(python("print('hi')"), on_start=named.append) == "hi"
    assert named[0].pid and named[1:] == [None]


def test_a_commands_failure_says_its_last_line():
    with pytest.raises(cliupdate.UpdateError, match="exit code 3: no network"):
        cliupdate._run(python("print('trying'); print('no network'); raise SystemExit(3)"))
    with pytest.raises(cliupdate.UpdateError, match="could not be started"):
        cliupdate._run(["no-such-program-here"])


def test_a_command_that_hangs_is_ended(monkeypatch):
    monkeypatch.setattr(cliupdate, "LIMIT", 1)
    began = time.monotonic()
    with pytest.raises(cliupdate.UpdateError, match="was ended after"):
        cliupdate._run(python("import time; time.sleep(60)"))
    assert time.monotonic() - began < 20


# serve

def test_on_a_deploy_the_accounts_programs_are_updated_then_the_loops_started(machine, monkeypatch):
    claude = machine.cask("claude-code@latest", "claude")
    raw = config.empty_settings()
    raw.update(claude=claude, accounts=[{"name": "a", "claude": None}, {"name": "b", "claude": None}], workers=own_workers("a"))
    config.save_settings(raw)
    cliupdate.then(lambda: machine.ran.append("loops"), machine.said.append).join(20)
    assert machine.ran == ["brew update --quiet", "brew upgrade --cask claude-code@latest", "loops"]


def test_the_loops_start_whatever_the_update_does(machine, monkeypatch):
    def broken(say):
        raise RuntimeError

    monkeypatch.setattr(cliupdate, "on_deploy", broken)
    cliupdate.then(lambda: machine.ran.append("loops"), machine.said.append).join(20)
    assert machine.ran == ["loops"] and "RuntimeError" in machine.said[0]


@pytest.mark.parametrize("on", ["0", "1"])
def test_serve_starts_the_loops_either_way(machine, monkeypatch, on):
    monkeypatch.setenv("AGENTLOOP_UPDATE_CLIS", on)
    config.save_settings(config.empty_settings())
    seen = []
    monkeypatch.setattr(cliupdate, "on_deploy", lambda say: seen.append("update"))
    monkeypatch.setattr(server, "restart_loops_left", lambda runner: seen.append("loops"))

    def forever(self):
        deadline = time.monotonic() + 20
        while "loops" not in seen and time.monotonic() < deadline:
            time.sleep(0.02)

    monkeypatch.setattr(server.Server, "serve_forever", forever)
    assert server.serve(0) == 0
    assert seen == (["update", "loops"] if on == "1" else ["loops"])
