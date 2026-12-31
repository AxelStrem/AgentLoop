"""Codex behind the engine interface (item codex-engine): its command line and profile, its stream,
the guard in front of its calls, and a session ended when a call went past it. Sessions run on
`fake_codex.py`; the last tests run the Codex installed here, if there is one, against a made-up
model on loopback. Every one has a CODEX_HOME of its own: none may reach a person's login."""
import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from agentloop import config, engine, session, setup, tools

from model_server import ModelServer, call, say
from test_engine import bare_run

CODEX = engine.CODEX
FAKE = Path(__file__).resolve().parent / "fake_codex.py"
LIMIT = "You’ve hit your usage limit. Upgrade to Pro, or try again at 1:32 AM."


class Fake(engine.Codex):
    """Codex with the fake in the place of its program."""

    def command_line(self, spec):
        return [sys.executable, str(FAKE), *super().command_line(spec)[1:]]


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    """A CODEX_HOME of the test's own - and a home folder, should anything go by the default one."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "nobody"))
    folder = tmp_path / "codex home"
    folder.mkdir()
    return folder


def spec(tmp_path: Path, home: Path, its: engine.Codex = CODEX, **given) -> session.SessionSpec:
    loop_dir = tmp_path / "loops" / "ferry"
    loop_dir.mkdir(parents=True, exist_ok=True)
    (loop_dir / "system.md").write_bytes(b"The guide.\n")
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    return session.SessionSpec(**{
        "engine": its, "program": "codex", "session_id": "ours", "resume": False, "prompt": "Work it.",
        "route": session.Route("", "high"), "workdir": work, "system_file": loop_dir / "system.md", "settings": None,
        "log": tmp_path / "log.jsonl", "variables": CODEX.session_variables(str(home)), "loop_dir": loop_dir, **given})


def plays(tmp_path: Path, monkeypatch, *runs: list) -> Path:
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"runs": runs}))
    monkeypatch.setenv("FAKE_CODEX", str(script))
    return script


# What it is started with

def test_its_command_line(tmp_path, home):
    given = spec(tmp_path, home)
    begins = ["codex", "exec", "-p", "agentloop-ferry"]
    free = ["--dangerously-bypass-approvals-and-sandbox", "--dangerously-bypass-hook-trust"]
    plain = ["--json", "--skip-git-repo-check"]
    assert CODEX.command_line(given) == [*begins, *plain, *free, "-C", str(given.workdir), "-"]
    given.route = session.Route("gpt-6.2-sol", "high")
    given.resume = True
    assert CODEX.command_line(given) == [*begins, "resume", *plain, *free, "-m", "gpt-6.2-sol", "ours", "-"]
    once = spec(tmp_path, home, one_turn=True, system_file=None)
    assert CODEX.command_line(once) == [*begins, *plain, "-s", "read-only", free[1], "-C", str(given.workdir), "-"]


def test_its_profile(tmp_path, home):
    given = spec(tmp_path, home)
    text = 'Say "so", C:\\new\\user, a\ttab, \x1f, \x7f, ’ and \U0001f600.\n' * 2
    given.system_file.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
    (home / "config.toml").write_text('model = "the owner\'s"\n')
    CODEX.prepare(given)
    made = tomllib.loads((home / "agentloop-ferry.config.toml").read_text(encoding="utf-8"))
    assert made["developer_instructions"] == text and made["model_reasoning_effort"] == "high"
    assert "model" not in made and made["features"] == {"hooks": True, "shell_snapshot": False}
    assert made["shell_environment_policy"]["inherit"] == "all"
    hook = made["hooks"]["PreToolUse"][0]
    assert hook["matcher"] == "*" and hook["hooks"][0]["command"] == CODEX.guard_command(given)
    # The owner's own file is never written.
    assert (home / "config.toml").read_text() == 'model = "the owner\'s"\n'
    once = tomllib.loads(CODEX.profile_text(spec(tmp_path, home, one_turn=True, system_file=None)))
    assert "developer_instructions" not in once and once["features"]["shell_tool"] is False
    assert once["hooks"]["PreToolUse"][0]["hooks"][0]["command"].count("--no-tools") == 1


def test_snapshots_left_behind_are_cleared_away(tmp_path, home):
    """Each holds the environment of a session that was killed, its keys included."""
    CODEX.prepare(spec(tmp_path, home))  # There is no folder of them.
    folder = home / "shell_snapshots"
    # A folder of such a name cannot be unlinked, and stops neither the session nor the rest.
    (folder / "a.0.sh").mkdir(parents=True)
    for name in ("b.1.sh", "c.2.sh", "notes.txt"):
        (folder / name).write_text("export KEY=secret\n")
    (home / "auth.json").write_text("{}")
    CODEX.prepare(spec(tmp_path, home))
    assert {p.name for p in folder.iterdir()} == {"a.0.sh", "notes.txt"} and (home / "auth.json").is_file()


def test_the_guards_command_for_each_shell(tmp_path, home, monkeypatch):
    monkeypatch.setattr(sys, "executable", "C:\\My Python\\python.exe")
    given = spec(tmp_path, home, loop_dir=Path("it's") / "ferry")
    guard = str(tools.path("guard.py")).replace("\\", "/")
    assert CODEX.guard_command(given, windows=True) == (
        f"& 'C:/My Python/python.exe' '{guard}' '--marks' 'it''s/ferry/guard-ran'; exit $LASTEXITCODE")
    unix = CODEX.guard_command(given, windows=False)
    assert unix.startswith("'C:/My Python/python.exe' ") and unix.endswith("""--marks 'it'"'"'s/ferry/guard-ran'""")


def test_its_variables(home):
    environ = {"MY_KEY": "the key"}
    none = {"CLAUDE_CODE_OAUTH_TOKEN": None, "ANTHROPIC_API_KEY": None}
    assert CODEX.session_variables(None) == {**none, "CODEX_HOME": None}
    assert CODEX.session_variables(str(home), {"apiKey": "MY_KEY"}, environ) == {
        **none, "CODEX_HOME": str(home.resolve()), "CODEX_API_KEY": "the key"}
    with pytest.raises(session.SessionError, match="^NOT_SET is not set"):
        CODEX.session_variables(None, {"apiKey": "NOT_SET"}, environ)
    with pytest.raises(session.SessionError, match="not with a token"):
        CODEX.session_variables(None, {"token": "MY_KEY"}, environ)
    assert {"CODEX_", "OPENAI_"} <= set(setup.REFUSED_PREFIXES)


def test_its_worker_and_commands(tmp_path, home, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":0")
    on = config.Worker("modeller", None, None, engine="codex", codex=str(home))
    other = config.Worker("claude", None, None)
    assert engine.of(on) is CODEX and engine.of(other) is engine.CLAUDE
    assert CODEX.account(on) == str(home) and not engine.same_account(on, other)
    folder = str(home.resolve())
    assert CODEX.resume_command("sid", Path("work"), None, windows=False) == "cd work && codex resume sid"
    assert CODEX.resume_command("sid", Path("work"), folder, windows=True) == f"cd 'work'; $env:CODEX_HOME = '{folder}'; codex resume sid"
    assert CODEX.login_command(None, windows=False) == "env -u CODEX_HOME codex login"
    assert CODEX.found([]) == []
    (tmp_path / "nobody" / ".codex").mkdir(parents=True)
    (tmp_path / "nobody" / ".codex" / "auth.json").write_text("{}")
    assert [(f.name, f.account) for f in CODEX.found([other])] == [("codex", None)]
    assert CODEX.found([config.Worker("modeller", None, None, engine="codex")]) == []


@pytest.mark.parametrize("system, display, device", [
    ("linux", None, True), ("linux", "DISPLAY", False), ("linux", "WAYLAND_DISPLAY", False),
    ("macos", None, False), ("windows", None, False)])
def test_its_login_where_no_browser_can_come_back(home, monkeypatch, system, display, device):
    monkeypatch.setattr(config, "this_system", lambda: system)
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    if display:
        monkeypatch.setenv(display, ":0")
    login = ["login", "--device-auth"] if device else ["login"]
    assert CODEX.login_argv("c", None) == ["c", *login]
    for account in (None, str(home)):
        assert CODEX.login_command(account, windows=system == "windows").endswith(" codex " + " ".join(login))


@pytest.mark.parametrize("said, state, method", [
    ("Not logged in", "out", None), ("Logged in using ChatGPT", "in", "ChatGPT"),
    ("API key configured - sk-abcde***12345", "in", "API key"), ("It is raining", "unknown", None)])
def test_its_login(home, monkeypatch, said, state, method):
    monkeypatch.setattr(engine, "_run_ended", lambda *args, **named: said.encode())
    login = CODEX.status("codex", str(home))
    assert (login.state, login.method) == (state, method) and "sk-" not in login.line()


def test_its_guide(monkeypatch):
    monkeypatch.setattr(config, "this_system", lambda: "windows")
    text = session.autotask(CODEX)
    assert "## In Codex" in text and "## On Windows" in text and "The Bash tool is Git Bash" not in text
    monkeypatch.setattr(config, "this_system", lambda: "linux")
    assert "## In Codex" in session.autotask(CODEX) and "## On Windows" not in session.autotask(CODEX)


# A session

def test_a_session_and_its_resume(tmp_path, home, monkeypatch):
    script = plays(tmp_path, monkeypatch,
                   [["say", "Looking."], ["shell", "git status"], ["shell", "git push"],
                    ["mcp", "blender", "run_python", {"code": "import bpy"}], ["say", "COMMIT: it: done"]],
                   [["shell", "git diff"], ["say", "COMMIT: it: more"]])
    given = spec(tmp_path, home, Fake())
    seen = []
    r = session.run_session(given, seen.append)
    named = given.session_id
    assert [(e.kind, e.text) for e in seen] == [
        ("session", named), ("init", "of Codex's own choice"), ("text", "Looking."), ("tool", "Shell: git status"),
        ("tool", "exec_command"), ("tool", 'mcp__blender__run_python: {"code":"import bpy"}'),
        ("text", "COMMIT: it: done"), ("result", "")]
    assert (r.final["result"], r.final["is_error"], r.final["subtype"]) == ("COMMIT: it: done", False, "success")
    assert (r.spent.input, r.spent.read, r.spent.output, r.turns, r.exit_code) == (60, 40, 10, 1, 0)
    assert not r.unguarded and not CODEX.limited(r)

    again = spec(tmp_path, home, Fake(), session_id=named, resume=True, prompt="Go on.")
    r = session.run_session(again)
    assert again.session_id == named and r.final["result"] == "COMMIT: it: more" and r.spent.output == 20
    started = json.loads(script.read_text())["started"]
    assert [s["prompt"] for s in started] == ["Work it.", "Go on."] and started[1]["argv"][-2:] == [named, "-"]

    assert CODEX.find_transcript(named, str(home)).name.endswith(f"-{named}.jsonl")
    CODEX.remove_transcript(named, str(home))
    assert CODEX.find_transcript(named, str(home)) is None and CODEX.find_transcript("another", str(home)) is None


def test_a_call_past_the_guard_ends_the_session(tmp_path, home, monkeypatch):
    """Also where the guard did run before other calls: each is held to a mark of its own, and
    those of the session before count for nothing."""
    plays(tmp_path, monkeypatch, [["shell", "ls"], ["shell", "ls"], ["say", "fine"]],
          [["shell", "ls"], ["unhooked", "git push"], ["say", "COMMIT: it: done"]])
    assert not session.run_session(spec(tmp_path, home, Fake())).unguarded
    r = session.run_session(spec(tmp_path, home, Fake()))
    assert r.unguarded and r.final["is_error"] and r.final["result"].startswith("the guard did not run before a command")
    assert not CODEX.limited(r)


def test_an_mcp_call_past_the_guard_is_seen_too(tmp_path):
    reader = engine.CodexReader(marks=tmp_path)
    (tmp_path / "command-1").touch()
    item = {"id": "item_1", "type": "mcp_tool_call", "server": "blender", "tool": "run_python"}
    reader.line(json.dumps({"type": "item.started", "item": item}))
    assert reader.result.unguarded and "an MCP call" in reader.result.final["result"]


def test_what_counts_as_stopped_by_a_limit():
    def ended(message):
        reader = engine.CodexReader()
        reader.line(json.dumps({"type": "turn.failed", "error": {"message": message}}))
        return reader.result

    assert CODEX.limited(ended(LIMIT)) and not CODEX.limited(ended(LIMIT), per_use=True)
    assert not CODEX.limited(ended("the input is over the context limit"))
    assert ended("no such model").final["subtype"] == "error_during_execution"


def test_what_its_events_say():
    seen = []
    reader = engine.CodexReader(lambda e: seen.append((e.kind, e.text)))
    shell = '"C:\\\\Windows\\\\powershell.exe" -Command \'pytest -q\''
    for item in ({"id": "1", "type": "command_execution", "command": shell, "exit_code": 1, "aggregated_output": "a\n2 failed\n"},
                 {"id": "2", "type": "file_change", "changes": [{"path": "a.py", "kind": "add"}], "status": "completed"},
                 {"id": "3", "type": "tool_call", "tool": "exec"}, {"id": "4", "type": "error", "message": "it broke"}):
        reader.line(json.dumps({"type": "item.completed", "item": item}))
    reader.line("not JSON")
    assert seen == [("tool", "Shell: pytest -q"), ("tool_error", "exit 1: 2 failed"), ("tool", "Patch: add a.py"),
                    ("tool_error", "it broke"), ("raw", "not JSON")]


def test_the_loop_waits_a_limit_out_and_resumes(tmp_path, home, monkeypatch):
    script = plays(tmp_path, monkeypatch, [["say", "Half."]], [["shell", "ls"], ["fail", LIMIT]], [["say", "COMMIT: it: done"]])
    run = bare_run(tmp_path, monkeypatch, Fake())
    run.worker.codex = str(home)
    run.variables = CODEX.session_variables(str(home))
    run.run_phase("triage", {"handle": "it"}, {"model": "", "effort": "low"}, "ours", False, None)
    final = run.run_phase("build", {"handle": "it"}, {"model": "", "effort": "high"}, "ours", True, None)
    assert final["result"] == "COMMIT: it: done"
    started = json.loads(script.read_text())["started"]
    assert len({s["name"] for s in started}) == 1 and "resume" in started[2]["argv"]
    # Codex counts the whole session: what the triage had used is not counted again in the build.
    assert (run.phase.output, run.phase.read) == (10, 40)


# The guard

def guarded(tool: str, given, *argv: str, **environ) -> tuple[int, str]:
    done = subprocess.run([sys.executable, str(tools.path("guard.py")), *argv], capture_output=True,
                          input=json.dumps({"tool_name": tool, "tool_input": given}).encode(),
                          env=session.build_env(environ))
    return done.returncode, done.stderr.decode()


def patch(*lines: str) -> dict:
    return {"command": "\n".join(["*** Begin Patch", *lines, "*** End Patch", ""])}


@pytest.mark.parametrize("tool, given, refused", [
    ("Bash", {"command": "git -C x push"}, "git push"),
    ("Bash", {"command": "git status"}, None),
    ("mcp__blender__run_python", {"code": "import os\nos.system('git push')"}, "git push"),
    ("mcp__blender__run_python", {"code": "subprocess.run(['git', '-C', 'x', 'commit', '-m', 'y'])"}, "git commit"),
    ("mcp__blender__run_python", {"steps": [{"code": "open('.env').read()"}]}, ".env"),
    ("mcp__blender__run_python", {"code": "open('C:/keys/agent.key')"}, "key"),
    ("mcp__shell__run", {"argv": ["git", "push"]}, "git push"),
    ("mcp__blender__run_python", {"code": "bpy.ops.mesh.primitive_cube_add()"}, None),
    ("apply_patch", patch("*** Update File: a/.env", "+X=1"), ".env"),
    ("apply_patch", patch("*** Update File: a.txt", "*** Move to: .env.local"), ".env"),
    ("apply_patch", patch("*** Add File: notes.md", "+Never git push, nor read .env."), None),
    ("apply_patch", patch("*** Delete File: C:/keys/agent.key"), "key"),
    ("view_image", {"path": "shot.png"}, None),
    ("Bash", "git push", "git push"),
    ("Bash", ["odd"], None),
])
def test_what_the_guard_refuses(tool, given, refused):
    code, said = guarded(tool, given, OVERSEER_KEY_FILE="C:/keys/agent.key")
    assert code == (2 if refused else 0) and (refused or "") in said


def test_the_guard_keeps_the_loops_key_as_it_does_the_sessions():
    keys = {"OVERSEER_KEY_FILE": "C:/keys/worker.key", "AGENTLOOP_LOOP_KEY_FILE": "C:/keys/shared.key"}
    for command in ("cat C:/keys/worker.key", "cat C:/keys/shared.key", "cat shared.key", "cat $AGENTLOOP_LOOP_KEY_FILE"):
        code, said = guarded("Bash", {"command": command}, **keys)
        assert code == 2 and "key" in said
    assert guarded("Bash", {"command": "cat notes.md"}, **keys)[0] == 0


def test_the_guards_marks(tmp_path):
    marks = ("--marks", str(tmp_path))
    assert guarded("Bash", {"command": "ls"}, *marks)[0] == 0
    assert guarded("mcp__a__b", {}, *marks)[0] == 0
    assert guarded("Bash", {"command": "git push"}, *marks)[0] == 2
    assert sorted(p.name.split("-")[0] for p in tmp_path.iterdir()) == ["call", "command"]
    assert guarded("Bash", {"command": "ls"}, "--no-tools")[0] == 2
    # One that cannot leave its mark refuses: its call would end the session.
    assert guarded("Bash", {"command": "ls"}, "--marks", str(tmp_path / "gone"))[0] == 2


# The Codex installed here

real = pytest.mark.skipif(shutil.which("codex") is None, reason="no codex on PATH")


@real
def test_the_installed_codex_is_guarded_and_resumes(tmp_path, home):
    run = lambda command: [call("exec_command", cmd=command)]  # noqa: E731
    with ModelServer(run("echo guarded"), run("git push origin main"), [say("COMMIT: it: done")],
                     run("git commit -m x"), [say("COMMIT: it: more")]) as model:
        (home / "config.toml").write_text(model.config)
        given = spec(tmp_path, home, program=CODEX.find_program())
        r = session.run_session(given)
        assert r.final["result"] == "COMMIT: it: done" and not r.unguarded
        ran, refused = model.outputs()
        assert "guarded" in ran and "git push is not for the agent" in refused
        assert "The guide." in json.dumps(model.asked[0]) and model.asked[0]["reasoning"]["effort"] == "high"
        assert CODEX.find_transcript(given.session_id, str(home))

        again = spec(tmp_path, home, program=given.program, session_id=given.session_id, resume=True, prompt="Go on.")
        r = session.run_session(again)
        assert again.session_id == given.session_id and r.final["result"] == "COMMIT: it: more"
        assert "git commit is not for the agent" in model.outputs()[-1]
        assert "Work it." in json.dumps(model.asked[-1]) and r.spent.output == 50


@real
def test_the_installed_codex_with_its_hooks_untrusted_is_ended(tmp_path, home):
    """What a Codex update could bring: the hooks skipped, and nothing said of it."""
    class Untrusted(engine.Codex):
        def command_line(self, spec):
            return [x for x in super().command_line(spec) if x != "--dangerously-bypass-hook-trust"]

    with ModelServer([call("exec_command", cmd="echo unguarded")], [say("COMMIT: it: done")]) as model:
        (home / "config.toml").write_text(model.config)
        r = session.run_session(spec(tmp_path, home, Untrusted(), program=CODEX.find_program()))
    assert r.unguarded and r.final["subtype"] == "unguarded"
    # Killed as it was, it leaves no file with its environment in it.
    assert not list(home.glob("shell_snapshots/*"))
