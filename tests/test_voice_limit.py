"""A usage limit that stops a transcript's clean-up call is waited out as a session's is (item
transcribe-wait): the loop is marked waiting until the limit resets, the item stays claimed, and the
call is made again after it - not given up on and tried again at every look. Driven on a bare Run
whose sessions, probes and tracker calls are stubbed, as test_transcribe_only drives its loop."""
import json
from pathlib import Path
from types import SimpleNamespace

from agentloop import accounts, colours, config, engine, loop, session, usage, voice

REFUSED = {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": 1_800_003_600}


class Clock:
    """Time that moves on by each sleep; `on_sleep` sees the number of sleeps so far."""

    def __init__(self, on_sleep=None):
        self.at = 1_800_000_000.0
        self.slept = 0
        self.on_sleep = on_sleep

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept += 1
        self.at += seconds
        if self.on_sleep:
            self.on_sleep(self.slept)


def refused() -> session.SessionResult:
    return session.SessionResult(final={"is_error": True, "result": "You've hit your limit", "subtype": "success"},
                                 rate=REFUSED)


def answered(text: str = "Clear words.") -> session.SessionResult:
    return session.SessionResult(final={"is_error": False, "result": text, "subtype": "success"},
                                 rate={"status": "allowed"}, model="claude-sonnet-5-5")


def bare_run(tmp_path: Path, monkeypatch, results, clock=None) -> loop.Run:
    """A Run with only what `transcribe` and `_clean_up` read. `results` is what each clean-up call
    returns, in turn; each status written is kept in `run.states`."""
    run = object.__new__(loop.Run)
    folder = tmp_path / "loop"
    folder.mkdir()
    run.project = "proj"
    run.loop_dir = folder
    run.log_dir = folder
    run.status_file = folder / "status.json"
    run.stop_file = folder / "stop"
    run.kill_file = folder / "kill"
    run.session_settings = folder / "session-settings.json"
    run.status = {}
    run.settings = {**config.DEFAULTS, "transcribe": {"engine": "whisper"}}
    run.clock = clock or Clock()
    run.lines = []
    run.out = run.lines.append
    run.paint = colours.plain
    run.killed = False
    run.unheard_failed = {}
    run.variables = {}
    run.run_cost = 0.0
    run.started_at = "20261128-000000"
    run.program = "claude"
    run.tracker = "proj.os"
    run.tracker_env = {}
    run.overseer = None
    run.loop = SimpleNamespace(name="l", overseer=None)
    run.project_env = {}
    run.on_start = None
    run.project_def = SimpleNamespace(description="A project.")
    run.worker = SimpleNamespace(name="acct", claude=None, routes={}, prices={}, sign_in=None, sign_in_kind="login", extra_usage=False,
                                 assigned_only=False)
    run.states = []
    run.claims = []
    run.heard = []
    run.probes = []
    run.calls = 0
    results = list(results)

    status = run._status

    def keep_status(**changes):
        status(**changes)
        if "state" in changes:
            run.states.append((changes["state"], changes.get("limit")))

    run._status = keep_status

    def run_session(spec, on_event=None, on_start=None):
        run.calls += 1
        return results.pop(0)

    def probe(claude, variables, settings, logdir):
        run.probes.append(dict(variables))
        return usage.Probe(False)

    monkeypatch.setattr(session, "run_session", run_session)
    monkeypatch.setattr(engine.CLAUDE, "remove_transcript", lambda *a, **k: None)
    monkeypatch.setattr(session, "session_variables", lambda **k: {"CLAUDE_CONFIG_DIR": "/accounts/acct"})
    monkeypatch.setattr(voice, "cleanup_prompt", lambda **k: "Clean it up.")
    monkeypatch.setattr(voice, "transcribe", lambda path, setting: {"text": "words heard", "language": "en"})
    monkeypatch.setattr(engine.CLAUDE, "probe", probe)
    monkeypatch.setattr(accounts, "save_usage", lambda *a, **k: None)

    sound = {"handle": "voiced", "at": "2026-11-28T18:31:35+00:00", "path": "sounds/proj/a.webm",
             "file": str(folder / "a.webm"), "author": "owner"}

    def tracker(*args):
        if args[0] == "heard":
            run.heard.append(args[1])
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(loop, "_run_tracker", lambda *a, **k: SimpleNamespace(returncode=0, stdout=json.dumps([sound]).encode(), stderr=b""))
    run._tracker = tracker
    run.read_tracker = lambda *args: (
        [] if args[0] == "people" else
        {"title": "Voiced", "comments": [{"at": sound["at"], "body": "![transcribed](a.webm)", "author": "owner"}]})
    run.claim = lambda h, worker=None, hold_only=False: run.claims.append(("claim", h)) or True
    run.release = lambda h: run.claims.append(("release", h))
    run._voice_record = lambda *a: None
    return run


def test_a_limited_cleanup_waits_and_is_made_again(tmp_path, monkeypatch):
    run = bare_run(tmp_path, monkeypatch, [refused(), answered()])
    assert run.transcribe(["voiced"]) is True
    assert run.calls == 2
    assert run.heard == ["voiced"]
    # Claimed through the wait, once: no claim and release at every look.
    assert run.claims == [("claim", "voiced"), ("release", "voiced")]
    assert "voiced" not in run.unheard_failed
    assert ("waiting", "five_hour") in run.states
    assert run.states[-1][0] == "running"
    # It waited until the limit reset, a minute after it.
    assert run.clock.now() >= REFUSED["resetsAt"] + 60
    # Asked whether the account is back in the clean-up call's own variables, every askEveryMinutes.
    assert run.probes and all(p == {"CLAUDE_CONFIG_DIR": "/accounts/acct"} for p in run.probes)
    assert any("Rate limited (five_hour)" in line for line in run.lines)


def test_a_kill_in_the_wait_ends_it_and_lets_go_of_the_item(tmp_path, monkeypatch):
    clock = Clock()
    run = bare_run(tmp_path, monkeypatch, [refused(), answered()], clock)
    clock.on_sleep = lambda slept: run.kill_file.write_text("") if slept >= 3 else None
    assert run.transcribe(["voiced"]) is False
    assert run.calls == 1
    assert run.heard == []
    assert run.claims == [("claim", "voiced"), ("release", "voiced")]
    assert run.killed
    assert "voiced" not in run.unheard_failed


def test_hear_calls_nothing_more_after_a_kill(tmp_path, monkeypatch):
    run = bare_run(tmp_path, monkeypatch, [])
    run.kill_file.write_text("")
    looked = []
    run.read_next = lambda *args: looked.append(args) or {"signal": "empty", "unheard": ["voiced"]}
    run.transcribe = lambda handles: (_ for _ in ()).throw(AssertionError("transcribed after a kill"))
    assert run.hear({"signal": "empty", "unheard": ["voiced"]}) == {"signal": "empty", "unheard": ["voiced"]}
    assert looked == []


def test_a_session_waits_through_the_same_wait(tmp_path, monkeypatch):
    """run_phase waits out a limit through wait_limit, and resumes the session after it."""
    run = bare_run(tmp_path, monkeypatch, [refused(), answered("Done.")])
    run.variables = {"CLAUDE_CONFIG_DIR": "/accounts/session"}
    run.iteration = 1
    run.session_spent = {}
    run.session_context = 0
    run.system_file = None
    run.workdir = tmp_path
    run.state_file = tmp_path / "state.json"
    run.prompt = lambda kind, item, from_: "Work it."
    run._show = lambda event: None
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda *a: True)
    final = run.run_phase("triage", {"handle": "item"}, {"model": "opus", "effort": "medium"}, "sid", False, None)
    assert final["result"] == "Done."
    assert run.calls == 2
    assert ("waiting", "five_hour") in run.states
    assert run.probes and all(p == {"CLAUDE_CONFIG_DIR": "/accounts/session"} for p in run.probes)
