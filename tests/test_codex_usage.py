"""What a Codex session used, and what happens at a limit (item codex-usage): the rollout read beside
the stream, its limits as a rate report, the account asked through the app server, and the cost by
the account's prices. Sessions run on `fake_codex.py`; the last tests run the Codex installed here,
if there is one, against loopback."""
import base64
import json
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agentloop import accounts, config, engine, loop, runner, session, usage
from agentloop.config import ConfigError

from model_server import ModelServer, call, say
from test_codex import CODEX, FAKE, LIMIT, Fake as FakeCodex, home, plays, real, spec  # noqa: F401 - home is a fixture
from test_codex_worker import parsed
from test_engine import bare_run

RESET = 4_000_000_000
PRICES = {"made-up": {"input": 2.0, "cachedInput": 0.5, "output": 10.0}}
# One turn of the fake: 60 fresh, 40 cached, 10 out.
TURN = (60 * 2.0 + 40 * 0.5 + 10 * 10.0) / 1_000_000


class Fake(FakeCodex):
    def app_server(self, program):
        return [sys.executable, str(FAKE), "app-server"]


def window(used: float, minutes: int | None = 300, resets: int | None = RESET) -> dict:
    return {"used_percent": used, "window_minutes": minutes, "resets_at": resets}


def limits(primary: dict | None, secondary: dict | None = None, **more) -> dict:
    return {"limit_id": "codex", "primary": primary, "secondary": secondary, "credits": None, "rate_limit_reached_type": None, **more}


def asked(used: int, **more) -> dict:
    """What the app server answers, in its camelCase."""
    return {"ordinaryUsageAllowed": None, "rateLimits": {"limitId": "codex", "secondary": None, "credits": None, "primary": {
        "usedPercent": used, "windowDurationMins": 300, "resetsAt": RESET}}, **more}


CREDITS = {"has_credits": True, "unlimited": False, "balance": "12"}


# Its limits, as Claude's report

def test_its_limits_take_the_shape_of_claudes_report():
    # The weekly window first: each is told by its length.
    rate = engine.codex_rate(limits(window(7, 10080, RESET + 9), window(42.5)))
    assert rate == {"status": "allowed", "isUsingOverage": False, "unifiedWindows": {
        "five_hour": {"utilization": 0.425, "resetsAt": RESET}, "seven_day": {"utilization": 0.07, "resetsAt": RESET + 9}}}
    assert usage.usage_line(rate, ".codex").startswith("Usage on .codex: 5-hour 42% used, resets ")
    assert engine.codex_rate(asked(42)["rateLimits"]) == engine.codex_rate(limits(window(42)))


def test_a_full_window_refuses_until_the_last_full_one_resets():
    both = engine.codex_rate(limits(window(100), window(100, 10080, RESET + 9)))
    assert usage.blocked(both) and (both["rateLimitType"], both["resetsAt"]) == ("seven_day", RESET + 9)
    one = engine.codex_rate(limits(window(100), window(99, 10080, RESET + 9)))
    assert usage.blocked(one) and (one["rateLimitType"], one["resetsAt"]) == ("five_hour", RESET)
    assert usage.blocked(engine.codex_rate(limits(None, rate_limit_reached_type="workspace_member_credits_depleted")))
    assert usage.blocked(engine.codex_rate(limits(window(50)), allowed=False))


def test_spending_credits_is_extra_usage():
    rate = engine.codex_rate(limits(window(100), credits=CREDITS))
    assert usage.using_overage(rate) and not usage.blocked(rate) and rate["resetsAt"] == RESET
    assert usage.over_limit(rate, {"overage": 0.0}, {}, 0).window == "overage"
    # Not while the plan's own allowance lasts, nor once the credits are spent.
    assert not usage.using_overage(engine.codex_rate(limits(window(99), credits=CREDITS)))
    spent = engine.codex_rate(limits(window(100), credits={**CREDITS, "has_credits": False}))
    assert usage.blocked(spent) and not usage.using_overage(spent)


@pytest.mark.parametrize("minutes, key", [(299, "five_hour"), (10079, "seven_day"), (43200, "days_30"), (60, "hours_1"), (90, "minutes_90"), (None, "window")])
def test_a_windows_name(minutes, key):
    assert list(engine.codex_rate(limits(window(1, minutes)))["unifiedWindows"]) == [key] and config.WINDOW.match(key)


@pytest.mark.parametrize("given", [None, {}, limits(None), "odd", {"primary": "odd"}])
def test_limits_that_say_nothing(given):
    assert engine.codex_rate(given) is None


# The rollout

def test_a_session_says_what_it_used(tmp_path, home, monkeypatch):
    plays(tmp_path, monkeypatch, [["limits", limits(window(20))], ["shell", "ls"], ["limits", limits(window(30))], ["say", "done"]])
    seen = []
    r = session.run_session(spec(tmp_path, home, Fake(), prices=PRICES), lambda e: seen.append(e) if e.kind == "rate" else None)
    assert r.rate["unifiedWindows"]["five_hour"]["utilization"] == 0.3 and seen
    assert r.context == 100 and r.spent == session.Spent(pytest.approx(TURN), 60, 40, 0, 10, 0)


def test_a_session_with_no_price_has_tokens_and_no_cost(tmp_path, home, monkeypatch):
    plays(tmp_path, monkeypatch, [["say", "done"]])
    r = session.run_session(spec(tmp_path, home, Fake(), prices={"another": PRICES["made-up"]}))
    assert r.spent == session.Spent(0.0, 60, 40, 0, 10, unpriced=110) and r.rate is None


def line(kind: str, **payload) -> str:
    return json.dumps({"type": kind, "payload": payload}) + "\n"


def counted(given: int, cached: int, output: int, rate: dict | None = None) -> str:
    used = {"input_tokens": given, "cached_input_tokens": cached, "output_tokens": output}
    return line("event_msg", type="token_count", info={"total_token_usage": used, "last_token_usage": {"input_tokens": given}}, rate_limits=rate)


def test_each_models_tokens_have_their_own_price(tmp_path):
    """A triage on one model and its build on another, in one rollout: and the limits of the first
    are not news to the second."""
    saved = tmp_path / "rollout.jsonl"
    saved.write_text(line("turn_context", model="small") + counted(1000, 400, 100, limits(window(100))))
    prices = {"small": {"input": 1.0, "cachedInput": 0.0, "output": 1.0}, "large": {"input": 10.0, "cachedInput": 1.0, "output": 100.0}}
    rollout = engine.Rollout(lambda name: saved, prices, "sid")
    assert not rollout.read("sid") and rollout.rate is None
    with saved.open("a") as more:
        more.write(line("turn_context", model="large") + counted(3000, 1400, 300, limits(window(5))) * 2 + '{"type": "event')
    assert rollout.read("sid") and not usage.blocked(rollout.rate)
    assert rollout.spent == session.Spent(pytest.approx((700 + 1000 * 10 + 1000 * 1 + 200 * 100) / 1e6), 1600, 1400, 0, 300)
    # The line that was cut short is read once it is whole.
    with saved.open("a") as more:
        more.write('_msg", "payload": {"type": "token_count", "rate_limits": ' + json.dumps(limits(window(6))) + "}}\n")
    assert rollout.read("sid") and rollout.rate["unifiedWindows"]["five_hour"]["utilization"] == 0.06


def test_extra_usage_is_told_of_while_the_session_works_not_as_it_ends(tmp_path):
    saved = tmp_path / "rollout.jsonl"
    saved.write_text("")
    seen = []
    reader = engine.CodexReader(lambda e: seen.append(e.kind), rollout=engine.Rollout(lambda name: saved))
    reader.line(json.dumps({"type": "thread.started", "thread_id": "sid"}))
    shell = {"id": "1", "type": "command_execution", "command": "ls", "exit_code": 0}
    reader.line(json.dumps({"type": "item.completed", "item": shell}))
    saved.write_text(counted(10, 0, 1, limits(window(100), credits=CREDITS)))
    reader.line(json.dumps({"type": "item.completed", "item": {"id": "2", "type": "agent_message", "text": "done"}}))
    reader.line(json.dumps({"type": "turn.completed", "usage": {}}))
    assert "rate" not in seen
    reader.finish()
    assert "rate" not in seen and usage.using_overage(reader.result.rate)

    reader = engine.CodexReader(lambda e: seen.append(e.kind), rollout=engine.Rollout(lambda name: saved))
    reader.line(json.dumps({"type": "thread.started", "thread_id": "sid"}))
    reader.line(json.dumps({"type": "item.started", "item": shell}))
    assert seen[-1] == "rate"


# Asking the account

def probe(tmp_path: Path, home: Path) -> usage.Probe:
    return Fake().probe("codex", CODEX.account_variables(str(home)), None, tmp_path / "made")


def test_the_account_is_asked_through_the_app_server(tmp_path, home, monkeypatch):
    script = plays(tmp_path, monkeypatch)
    assert probe(tmp_path, home) == usage.Probe(False)
    script.write_text(json.dumps({"runs": [], "asked": [asked(100), asked(3), asked(3, ordinaryUsageAllowed=False)]}))
    full, back, refused = (probe(tmp_path, home) for _ in range(3))
    assert not full.back and full.rate["resetsAt"] == RESET
    assert back.back and back.rate["unifiedWindows"]["five_hour"]["utilization"] == 0.03
    assert not refused.back
    assert CODEX.app_server("codex") == ["codex", "app-server"]


def test_an_app_server_that_says_nothing_is_ended(tmp_path, home, monkeypatch):
    monkeypatch.setattr(engine, "APP_SERVER_TIMEOUT", 1)
    its = Fake()
    its.app_server = lambda program: [sys.executable, "-c", "import time; time.sleep(60)"]
    began = time.monotonic()
    assert its.probe("codex", {}, None, tmp_path) == usage.Probe(False) and time.monotonic() - began < 30
    its.app_server = lambda program: [str(tmp_path / "gone")]
    assert its.probe("codex", {}, None, tmp_path) == usage.Probe(False)


def test_check_usage(tmp_path, home, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    script = plays(tmp_path, monkeypatch)
    script.write_text(json.dumps({"runs": [], "asked": [asked(100), asked(3)]}))
    its = Fake()
    its.find_program = lambda setting=None: "codex"
    monkeypatch.setattr(engine, "of", lambda account: its)
    account = config.Account("w", engine="codex", codex=str(home), limits={"five_hour": 0.8})
    still = accounts.check_usage(account)
    assert still.reported and still.over.window == "five_hour"
    assert accounts.check_usage(account).over is None
    assert accounts.last_usage("w")[1]["unifiedWindows"]["five_hour"]["utilization"] == 0.03


# The loop

class Moved(usage.Clock):
    """A clock that a sleep moves on."""

    def __init__(self, at: float):
        self.at = at

    def now(self):
        return self.at

    def sleep(self, seconds):
        self.at += seconds


def on_codex(tmp_path, home, monkeypatch, prices: dict) -> loop.Run:
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    run = bare_run(tmp_path, monkeypatch, Fake())
    del run.wait_limit
    run.account.codex, run.account.prices = str(home), prices
    run.variables = CODEX.session_variables(str(home))
    run.clock = Moved(RESET - 3600)
    return run


ROUTE = {"model": "", "effort": "high"}


@pytest.mark.parametrize("answers, waits", [([], 3660), ([asked(100), asked(2)], None)])
def test_a_limit_is_waited_out_and_the_session_resumed(tmp_path, home, monkeypatch, answers, waits):
    """To its reset when the account does not answer; sooner when it says the limit has lifted."""
    script = plays(tmp_path, monkeypatch, [["say", "Half."]], [["limits", limits(window(100))], ["fail", LIMIT]], [["say", "COMMIT: it: done"]])
    script.write_text(json.dumps({**json.loads(script.read_text()), "asked": answers}))
    run = on_codex(tmp_path, home, monkeypatch, PRICES)
    run.settings["askEveryMinutes"] = 10
    began = run.clock.now()
    run.run_phase("triage", {"handle": "it"}, ROUTE, "ours", False, None)
    assert run.run_phase("build", {"handle": "it"}, ROUTE, "ours", True, None)["result"] == "COMMIT: it: done"
    waited = run.clock.now() - began
    assert abs(waited - waits) <= 5 if waits else 1200 <= waited < 1300
    started = json.loads(script.read_text())["started"]
    assert len({s["name"] for s in started}) == 1 and "resume" in started[2]["argv"]
    assert run.phase.cost == pytest.approx(TURN) and run.run_cost == pytest.approx(2 * TURN)
    assert run.status["cost"] == round(2 * TURN, 4) and run.status["unpriced"] == 0 and run.session_context == 100
    assert accounts.last_usage("w")[1]["unifiedWindows"]["five_hour"]["utilization"] == (0.02 if answers else 1.0)


def refused_with_no_report(tmp_path, home, monkeypatch, *answers: dict) -> tuple[loop.Run, list[dict]]:
    """A one-turn call that Codex refuses with a sentence and no report, then answers: its run, 40
    minutes before the reset, and what the status said at each sleep."""
    script = plays(tmp_path, monkeypatch, [["fail", LIMIT]], [["say", "Filed."]])
    script.write_text(json.dumps({**json.loads(script.read_text()), "asked": list(answers)}))
    run = on_codex(tmp_path, home, monkeypatch, PRICES)
    run.clock.at = RESET - 2400
    seen, sleep = [], run.clock.sleep

    def slept(seconds):
        kept = accounts.last_usage("w")
        seen.append({**run.status, "kept": kept and kept[1]})
        sleep(seconds)

    run.clock.sleep = slept
    folder = tmp_path / "quick-add"
    folder.mkdir()
    assert run._one_turn("File it.", ROUTE, folder, "it", "It waits").final["result"] == "Filed."
    return run, seen


def moments(seen: list[dict]) -> list[float]:
    """Each time the status said the wait would end, in order."""
    return list(dict.fromkeys(datetime.fromisoformat(s["until"]).timestamp() for s in seen))


def test_a_refusal_with_no_report_waits_to_the_reset_the_account_names(tmp_path, home, monkeypatch):
    run, seen = refused_with_no_report(tmp_path, home, monkeypatch, asked(100))
    # Two calls in all: the one refused, and the one made a minute after the reset.
    assert RESET + 60 <= run.clock.now() <= RESET + 65
    assert moments(seen) == [RESET + 60] and seen[0]["state"] == "waiting" and seen[0]["limit"] == "five_hour"
    # The account's other loops have the report from the start of the wait.
    assert seen[0]["kept"]["resetsAt"] == RESET
    assert sum("Rate limited (five_hour)" in line for line in run.lines) == 1


def test_a_later_asking_moves_the_wait(tmp_path, home, monkeypatch):
    later = asked(100)
    later["rateLimits"]["primary"]["resetsAt"] = RESET + 1200
    run, seen = refused_with_no_report(tmp_path, home, monkeypatch, asked(100), later)
    assert moments(seen) == [RESET + 60, RESET + 1260] and run.clock.now() >= RESET + 1260
    assert sum("Rate limited" in line for line in run.lines) == 2


def test_with_no_reset_named_the_wait_is_an_hour(tmp_path, home, monkeypatch):
    run, seen = refused_with_no_report(tmp_path, home, monkeypatch)
    assert moments(seen) == [RESET + 1200] and run.clock.now() >= RESET + 1200


def test_an_account_said_to_be_usable_is_not_called_again_at_once(tmp_path, home, monkeypatch):
    run, seen = refused_with_no_report(tmp_path, home, monkeypatch, asked(2))
    # Until the next asking, half an hour on.
    assert 1800 <= run.clock.now() - (RESET - 2400) < 1900 and any(usage.LIFTED_LINE in line for line in run.lines)


def test_only_an_engine_asked_for_nothing_is_asked_as_a_wait_begins():
    assert engine.CODEX.probe_is_free and not engine.CLAUDE.probe_is_free
    clock, times = Moved(0), []
    probe = lambda: times.append(clock.now()) or usage.Probe(False)  # noqa: E731
    usage.wait_out(None, ask_every=30, probe=probe, killed=lambda: False, clock=clock)
    assert times == [1800]
    times.clear()
    # Nor is one whose refusal named its reset.
    usage.wait_out({"status": "rejected", "resetsAt": clock.now() + 60}, ask_every=30, probe=probe, killed=lambda: False, clock=clock, ask_first=True)
    assert times == []


def test_tokens_with_no_price_are_said_as_tokens(tmp_path, home, monkeypatch):
    plays(tmp_path, monkeypatch, [["say", "Half."]], [["say", "COMMIT: it: done"]])
    run = on_codex(tmp_path, home, monkeypatch, {})
    for kind, resume in (("triage", False), ("build", True)):
        run.run_phase(kind, {"handle": "it"}, ROUTE, "ours", resume, None)
    assert (run.status["cost"], run.status["unpriced"]) == (0.0, 220)
    assert sum("110 tokens, with no price set]" in x for x in run.lines) == 2 and "$" not in "".join(run.lines)
    assert loop.spent_text(1.5) == "$1.5" and loop.spent_text(0.0) == "$0"
    assert loop.spent_text(1.5, 34_200) == "$1.5 and 34k tokens with no price set"
    status = runner.LoopStatus("l", "p", "running", alive=True, cost=0.0, unpriced=34_200)
    assert "34k tokens" in status.line() and "$" not in status.line()


# Its prices

def test_the_prices_of_an_account(tmp_path):
    given = {"gpt-x.1": {"input": 2, "cachedInput": 0, "output": 10.5}}
    assert parsed(tmp_path, engine="codex", prices=given).prices == {"gpt-x.1": {"input": 2.0, "cachedInput": 0.0, "output": 10.5}}
    assert parsed(tmp_path, engine="codex", prices=None).prices == {}
    for wrong, where in (([], "prices"), ({"m": {"input": 1, "output": 2}}, "prices.m"), ({"m": 3}, "prices.m"),
                         ({"m": {"input": None, "cachedInput": 1, "output": 2}}, "prices.m.input"),
                         ({"m": {"input": 1, "cachedInput": -1, "output": 2}}, "prices.m.cachedInput")):
        with pytest.raises(ConfigError, match=f"accounts\\[0\\].{where}: "):
            parsed(tmp_path, engine="codex", prices=wrong)
    with pytest.raises(ConfigError, match="prices are a Codex account's"):
        parsed(tmp_path, prices=given)


# The Codex installed here

@real
def test_the_installed_codexs_rollout(tmp_path, home):
    with ModelServer([call("exec_command", cmd="echo a")], [say("COMMIT: it: done")]) as model:
        # The headers OpenAI's answers say an account's limits in.
        for name, value in (("primary-used-percent", "42.5"), ("primary-window-minutes", "300"), ("primary-reset-at", RESET)):
            model.headers[f"x-codex-{name}"] = str(value)
        (home / "config.toml").write_text(model.config)
        r = session.run_session(spec(tmp_path, home, program=CODEX.find_program(), prices=PRICES))
    assert r.rate["unifiedWindows"] == {"five_hour": {"utilization": 0.425, "resetsAt": RESET}}
    assert r.context == 100 and r.spent == session.Spent(pytest.approx(2 * TURN), 120, 80, 0, 20)


@real
def test_the_installed_codex_tells_an_accounts_limits(tmp_path, home):
    """With a made-up login, and OpenAI's part played on loopback."""
    resets = int(time.time()) + 3600  # Codex reads it as 32 bits: RESET is past that.

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            full = {"used_percent": 100, "limit_window_seconds": 18000, "reset_after_seconds": 3600, "reset_at": resets}
            said = {"plan_type": "plus", "rate_limit": {"allowed": False, "limit_reached": True, "primary_window": full, "secondary_window": None}}
            body = json.dumps(said if self.path.endswith("/usage") else {}).encode()
            self.send_response(200 if self.path.endswith("/usage") else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    part = lambda given: base64.urlsafe_b64encode(json.dumps(given).encode()).rstrip(b"=").decode()  # noqa: E731
    token = ".".join([part({"alg": "none"}), part({"exp": int(time.time()) + 86400, "https://api.openai.com/auth": {
        "chatgpt_plan_type": "plus", "chatgpt_account_id": "made-up"}}), "x"])
    (home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "OPENAI_API_KEY": None, "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                               "tokens": {"id_token": token, "access_token": token, "refresh_token": "x", "account_id": "made-up"}}))
    (home / "config.toml").write_text(f'chatgpt_base_url = "http://127.0.0.1:{http.server_address[1]}/backend-api"\n'
                                      'cli_auth_credentials_store = "file"\ncheck_for_update_on_startup = false\n[analytics]\nenabled = false\n')
    try:
        answer = CODEX.probe(CODEX.find_program(), CODEX.account_variables(str(home)), None, tmp_path / "logs")
    finally:
        http.shutdown()
        http.server_close()
    assert not answer.back and (answer.rate["rateLimitType"], answer.rate["resetsAt"]) == ("five_hour", resets)
