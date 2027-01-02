"""Extra usage, billed past the plan's allowance, is used by no account unless its `extraUsage` allows
it (item 83ys): a loop pauses on a report of it, no approval lets it go on, and a session at work
is ended on its first report of it and resumed once the window resets, without asking the account
meanwhile."""
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import accounts, colours, config, engine, loop, session, usage

from fake_accounts import account, own_workers, put_on, settings_of

NOW = 1_800_000_000.0
RESETS = NOW + 3600
# What claude reports once a window ran out and the account goes on into its extra usage.
ON_OVERAGE = {"status": "allowed", "isUsingOverage": True, "rateLimitType": "five_hour", "resetsAt": RESETS,
              "unifiedWindows": {"five_hour": {"utilization": 1.0, "resetsAt": RESETS}}}
UNDER = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.85, "resetsAt": RESETS}}}


def settings(tmp_path: Path, given: dict) -> config.Settings:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({**config.empty_settings(), "accounts": [{"name": "w", "claude": None, **given}], "workers": own_workers("w")}), encoding="utf-8")
    return config.parse_settings(json.loads(path.read_text(encoding="utf-8")), path)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    return tmp_path


# The setting

def test_no_extra_usage_by_default(tmp_path):
    account = settings(tmp_path, {}).accounts[0]
    assert account.extra_usage is False
    assert account.enforced_limits == {"overage": 0.0}


def test_extra_usage_allowed_wins_over_old_overage_limit(tmp_path):
    account = settings(tmp_path, {"extraUsage": True, "limits": {"five_hour": 0.8, "overage": 0}}).accounts[0]
    assert account.enforced_limits == {"five_hour": 0.8}


def test_old_overage_limit_still_loads(tmp_path):
    account = settings(tmp_path, {"limits": {"overage": 0, "seven_day": 0.9}}).accounts[0]
    assert account.enforced_limits == {"overage": 0.0, "seven_day": 0.9}


def test_extra_usage_must_be_true_or_false(tmp_path):
    with pytest.raises(config.ConfigError, match="extraUsage"):
        settings(tmp_path, {"extraUsage": "yes"})


# Pausing, and approving

def test_paused_on_a_report_of_extra_usage(home):
    account = settings(home, {}).accounts[0]
    accounts.save_usage("w", ON_OVERAGE, NOW)
    over = accounts.over_limit(account, NOW)
    assert over is not None and over.window == usage.OVERAGE
    assert "approve-limit" not in over.line("w")
    allowed = settings(home, {"extraUsage": True}).accounts[0]
    assert accounts.over_limit(allowed, NOW) is None


def test_extra_usage_is_never_approved(home):
    account = settings(home, {}).accounts[0]
    accounts.save_usage("w", ON_OVERAGE, NOW)
    for window in (None, "overage"):
        with pytest.raises(ValueError, match="extraUsage"):
            accounts.approve(account, window, NOW)
    assert accounts.approvals("w") == {}


def test_approving_a_window_does_not_approve_extra_usage(home):
    account = settings(home, {"limits": {"five_hour": 0.8}}).accounts[0]
    accounts.save_usage("w", UNDER, NOW)
    assert accounts.approve(account, None, NOW).window == "five_hour"
    assert accounts.over_limit(account, NOW) is None
    # Past 100%, on extra usage: the approval of the 5-hour window does not reach it.
    accounts.save_usage("w", ON_OVERAGE, NOW)
    assert accounts.over_limit(account, NOW).window == usage.OVERAGE


def test_an_old_approval_of_extra_usage_is_not_honoured():
    assert usage.over_limit(ON_OVERAGE, {"overage": 0}, {"overage": RESETS}, NOW).window == usage.OVERAGE


# A session at work

def test_guard_ends_the_session_on_its_first_report_of_extra_usage():
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **session._popen_options())
    try:
        started = []
        guard = loop.OverageGuard(False, started.append)
        guard.started(child)
        seen = []
        watch = guard.watch(seen.append)
        watch(session.Event("rate", data=UNDER))
        assert not guard.cut and child.poll() is None
        watch(session.Event("rate", data=ON_OVERAGE))
        assert guard.cut and guard.rate == ON_OVERAGE
        assert child.wait(timeout=30) is not None
        assert started == [child] and len(seen) == 2
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


def test_guard_lets_extra_usage_be_when_allowed():
    guard = loop.OverageGuard(True, None)
    guard.watch(lambda e: None)(session.Event("rate", data=ON_OVERAGE))
    assert not guard.cut


class Clock:
    def __init__(self):
        self.at = NOW

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.at += seconds


def bare_run(tmp_path: Path, monkeypatch, allowed: bool = False) -> loop.Run:
    """A Run with only what `run_phase` and `wait_limit` read; its sessions are stubbed."""
    run = object.__new__(loop.Run)
    folder = tmp_path / "loop"
    folder.mkdir()
    run.loop_dir = run.log_dir = folder
    run.status_file = folder / "status.json"
    run.kill_file = folder / "kill"
    run.session_settings = folder / "session-settings.json"
    run.state_file = None
    run.system_file = None
    run.workdir = folder
    run.status = {}
    run.settings = dict(config.DEFAULTS)
    run.clock = Clock()
    run.lines = []
    run.out = run.lines.append
    run.paint = colours.plain
    run.killed = False
    run.variables = {}
    run.run_cost = 0.0
    run.session_spent = {}
    run.started_at = "20261205-000000"
    run.iteration = 1
    run.program = "claude"
    run.on_start = None
    put_on(run, monkeypatch, settings_of(tmp_path, account("w", extra_usage=allowed)))
    monkeypatch.setattr(run, "prompt", lambda kind, item, from_: "Work the item.")
    monkeypatch.setattr(run, "_keep_rate", lambda rate: None)
    return run


def test_a_session_on_extra_usage_is_ended_and_resumed_after_the_reset(tmp_path, monkeypatch, home):
    run = bare_run(tmp_path, monkeypatch)
    specs, ended, probes = [], [], []

    def run_session(spec, on_event=None, on_start=None):
        specs.append(spec)
        if len(specs) == 1:
            on_start(SimpleNamespace(pid=0, poll=lambda: None))
            on_event(session.Event("rate", data=ON_OVERAGE))
            # Ended by the guard: no result follows.
            return session.SessionResult(rate=ON_OVERAGE)
        return session.SessionResult(final={"is_error": False, "subtype": "success", "result": "done"}, rate=UNDER)

    monkeypatch.setattr(session, "run_session", run_session)
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda *a: Path("t.jsonl"))
    monkeypatch.setattr(loop.OverageGuard, "end", lambda self: ended.append(self.rate))
    monkeypatch.setattr(engine.CLAUDE, "probe", lambda *a: probes.append(a) or usage.Probe(True, UNDER))
    final = run.run_phase("build", {"handle": "it"}, {"model": "opus"}, "sid", False, None)
    assert final["result"] == "done"
    assert ended == [ON_OVERAGE]
    # Waited out to the reset without asking the account, whose answer would be billed.
    assert probes == [] and run.clock.now() >= RESETS
    assert specs[1].resume and specs[1].prompt.startswith(usage.RESUME_PROMPT)
    assert any("extra usage" in line for line in run.lines)


def test_a_wait_stops_asking_once_answered_on_extra_usage(tmp_path, monkeypatch, home):
    run = bare_run(tmp_path, monkeypatch)
    probes = []
    monkeypatch.setattr(engine.CLAUDE, "probe", lambda *a: probes.append(a) or usage.Probe(True, ON_OVERAGE))
    assert run.wait_limit({"status": "rejected", "resetsAt": RESETS})
    assert len(probes) == 1 and run.clock.now() >= RESETS
