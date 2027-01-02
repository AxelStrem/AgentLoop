"""An account whose login is over (item signed-out): its session is ended at the first clear sign,
no loop on the account begins another until a person has signed in again, and the item in hand stays
the loop's, no attempt counted. Nobody's own login is read."""
import ctypes
import json
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from agentloop import accounts, choose, config, engine, fileowner, loop, session, signin

from fake_accounts import put_on
from test_account_hold import NOW, Clock, home as data, machine  # noqa: F401 - a fixture
from test_codex import CODEX, Fake, home, plays, spec  # noqa: F401 - a fixture
from test_resume import bare_run, done, record, repo  # noqa: F401 - a fixture

WHEN = "2026-12-28T10:56:57.{:06}Z "
NOT_SAVED = "ERROR codex_login::auth::manager: Failed to refresh token: This security ID may not be assigned as the owner of this object. (os error 1307)"
REFUSED = ("ERROR codex_models_manager::manager: failed to refresh available models: unexpected status 401 Unauthorized: Provided authentication "
           "token is expired. Please try signing in again., cf-ray: a{0}-TBS, request id: req_{0}, auth error code: token_expired")
USED = "Your access token could not be refreshed because your refresh token was already used. Please log out and sign in again."
CLAUDE_OVER = "Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` to sign in again"
READY = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}


def over(text: str) -> session.SessionResult:
    return session.SessionResult(final={"subtype": "success", "is_error": True, "result": text})


def logged_in(folder, text="{}", at=1_800_000_000):
    (folder / ".credentials.json").write_text(text)
    os.utime(folder / ".credentials.json", (at, at))


# What says so

@pytest.mark.parametrize("its, text, says", [
    (engine.CLAUDE, CLAUDE_OVER, True), (engine.CLAUDE, "Invalid API key · Please run /login", True),
    (engine.CLAUDE, "You've hit your 5-hour limit · resets 2:30am", False), (engine.CLAUDE, "API Error: 500", False),
    (CODEX, USED, True), (CODEX, "You’ve hit your usage limit.", False), (CODEX, "stream disconnected", False)])
def test_what_an_error_says(its, text, says):
    assert (its.signed_out(over(text)) is not None) is says
    assert its.signed_out(session.SessionResult(final={"is_error": False, "result": text})) is None


def test_what_codex_says_aside():
    reader = engine.CodexReader()
    # Not saved while its token still works, and one refused, which it may recover from.
    assert reader.aside(NOT_SAVED) is None and reader.aside(REFUSED.format(1)) is None
    assert "auth.json" in reader.aside(NOT_SAVED)
    assert engine.CodexReader().aside("Failed to refresh token: " + USED) == USED.rstrip(".")
    assert engine.CodexReader().aside("Failed to refresh token: error sending request (os error 10060)") is None


def test_the_session_is_ended_and_says_each_line_once(tmp_path, home, monkeypatch, capfd):
    plays(tmp_path, monkeypatch, [*(["aside", WHEN.format(n) + NOT_SAVED] for n in range(4)), ["aside", WHEN.format(9) + REFUSED.format(1)],
                                  ["aside", WHEN.format(10) + REFUSED.format(2)], ["aside", WHEN.format(11) + NOT_SAVED], ["wait", 60]])
    began = time.monotonic()
    r = session.run_session(spec(tmp_path, home, Fake()))
    assert time.monotonic() - began < 30
    assert "auth.json" in CODEX.signed_out(r) and r.final["is_error"]
    said = capfd.readouterr().err
    assert said.replace("\r", "").count(NOT_SAVED + "\n") == 1 and said.count("cf-ray") == 1 and "(said 5 times: ERROR codex_login" in said


# Whose file it is

@pytest.mark.skipif(os.name != "nt", reason="Windows alone refuses it")
def test_a_file_of_ones_own_may_be_replaced(tmp_path):
    mine = tmp_path / "auth.json"
    mine.write_text("{}")
    assert not fileowner.refused(mine) and not fileowner.refused(tmp_path / "none")
    # Windows' own files are TrustedInstaller's, which only an administrator may make an owner.
    if not ctypes.windll.shell32.IsUserAnAdmin():
        assert fileowner.refused(config.Path(os.environ["SystemRoot"]) / "System32" / "kernel32.dll")


def test_a_login_that_cannot_be_renewed_is_signed_out_of_first(tmp_path, monkeypatch):
    monkeypatch.setattr(fileowner, "refused", lambda path: path.name == "auth.json")
    assert "; codex logout; codex login" in CODEX.login_command(None, windows=True)
    ran = []
    monkeypatch.setattr(accounts.subprocess, "run", lambda argv, env: ran.append(argv) or SimpleNamespace(returncode=0))
    accounts.run_login("codex", config.Account("c", engine="codex", codex=str(tmp_path)))
    assert [argv[1] for argv in ran] == ["logout", "login"]


# Held

def test_held_until_the_login_is_written_anew(data):
    settings = machine(data, [{"name": "a", "claude": "c1"}, {"name": "b", "claude": "c1"}, {"name": "x", "claude": "c2"}])
    a, b, x = settings.accounts
    logged_in(data / "c1")
    signin.note(a, "over", NOW)
    assert signin.lost(settings, a, NOW + 9e6) == signin.lost(settings, b, NOW) == "over" and signin.lost(settings, x, NOW) is None
    # Signed out, on the way to signing in.
    (data / "c1" / ".credentials.json").unlink()
    assert signin.lost(settings, a, NOW) == "over"
    logged_in(data / "c1", at=1_800_000_100)
    assert signin.lost(settings, a, NOW) is None


def test_with_no_file_it_is_tried_again(data):
    settings = machine(data, [{"name": "a", "claude": "c1"}])
    a = settings.accounts[0]
    signin.note(a, "over", NOW)
    assert signin.lost(settings, a, NOW + 60) == "over" and signin.lost(settings, a, NOW + signin.HOLDS + 1) is None
    signin.try_again(a)
    assert signin.lost(settings, a, NOW + 60) is None
    logged_in(data / "c1")
    signin.note(a, "over", NOW)
    signin.try_again(a)
    assert signin.lost(settings, a, NOW) == "over"


def test_a_pick_goes_to_another(data):
    a = machine(data, [{"name": "a", "claude": "c1"}]).accounts[0]
    assert "needs signing in again (over)" in choose.judge(a, None, {}, NOW, signed_out="over").line()


def signed_in_run(tmp_path, monkeypatch, repo, sessions):
    """A run on account `a`, whose login is a file, in a queue of the one item."""
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    settings = machine(tmp_path, [{"name": "a", "claude": "c1"}])
    logged_in(tmp_path / "c1")
    (tmp_path / "first").mkdir()
    run = bare_run(tmp_path / "first", monkeypatch, repo, sessions, {"item": {**READY, "stage": "testing"}})
    put_on(run, monkeypatch, settings)
    picks = [dict(READY)]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    return run


def test_the_loop_waits_for_the_sign_in_and_goes_on(tmp_path, monkeypatch, repo):
    run = signed_in_run(tmp_path, monkeypatch, repo, [lambda spec: over(CLAUDE_OVER), lambda spec: done()])
    states, held = [], []
    monkeypatch.setattr(run, "_status", lambda **k: (states.append(k), run.status.update(k)))

    def sleep(seconds):
        if run.status.get("heldFor") == "login" and not held:
            held.append(loop.read_record(run.interrupted_file))
            logged_in(tmp_path / "c1", "new", 1_800_000_100)

    monkeypatch.setattr(run.clock, "sleep", sleep)
    assert run._loop() == 0
    assert held and held[0]["ended"] == loop.SIGNED_OUT and loop.takes_of(held[0]) == 0
    waiting = next(s for s in states if s.get("heldFor") == "login")
    assert "claude auth login" in waiting["heldDo"] and "a needs signing in again" in waiting["heldWhy"]
    assert len(run.specs) == 2 and any("a is signed in again" in line for line in run.lines)
    assert not run.tried("item", "sonnet") or run.attempts.read_text().count(loop.SIGNED_OUT) == 1


def test_one_renewed_meanwhile_is_tried_once_more(tmp_path, monkeypatch, repo):
    def renewed(spec):
        logged_in(tmp_path / "c1", "by another", 1_800_000_200)
        return over(CLAUDE_OVER)
    run = signed_in_run(tmp_path, monkeypatch, repo, [renewed, lambda spec: done()])
    assert run._loop() == 0
    assert not signin.record_file("a").exists() and len(run.specs) == 2


def test_a_stop_ends_the_wait(tmp_path, monkeypatch, repo):
    run = signed_in_run(tmp_path, monkeypatch, repo, [])
    signin.note(run.account, "over", run.clock.now())
    run.stop_file.write_text("")
    assert run._login_hold() == 0 and run.specs == []
