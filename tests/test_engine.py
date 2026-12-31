"""The engine behind a worker's sessions (item engine-seam): what Claude is run with, pinned word
for word, so that a change made for another engine cannot change it unseen; and a session whose
program names it itself, carried on under that name wherever the loop carries it on. No claude is
run: the second engine here is a few lines of Python."""
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import colours, config, engine, loop, session, tools, usage

CLAUDE = engine.CLAUDE
ENVIRON = {"MY_TOKEN": "the token", "MY_KEY": "the key"}


def spec(**given) -> session.SessionSpec:
    return session.SessionSpec(**{
        "engine": CLAUDE, "program": "/bin/claude", "session_id": "sid", "resume": False, "prompt": "Work it.",
        "route": session.Route("opus", "high"), "workdir": Path("work"), "system_file": Path("system.md"),
        "settings": Path("settings.json"), "log": Path("log.jsonl"), "variables": {}, **given})


# Claude, as it was before there was a seam

SESSION = ["/bin/claude", "-p", "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose",
           "--settings", "settings.json", "--model", "opus",
           "--append-system-prompt-file", "system.md", "--exclude-dynamic-system-prompt-sections"]
ONE_TURN = ["/bin/claude", "-p", "--output-format", "stream-json", "--verbose", "--model", "opus",
            "--tools", "", "--max-turns", "1", "--session-id", "sid"]


@pytest.mark.parametrize("given, argv", [
    ({}, [*SESSION, "--session-id", "sid", "--effort", "high"]),
    ({"resume": True}, [*SESSION, "--resume", "sid", "--effort", "high"]),
    ({"route": session.Route("opus")}, [*SESSION, "--session-id", "sid"]),
    ({"one_turn": True, "settings": None, "system_file": None}, [*ONE_TURN, "--effort", "high"]),
    ({"one_turn": True, "settings": None, "system_file": None, "route": session.Route("opus")}, ONE_TURN),
])
def test_claudes_command_line(given, argv):
    assert CLAUDE.command_line(spec(**given)) == argv


SETTINGS = """{
  "permissions": {
    "deny": [
      "Bash(git push*)",
      "Bash(git commit*)",
      "PowerShell(git push*)",
      "PowerShell(git commit*)",
      "Read(**/.env)"
    ]
  },
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|PowerShell|Read|Grep|Glob",
        "hooks": [
          {
            "type": "command",
            "command": @PYTHON@,
            "args": [
              @GUARD@
            ],
            "timeout": 10
          }
        ]
      }
    ]
  }
}
"""


def test_claudes_settings_file(tmp_path):
    written = CLAUDE.write_settings(tmp_path / "made" / "settings.json").read_bytes()
    wanted = (SETTINGS.replace("@PYTHON@", json.dumps(sys.executable.replace("\\", "/")))
              .replace("@GUARD@", json.dumps(str(tools.path("guard.py")).replace("\\", "/"))))
    assert written == wanted.encode("utf-8")


def claudes_own(**given) -> dict:
    made = session.session_variables(author="opus (high)", scratch=Path("scratch"), tracker="a/projects/p.os", item="p:it",
                                     engine=CLAUDE, environ=ENVIRON, **given)
    return {k: v for k, v in made.items() if k.startswith(("CLAUDE_", "ANTHROPIC_"))}


def test_claudes_variables(tmp_path):
    shell = {"CLAUDE_CODE_USE_POWERSHELL_TOOL": "1"} if os.name == "nt" else {}
    # None takes the variable out: the default account is the one with no variable at all.
    assert claudes_own() == {"CLAUDE_CONFIG_DIR": None, **shell}
    folder = {"CLAUDE_CONFIG_DIR": str(tmp_path.resolve())}
    assert claudes_own(account=str(tmp_path)) == {**folder, **shell}
    assert claudes_own(account=str(tmp_path), sign_in={"token": "MY_TOKEN"}) == {
        **folder, **shell, "CLAUDE_CODE_OAUTH_TOKEN": "the token", "ANTHROPIC_API_KEY": None}
    assert claudes_own(sign_in={"apiKey": "MY_KEY"}) == {
        "CLAUDE_CONFIG_DIR": None, **shell, "CLAUDE_CODE_OAUTH_TOKEN": None, "ANTHROPIC_API_KEY": "the key"}
    with pytest.raises(session.SessionError, match="^NOT_SET is not set"):
        claudes_own(sign_in={"token": "NOT_SET"})


def test_variables_without_an_engine_hold_nothing_of_a_program():
    made = session.session_variables(author="me", scratch=Path("scratch"), tracker="t", item="")
    assert not [k for k in made if k.startswith(("CLAUDE_", "ANTHROPIC_"))]


def test_the_commands_a_person_is_given(tmp_path):
    folder = str(tmp_path.resolve())
    work = Path("work")
    assert CLAUDE.resume_command("sid", work, None, windows=True) == "cd 'work'; claude --resume sid"
    assert CLAUDE.resume_command("sid", work, None, windows=False) == "cd work && claude --resume sid"
    assert CLAUDE.resume_command("sid", work, folder, windows=True) == f"cd 'work'; $env:CLAUDE_CONFIG_DIR = '{folder}'; claude --resume sid"
    assert CLAUDE.login_command(None, windows=False) == "env -u CLAUDE_CONFIG_DIR claude auth login"
    assert CLAUDE.login_command(folder, windows=True) == f"$env:CLAUDE_CONFIG_DIR = '{folder}'; claude auth login"
    assert CLAUDE.login_argv("c", None) == ["c", "auth", "login"]
    assert CLAUDE.login_argv("c", {"token": "MY_TOKEN"}) == ["c", "setup-token"]
    with pytest.raises(session.SessionError, match="MY_KEY"):
        CLAUDE.login_argv("c", {"apiKey": "MY_KEY"})


def test_what_counts_as_stopped_by_a_limit():
    said = session.SessionResult(final={"is_error": True, "result": "You've hit your limit"})
    refused = session.SessionResult(final={"is_error": True, "result": "no"}, rate={"status": "rejected"})
    fine = session.SessionResult(final={"is_error": False, "result": "the limit is 3"}, rate={"status": "allowed"})
    assert CLAUDE.limited(said) and CLAUDE.limited(refused) and not CLAUDE.limited(fine)
    # An API key has no window to wait for: only a report refusing it counts.
    assert not CLAUDE.limited(said, per_use=True) and CLAUDE.limited(refused, per_use=True)


def test_claudes_stream(tmp_path):
    """A stream read through `run_session`, from a process that writes it: what it adds up to, and
    the id it was given kept."""
    lines = [
        {"type": "system", "subtype": "init", "model": "claude-opus-5-5", "session_id": "another"},
        {"type": "assistant", "message": {"usage": {"input_tokens": 2, "cache_read_input_tokens": 30}, "content": [
            {"type": "text", "text": "Looking."}, {"type": "tool_use", "name": "Read", "input": {"file_path": "a.py"}}]}},
        {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "COMMIT: it: done", "num_turns": 3,
         "duration_ms": 5, "total_cost_usd": 0.5, "modelUsage": {"m": {"inputTokens": 2, "outputTokens": 7}}},
    ]

    class Written(engine.Claude):
        def command_line(self, spec):
            return writes(lines)

    given = spec(engine=Written(), workdir=tmp_path, log=tmp_path / "log.jsonl", state_file=tmp_path / "running.json")
    seen = []
    r = session.run_session(given, seen.append)
    assert [(e.kind, e.text) for e in seen][:3] == [("init", "claude-opus-5-5"), ("text", "Looking."), ("tool", "Read: a.py")]
    assert r.final["result"] == "COMMIT: it: done" and r.rate == {"status": "allowed"} and r.context == 32
    assert (r.turns, r.ms, r.spent.cost, r.spent.output, r.exit_code) == (3, 5, 0.5, 7, 0)
    assert given.session_id == "sid"
    assert json.loads((tmp_path / "running.json").read_text())["resume"].endswith("claude --resume sid")


# Which account a worker is on

def test_same_account_and_the_accounts_found(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    for name in (".claude", ".claude-account2", ".claude-account3"):
        (tmp_path / name).mkdir()
    on = lambda name, claude: config.Worker(name, claude, None)  # noqa: E731
    assert engine.same_account(on("a", None), on("b", str(tmp_path / ".claude")))
    assert not engine.same_account(on("a", None), on("b", str(tmp_path / ".claude-account2")))
    found = CLAUDE.found([on("account3", None), on("b", str(tmp_path / ".claude-account2"))])
    assert [(f.name, f.folder.name) for f in found] == [("account3-2", ".claude-account3")]


# A program that names its sessions itself

def writes(lines: list[dict]) -> list[str]:
    """A command that writes these as its stream."""
    return [sys.executable, "-c", "import sys; sys.stdin.read(); print(sys.argv[1])", "\n".join(json.dumps(x) for x in lines)]


class Naming(engine.Claude):
    """An engine that takes no id and says its own in its first line, as Codex does. `names` are
    what its sessions are called, in turn; `saved` those it has a transcript of."""

    name = "naming"

    def __init__(self, *names: str, saved=(), limits: int = 0):
        self.names, self.saved, self.limits = list(names), set(saved), limits
        self.specs, self.removed = [], []

    def command_line(self, spec):
        self.specs.append((spec.session_id, spec.resume))
        name = spec.session_id if spec.resume else self.names.pop(0)
        stopped = len(self.specs) <= self.limits
        return writes([{"named": name}, {"type": "result", "subtype": "success", "is_error": stopped, "total_cost_usd": 1.0,
                                         "result": "You've hit your limit" if stopped else "COMMIT: it: done"}])

    def reader(self, on_event=None, spec=None):
        inner = engine.ClaudeReader(on_event)

        def line(text: str) -> None:
            said = json.loads(text)
            if "named" in said:
                on_event(session.Event("session", said["named"]))
            else:
                inner.line(text)

        return SimpleNamespace(line=line, finish=inner.finish, result=inner.result)

    def find_transcript(self, session_id, account=None):
        return Path(session_id) if session_id in self.saved else None

    def remove_transcript(self, session_id, account=None):
        self.removed.append(session_id)


def test_running_json_has_the_name_while_the_session_runs(tmp_path):
    state = tmp_path / "running.json"
    given = spec(engine=Naming("theirs"), workdir=tmp_path, log=tmp_path / "log.jsonl", state_file=state)
    during = []
    session.run_session(given, lambda e: during.append(json.loads(state.read_text())) if e.kind == "session" else None)
    assert during[0]["session"] == "theirs" and during[0]["child"] and during[0]["resume"].endswith("--resume theirs")
    after = json.loads(state.read_text())
    assert given.session_id == after["session"] == "theirs" and after["child"] is None


def bare_run(tmp_path, monkeypatch, its: Naming) -> loop.Run:
    """A Run with what `run_phase` and `_one_turn` read, on this engine."""
    monkeypatch.setattr(engine, "of", lambda worker: its)
    run = object.__new__(loop.Run)
    run.loop_dir = run.log_dir = run.workdir = tmp_path
    run.status_file, run.kill_file = tmp_path / "status.json", tmp_path / "kill"
    run.state_file, run.interrupted_file = tmp_path / "running.json", tmp_path / "interrupted.json"
    run.session_settings = run.system_file = None
    run.settings = dict(config.DEFAULTS)
    run.status = {"session": "ours"}
    run.lines = []
    run.out, run.paint, run.clock = run.lines.append, colours.plain, usage.Clock()
    run.variables, run.session_spent = {}, {}
    run.run_cost, run.iteration, run.started_at = 0.0, 1, "20261217-000000"
    run.killed, run.on_start, run.program = False, None, "naming"
    run.tracker, run.overseer, run.project_env = "p.os", None, None
    run.loop = SimpleNamespace(name="l", overseer=None)
    run.worker = SimpleNamespace(name="w", claude=None, routes={}, prices={}, sign_in=None, sign_in_kind=None, extra_usage=False)
    run._worker_now = lambda: run.worker
    run.prompt = lambda kind, item, from_: "Work it."
    run.wait_limit = lambda *args, **named: True
    return run


def phase(run: loop.Run, resume: bool = False) -> dict | None:
    return run.run_phase("build", {"handle": "it"}, {"model": "opus"}, "ours", resume, None)


def test_the_loop_carries_the_session_on_under_its_name(tmp_path, monkeypatch):
    its = Naming("theirs", saved={"theirs"}, limits=1)
    run = bare_run(tmp_path, monkeypatch, its)
    loop.write_json(run.interrupted_file, {"item": "it", "session": "ours", "scratch": "scratch/ours"})
    assert phase(run)["result"] == "COMMIT: it: done"
    # Stopped by a limit and resumed, then resumed again for the next prompt.
    phase(run, resume=True)
    assert its.specs == [("ours", False), ("theirs", True), ("theirs", True)]
    # The record a next start reads; the scratch folder keeps the name the loop made it with.
    assert json.loads(run.interrupted_file.read_text()) == {"item": "it", "session": "theirs", "scratch": "scratch/ours"}
    assert run.status["session"] == "theirs" and list(run.session_spent) == ["theirs"]
    assert run.resume_command("ours").endswith("--resume theirs")
    # What the session had used is not counted again when it is carried on.
    assert run.run_cost == 1.0
    assert loop.Run.engine_ids == {}


def test_a_session_begun_afresh_has_its_new_name(tmp_path, monkeypatch):
    its = Naming("first", "second", limits=1)
    run = bare_run(tmp_path, monkeypatch, its)
    loop.write_json(run.interrupted_file, {"item": "it", "session": "ours"})
    phase(run)
    # The first was never saved: there is nothing to resume.
    assert its.specs == [("ours", False), ("ours", False)]
    assert json.loads(run.interrupted_file.read_text())["session"] == "second"
    assert run.engine_id("ours") == "second" and run.run_cost == 2.0


def test_anothers_record_is_left_alone(tmp_path, monkeypatch):
    """A session resolving a conflict before the item: the record is the cut-off session's."""
    run = bare_run(tmp_path, monkeypatch, Naming("theirs"))
    run.status = {"session": "item's"}
    loop.write_json(run.interrupted_file, {"item": "it", "session": "item's"})
    phase(run)
    assert json.loads(run.interrupted_file.read_text())["session"] == "item's" and run.status["session"] == "item's"


def test_a_one_turn_calls_transcript_is_removed_by_its_name(tmp_path, monkeypatch):
    its = Naming("theirs")
    run = bare_run(tmp_path, monkeypatch, its)
    r = run._one_turn("Clean it up.", {"model": "sonnet"}, tmp_path, "it", "waits")
    assert r.final["result"] == "COMMIT: it: done" and its.removed == ["theirs"]
