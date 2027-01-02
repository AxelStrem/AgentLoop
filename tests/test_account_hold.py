"""Loops that share a Claude account claim nothing while any of them waits out a usage limit (item
pause-group-claims-during-limit-wait): a loop with one account reads the newest report kept under
any name the settings have for it, and pauses between items while it refuses the account - without asking
the account, which would be billed. No claude is run."""
import json
import sys

import pytest

from agentloop import accounts, choose, config, engine, loop, usage

from fake_accounts import own_workers, put_on

NOW = 1_800_000_000.0
LATER = NOW + 3 * 3600
REFUSED = {"status": "rejected", "rateLimitType": "five_hour", "resetsAt": LATER}
USED_UP = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 1.0, "resetsAt": LATER}}}
UNDER = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.2, "resetsAt": LATER}}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    return tmp_path


def machine(home, given: list[dict]) -> config.Settings:
    """Settings with these accounts, their Claude folders made under `home`, and a worker for each of its
    name, on it alone."""
    for w in given:
        if w.get("claude"):
            (home / w["claude"]).mkdir(exist_ok=True)
    path = config.paths().settings
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = {**config.empty_settings(), "claude": sys.executable,
           "accounts": [{**w, "claude": str(home / w["claude"]) if w.get("claude") else None} for w in given],
           "workers": own_workers(*(w["name"] for w in given))}
    path.write_text(json.dumps(raw), encoding="utf-8")
    return config.load_settings()


class Clock:
    def __init__(self, now: float, step: float = 600.0):
        self.at, self.step, self.slept = now, step, 0

    def now(self) -> float:
        return self.at

    def sleep(self, seconds: float) -> None:
        self.slept += 1
        self.at += self.step


def a_run(settings: config.Settings, name: str, clock, monkeypatch, stop_after: int | None = None) -> loop.Run:
    """A bare run with the account of that name alone."""
    run = object.__new__(loop.Run)
    put_on(run, monkeypatch, settings)
    run.worker, run.account = settings.worker(name), settings.account(name)
    run.settings = dict(config.DEFAULTS)
    run.choosing = False
    run.status = {"state": "running"}
    run.lines, run.statuses = [], []
    run.clock = clock
    monkeypatch.setattr(run, "say", lambda text, colour=None: run.lines.append(text))
    monkeypatch.setattr(run, "_status", lambda **k: run.statuses.append(k))
    monkeypatch.setattr(run, "_stop_asked", lambda why: stop_after is not None and clock.slept >= stop_after)
    return run


def test_refused_holds_until_the_reset():
    assert choose.refused((NOW, REFUSED), NOW) == (f"refused by a usage limit until {usage.clock(LATER)}", LATER)
    assert choose.refused((NOW, REFUSED), LATER + 1) is None
    assert choose.refused((NOW, USED_UP), NOW)[1] == LATER
    assert choose.refused((NOW, USED_UP), NOW, windows=False) is None
    assert choose.refused((NOW, UNDER), NOW) is None
    assert choose.refused(None, NOW) is None
    # Refused with no reset named: held a while after the report came.
    assert choose.refused((NOW, {"status": "rejected"}), NOW + 60)[1] == NOW + choose.REFUSAL_HOLDS
    assert choose.refused((NOW, {"status": "rejected"}), NOW + choose.REFUSAL_HOLDS + 1) is None


def test_the_newest_report_of_the_account_is_read(home):
    settings = machine(home, [{"name": "a", "claude": "c1"}, {"name": "b", "claude": "c1"}, {"name": "x", "claude": "c2"}])
    accounts.save_usage("a", UNDER, NOW - 60)
    accounts.save_usage("b", REFUSED, NOW)
    accounts.save_usage("x", UNDER, NOW)
    a, _, x = settings.accounts
    assert choose.account_report(settings, a) == (NOW, REFUSED)
    assert choose.account_report(settings, x) == (NOW, UNDER)


def test_a_loop_takes_nothing_while_another_on_its_account_waits_out_a_limit(home, monkeypatch):
    """The case of the item: loop 2 is idle on account a while loop 1, on b, the same one by
    another name, waits for the reset. Loop 2 pauses until the reset has passed, and asks nothing."""
    settings = machine(home, [{"name": "a", "claude": "c1"}, {"name": "b", "claude": "c1"}])
    accounts.save_usage("b", REFUSED, NOW)
    monkeypatch.setattr(engine.CLAUDE, "probe", lambda *a, **k: pytest.fail("the account is never asked"))
    clock = Clock(NOW)
    run = a_run(settings, "a", clock, monkeypatch)
    assert run._pause() is None
    assert clock.at >= LATER
    paused = next(s for s in run.statuses if s.get("state") == "paused")
    assert paused["limit"] == "account" and paused["held"].startswith("refused by a usage limit")
    assert {"item": None, "title": None, "kind": None, "session": None} in run.statuses
    assert any("no item is taken" in line for line in run.lines)
    assert run.lines[-1].endswith("a is usable again.")
    assert run.statuses[-1]["state"] == "running" and run.statuses[-1]["held"] is None


def test_a_used_up_window_holds_unless_extra_usage_is_allowed(home, monkeypatch):
    settings = machine(home, [{"name": "a", "claude": "c1"}, {"name": "b", "claude": "c1", "extraUsage": True}])
    accounts.save_usage("a", USED_UP, NOW)
    held = a_run(settings, "a", Clock(NOW), monkeypatch)
    assert held._pause() is None and held.clock.at >= LATER
    allowed = a_run(settings, "b", Clock(NOW), monkeypatch)
    assert allowed._pause() is None and allowed.clock.slept == 0


def test_another_account_or_a_passed_reset_does_not_hold(home, monkeypatch):
    settings = machine(home, [{"name": "a", "claude": "c1"}, {"name": "b", "claude": "c2"}])
    accounts.save_usage("b", REFUSED, NOW)
    other = a_run(settings, "a", Clock(NOW), monkeypatch)
    assert other._pause() is None and other.clock.slept == 0
    late = a_run(settings, "b", Clock(LATER + 1), monkeypatch)
    assert late._pause() is None and late.clock.slept == 0


def test_a_stop_ends_the_hold(home, monkeypatch):
    settings = machine(home, [{"name": "a", "claude": "c1"}])
    accounts.save_usage("a", REFUSED, NOW)
    run = a_run(settings, "a", Clock(NOW), monkeypatch, stop_after=1)
    assert run._pause() == 0
    assert run.statuses[-1] == {"over": None, "held": None}
