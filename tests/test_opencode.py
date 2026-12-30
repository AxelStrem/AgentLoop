"""OpenCode Go as an engine (item opencode-go): Codex CLI on Go's models, the account's usage and the
list of models asked of Go itself. Go is a server on loopback here, and Codex the fake of
`fake_codex.py`; the last test runs the Codex installed here, if there is one, against loopback.
Nothing reaches the real Go."""
import json
import sys
import threading
import time
import tomllib
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agentloop import accounts, choose, cli, cliupdate, config, engine, loop, opencode, server, session, setup, signin, usage
from agentloop.config import ConfigError

from model_server import ModelServer, call as calls, say as says
from test_check_usage import call
from test_choose import a_loop, reach, settings_of
from test_codex import FAKE, plays, real
from test_codex_usage import Moved, counted, line
from test_codex_worker import READY, on_worker, parsed
from test_engine import bare_run
from test_resume import repo  # noqa: F401 - repo is a fixture

RESET = 4_000_000_000
KEY = "oc_sk_a_secret"
# What the real one refused a wrong key with, through Codex.
WRONG_KEY = "unexpected status 401 Unauthorized: Invalid credential, url: https://opencode.ai/inference/go/openai/v1/responses"


def listed(name: str, **more) -> dict:
    """A model as Go lists it."""
    return {"id": name, "name": name.upper(), "type": "chat", "modalities": {"input": ["text", "image/png"]},
            "capabilities": {"reasoning": {"supported": True, "effort": ["low", "high", "max"]}}, "limit": {"context": 1_000_000},
            "cost": {"text": {"input": {"price": 2, "cache": {"read": 0.5}}, "output": {"price": 10}}}, **more}


def meters(rolling: int = 1, weekly: int = 11, monthly: int = 50) -> dict:
    """Go's usage: a meter at 100 is one used up. Each resets a while after the one before it."""
    def meter(percent: int, after: int) -> dict:
        at = datetime.fromtimestamp(RESET + after, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return {"status": "rate-limited" if percent >= 100 else "ok", "percent": percent, "resetsAt": at}

    return {"rolling": meter(rolling, 0), "weekly": meter(weekly, 1000), "monthly": meter(monthly, 2000)}


class Go:
    """Go on loopback: `usage`, what it answers for the key, the first of them until it is the last,
    each a dict or (status, kind of error); and `models`, its list, None for a server in trouble."""

    def __init__(self):
        self.usage: list = [meters()]
        self.models: list | None = [listed("glm-5.3"), listed("plain", modalities={"input": ["text"]}, capabilities={}, cost={}),
                                    listed("beam-contributor"), listed("grok-4.7"), listed("embedder", type="embedding")]
        self.asked: list[tuple[str, str | None]] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                outer.asked.append((self.path, self.headers.get("Authorization")))
                status, said = 200, {}
                if self.path == "/v1/models":
                    status, said = (200, {"data": outer.models}) if outer.models is not None else (503, {})
                elif self.headers.get("Authorization") != f"Bearer {KEY}":
                    status, said = 401, {"type": "error", "error": {"type": "AuthError", "message": "Unauthorized"}}
                else:
                    answer = outer.usage.pop(0) if len(outer.usage) > 1 else outer.usage[0]
                    status, said = (200, {"usage": answer}) if isinstance(answer, dict) else (answer[0], {"error": {"type": answer[1]}})
                body = json.dumps(said).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/elsewhere")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self._http.server_address[1]}"
        threading.Thread(target=self._http.serve_forever, daemon=True).start()

    def close(self):
        self._http.shutdown()
        self._http.server_close()


class Fake(engine.OpenCode):
    """The engine with the fake in the place of Codex."""

    def command_line(self, spec):
        return [sys.executable, str(FAKE), *super().command_line(spec)[1:]]

    def own_catalog(self, program):
        return [sys.executable, str(FAKE), *super().own_catalog(program)[1:]]


@pytest.fixture
def go(tmp_path, monkeypatch):
    """Go, and a machine whose worker's key is in GO_KEY; no key of this machine's own is used."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    for name in ("OPENCODE_API_KEY", "OPENCODE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GO_KEY", KEY)
    monkeypatch.setattr(opencode, "_failed", {})
    made = Go()
    monkeypatch.setattr(engine.OpenCode, "base", made.base)
    yield made
    made.close()


SIGN_IN = {"apiKey": "GO_KEY"}


def spec(tmp_path: Path, its: engine.OpenCode, **given) -> session.SessionSpec:
    loop_dir, work = tmp_path / "loops" / "ferry", tmp_path / "work"
    for folder in (loop_dir, work):
        folder.mkdir(parents=True, exist_ok=True)
    (loop_dir / "system.md").write_bytes(b"The guide.\n")
    return session.SessionSpec(**{
        "engine": its, "program": "codex", "session_id": "ours", "resume": False, "prompt": "Work it.",
        "route": session.Route("glm-5.3", "high"), "workdir": work, "system_file": loop_dir / "system.md", "settings": None,
        "log": tmp_path / "log.jsonl", "variables": its.session_variables(None, SIGN_IN), "loop_dir": loop_dir, **given})


def worker(name: str = "go", **more) -> config.Worker:
    return config.Worker(name, None, more.pop("overseer", None), engine="opencode", sign_in=more.pop("sign_in", SIGN_IN), **more)


# Go's usage, as a rate report

def test_its_meters_take_the_shape_of_claudes_report():
    rate = opencode.rate(meters())
    assert rate == {"status": "allowed", "isUsingOverage": False, "unifiedWindows": {
        "five_hour": {"utilization": 0.01, "resetsAt": RESET}, "seven_day": {"utilization": 0.11, "resetsAt": RESET + 1000},
        "monthly": {"utilization": 0.5, "resetsAt": RESET + 2000}}}
    said = usage.usage_line(rate, "go")
    assert "5-hour 1% used" in said and "weekly 11% used" in said and "monthly 50% used" in said
    assert set(usage.usage_resets(rate)) == {"5-hour", "weekly", "monthly"}


def test_a_meter_used_up_refuses_until_the_last_of_them_resets():
    both = opencode.rate(meters(100, 20, 100))
    assert usage.blocked(both) and (both["rateLimitType"], both["resetsAt"]) == ("monthly", RESET + 2000)
    # A session that goes on all the same is on the account's balance: extra usage.
    working = opencode.rate(meters(100), working=True)
    assert not usage.blocked(working) and usage.using_overage(working) and working["resetsAt"] == RESET
    assert usage.over_limit(working, {"overage": 0.0}, {}, 0).window == "overage"
    # All of it used, and not said to be refused, is not a refusal.
    assert not usage.blocked(opencode.rate({"rolling": {"status": "ok", "percent": 100, "resetsAt": None}}))


@pytest.mark.parametrize("given", [{}, {"rolling": "odd"}, {"rolling": {"status": "ok"}}, {"rolling": {"percent": True}}])
def test_meters_that_say_nothing(given):
    assert opencode.rate(given) is None


def test_an_auto_loop_leaves_out_a_worker_whose_month_is_used_up():
    why, until = choose.refused((0.0, opencode.rate(meters(monthly=100))), 0.0)
    assert "refused by a usage limit" in why and until == RESET + 2000


# Its models

def test_the_models_are_asked_for_once_a_day(go):
    found = opencode.models(go.base, now=1000.0)
    # Neither a contributor's, nor one that cannot run a session, nor one that is not for chat.
    assert [m["model"] for m in found] == ["glm-5.3", "plain"]
    assert found[0] == {"model": "glm-5.3", "name": "GLM-5.3", "efforts": ["low", "high", "max"], "context": 1_000_000,
                        "inputs": ["text", "image"], "price": {"input": 2.0, "cachedInput": 0.5, "output": 10.0}}
    assert found[1]["efforts"] == [] and found[1]["inputs"] == ["text"] and found[1]["price"] is None
    assert opencode.prices(found) == {"glm-5.3": found[0]["price"]}
    assert opencode.models(go.base, now=2000.0) == found and go.asked == [("/v1/models", None)]
    go.models = [listed("newer")]
    assert [m["model"] for m in opencode.models(go.base, now=1000.0 + opencode.MODELS_FOR)] == ["newer"]


def test_the_last_list_serves_when_go_is_away(go):
    go.models = None
    assert opencode.models(go.base, now=0.0) == [] and opencode.models(go.base, now=60.0) == []
    assert len(go.asked) == 1
    go.models = [listed("glm-5.3")]
    found = opencode.models(go.base, now=opencode.AGAIN_AFTER)
    assert found
    go.models = None
    assert opencode.models(go.base, now=opencode.AGAIN_AFTER + opencode.MODELS_FOR) == found


def test_codexs_catalog_of_them(go):
    own = {"models": [{"slug": "newest", "use_responses_lite": True}, {"slug": "other", "use_responses_lite": False},
                      {"slug": "gpt-5.5", "use_responses_lite": False, "kept": 1, "base_instructions": "An agent based on GPT-5."}]}
    first, second = opencode.catalog(opencode.models(go.base), own)["models"]
    assert first["slug"] == "glm-5.3" and first["kept"] == 1 and first["apply_patch_tool_type"] == "freeform"
    assert first["context_window"] == first["max_context_window"] == 1_000_000
    assert [e["effort"] for e in first["supported_reasoning_levels"]] == ["low", "high", "max"] and first["default_reasoning_level"] == "low"
    assert first["base_instructions"] == "An agent." and first["input_modalities"] == ["text", "image"]
    assert second["default_reasoning_level"] is None and second["input_modalities"] == ["text"]
    for nothing in (None, {}, {"models": []}, {"models": [{"slug": "newest", "use_responses_lite": True}]}):
        assert opencode.catalog(opencode.models(go.base), nothing) is None
    assert opencode.catalog([], own) is None


# Its sessions

def test_its_profile(tmp_path, go):
    its = Fake()
    given = spec(tmp_path, its)
    home = tmp_path / ".codex-opencode"
    its.prepare(given)
    profile = tomllib.loads((home / "agentloop-ferry.config.toml").read_text(encoding="utf-8"))
    provider = {"name": "OpenCode Go", "base_url": f"{go.base}/openai/v1", "env_key": "OPENCODE_API_KEY", "wire_api": "responses"}
    assert profile["model_provider"] == "opencode-go" and profile["model_providers"] == {"opencode-go": provider}
    # All that a Codex session's has, too: the guide, the effort and the guard.
    codex = tomllib.loads(engine.CODEX.profile_text(given))
    # But for the file Codex would write the environment to, the key in it.
    assert codex.pop("features") == {"hooks": True} and profile["features"] == {"hooks": True, "shell_snapshot": False}
    assert codex.items() <= profile.items() and codex["developer_instructions"] == "The guide.\n"
    catalog = json.loads(Path(profile["model_catalog_json"]).read_text(encoding="utf-8"))
    assert [m["slug"] for m in catalog["models"]] == ["glm-5.3", "plain"]
    by_hand = tomllib.loads((home / "opencode-go.config.toml").read_text(encoding="utf-8"))
    assert by_hand == {k: profile[k] for k in ("model_provider", "model_catalog_json", "model_providers")}
    assert not (home / "config.toml").exists()
    assert not any(KEY in f.read_text(encoding="utf-8") for f in home.rglob("*") if f.is_file())


def test_a_session_goes_without_a_catalog(tmp_path, go):
    go.models = None
    its = Fake()
    its.prepare(spec(tmp_path, its))
    profile = tomllib.loads((tmp_path / ".codex-opencode" / "agentloop-ferry.config.toml").read_text(encoding="utf-8"))
    assert "model_catalog_json" not in profile and profile["model_provider"] == "opencode-go"


def test_its_variables(tmp_path, go):
    its = engine.OPENCODE
    out = {"CLAUDE_CODE_OAUTH_TOKEN": None, "ANTHROPIC_API_KEY": None, "CODEX_API_KEY": None}
    # Never Codex's own folder, even with none named.
    assert its.session_variables(None) == {**out, "CODEX_HOME": str((tmp_path / ".codex-opencode").resolve())}
    assert its.session_variables("~/.go-b", SIGN_IN) == {
        **out, "CODEX_HOME": str((tmp_path / ".go-b").resolve()), "OPENCODE_API_KEY": KEY}
    for sign_in, why in (({"apiKey": "NOT_SET"}, "^NOT_SET is not set"), ({"token": "GO_KEY"}, "not with a token")):
        with pytest.raises(session.SessionError, match=why):
            its.sign_in_variables(sign_in)
    assert "OPENCODE_API_KEY".startswith(setup.REFUSED_PREFIXES) and not "OPENCODE_KEY".startswith(setup.REFUSED_PREFIXES)


def test_the_command_to_resume_by_hand(tmp_path, go):
    said = engine.OPENCODE.resume_command("sid", Path("work"), None, windows=False)
    assert said.endswith("codex resume -p opencode-go sid") and "CODEX_HOME=" in said and ".codex-opencode" in said
    assert "$env:CODEX_HOME" in engine.OPENCODE.resume_command("sid", Path("work"), None, windows=True)
    assert "-p" not in engine.CODEX.resume_command("sid", Path("work"), None, windows=False)


def test_a_session_says_what_it_used(tmp_path, go, monkeypatch):
    script = plays(tmp_path, monkeypatch, [["shell", "ls"], ["wait", 1], ["shell", "ls"], ["say", "done"]])
    seen = []
    r = session.run_session(spec(tmp_path, Fake()), lambda e: seen.append(e) if e.kind == "rate" else None)
    assert r.final["result"] == "done" and not r.unguarded and seen
    assert r.rate == opencode.rate(meters()) and not engine.OPENCODE.limited(r)
    # By Go's own list prices: 60 fresh, 40 cached and 10 out.
    assert r.spent.cost == pytest.approx((60 * 2 + 40 * 0.5 + 10 * 10) / 1e6) and r.spent.unpriced == 0
    assert ["-m", "glm-5.3"] == [a for a in json.loads(script.read_text())["started"][0]["argv"] if a in ("-m", "glm-5.3")]


def test_the_workers_own_prices_go_over_gos(tmp_path, go, monkeypatch):
    plays(tmp_path, monkeypatch, [["say", "done"]])
    r = session.run_session(spec(tmp_path, Fake(), prices={"glm-5.3": {"input": 0.0, "cachedInput": 0.0, "output": 1.0}}))
    assert r.spent.cost == pytest.approx(10 / 1e6)


# What stopped it

def ended(ask, *lines: dict, saved: Path | None = None) -> session.SessionResult:
    reader = engine.OpenCodeReader(None, None, "glm-5.3", engine.Rollout(lambda name: saved), ask)
    for given in lines:
        reader.line(json.dumps(given))
    reader.finish()
    return reader.result


def failed(why: str) -> dict:
    return {"type": "turn.failed", "error": {"message": why}}


STARTED = {"type": "thread.started", "thread_id": "sid"}


def test_a_failure_with_a_meter_used_up_is_the_limits():
    its = engine.OPENCODE
    # Whatever it says, since what Go says at a limit was never seen.
    stopped = ended(lambda: meters(100), STARTED, failed("something odd"))
    assert its.limited(stopped) and usage.blocked(stopped.rate) and stopped.rate["resetsAt"] == RESET
    assert not its.limited(ended(lambda: meters(99), STARTED, failed("rate limit, try again")))
    done = ended(lambda: meters(100), STARTED, {"type": "turn.completed", "usage": {}})
    assert not its.limited(done) and usage.using_overage(done.rate)


def test_without_an_answer_the_errors_words_count():
    its = engine.OPENCODE
    assert its.limited(ended(lambda: None, STARTED, failed("You have reached your weekly limit")))
    assert not its.limited(ended(lambda: None, STARTED, failed("stream disconnected")))
    assert not its.limited(ended(lambda: None, STARTED, {"type": "turn.completed", "usage": {}}))
    # What was left a while ago says nothing of a later failure.
    first = [meters(99)]

    def once():
        return first.pop() if first else None

    reader = engine.OpenCodeReader(None, None, None, engine.Rollout(lambda name: None), once)
    reader._look()
    reader.line(json.dumps(failed("usage limit reached")))
    reader.finish()
    assert its.limited(reader.result)


def test_a_failure_while_on_the_balance_is_a_failure(tmp_path):
    """Two answers of the model since the meter was seen used up: the balance pays, and a failure that
    speaks of no limit is not one."""
    saved = tmp_path / "rollout.jsonl"

    def after(why: str) -> session.SessionResult:
        saved.write_text(line("turn_context", model="glm-5.3") + counted(100, 0, 10))
        reader = engine.OpenCodeReader(None, None, None, engine.Rollout(lambda name: saved), lambda: meters(100))
        reader._asked_at = time.monotonic()
        reader._look()
        reader.line(json.dumps(STARTED))
        for n in range(1, 4):
            reader.line(json.dumps({"type": "item.started", "item": {"type": "command_execution", "id": f"i{n}", "command": "ls"}}))
            with saved.open("a") as more:
                more.write(counted(100 + 100 * n, 0, 10 + 10 * n))
        reader.line(json.dumps(failed(why)))
        reader.finish()
        return reader.result

    assert not engine.OPENCODE.limited(after("stream disconnected")) and usage.using_overage(after("stream disconnected").rate)
    assert engine.OPENCODE.limited(after("your balance is used up"))


@pytest.mark.parametrize("said, why", [
    (WRONG_KEY, "refused the key"),
    ('{"error":{"type":"EntitlementError","message":"OpenCode Go subscription required."}}', "no Go subscription"),
    ("Missing environment variable: `OPENCODE_API_KEY`.", "OPENCODE_API_KEY is not set"),
    ("stream disconnected", None)])
def test_a_key_that_does_not_do(said, why):
    found = engine.OPENCODE.signed_out(ended(lambda: None, STARTED, failed(said)))
    assert (why in found) if why else found is None


# Asking the account

def test_whether_its_key_does(go, monkeypatch):
    its = engine.OPENCODE
    status = lambda sign_in=SIGN_IN: its.status("codex", None, sign_in=sign_in)  # noqa: E731
    assert status().line() == "logged in (API key, Go)" and go.asked == [("/v1/usage", f"Bearer {KEY}")]
    assert status(None).line() == "not signed in: OPENCODE_API_KEY is not set"
    monkeypatch.setenv("OPENCODE_API_KEY", KEY)
    assert status(None).state == "in"
    monkeypatch.setenv("GO_KEY", "another")
    assert status().state == "out" and "refused the key in GO_KEY" in status().line() and "another" not in status().line()
    monkeypatch.setenv("GO_KEY", KEY)
    go.usage = [(403, "EntitlementError")]
    assert status().state == "out" and "no OpenCode Go subscription" in status().line()
    go.usage = [(500, "")]
    assert status().line() == "unknown: OpenCode Go answered HTTP 500"
    go.close()
    assert status().state == "unknown"


def test_the_key_follows_no_redirect(go):
    go.usage = [(302, "")]
    with pytest.raises(opencode.Refused):
        opencode.usage(KEY, go.base)
    assert [path for path, _ in go.asked] == ["/v1/usage"]


def test_the_account_is_asked_with_no_model_call(tmp_path, go):
    its = engine.OPENCODE
    assert its.probe_is_free
    go.usage = [meters(100), meters(3), (500, "")]
    asked = [its.probe("codex", its.account_variables(None, SIGN_IN), None, tmp_path) for _ in range(3)]
    assert not asked[0].back and asked[0].rate["resetsAt"] == RESET and asked[1].back and asked[2] == usage.Probe(False)


def test_a_worker_on_its_key_has_windows(go, monkeypatch):
    monkeypatch.setattr(engine.OPENCODE, "find_program", lambda setting=None: "codex")
    w = worker(limits={"monthly": 0.4})
    checked = accounts.check_usage(w)
    assert checked.reported and checked.over.window == "monthly" and "monthly" in checked.line
    assert server.worker_usage(w)["over"]["name"] == "monthly"
    # Claude's and Codex's on a key have none, as before.
    for its in ("claude", "codex"):
        with pytest.raises(ValueError, match="billed per use"):
            accounts.check_usage(config.Worker("k", None, None, engine=its, sign_in=SIGN_IN))


def test_the_key_is_the_account():
    a, b = worker("a"), worker("b", opencode="~/.elsewhere")
    assert engine.same_account(a, b) and not engine.same_account(a, worker("c", sign_in={"apiKey": "OTHER"}))
    assert engine.same_account(worker(sign_in=None), worker(sign_in={"apiKey": "OPENCODE_API_KEY"}))
    assert not engine.same_account(a, config.Worker("x", None, None, engine="codex", sign_in=SIGN_IN))


# The loop

def test_a_limit_is_waited_out_and_the_session_resumed(tmp_path, go, monkeypatch):
    script = plays(tmp_path, monkeypatch, [["fail", "odd"]], [["say", "COMMIT: it: done"]])
    monkeypatch.setattr(engine.OpenCodeReader, "_look", lambda self: None)
    # At its end, as the wait begins no asking since it names its reset, then once it has lifted.
    go.usage = [meters(100), meters(0)]
    run = bare_run(tmp_path, monkeypatch, Fake())
    del run.wait_limit
    run.worker, run.variables = worker("w"), engine.OPENCODE.session_variables(None, SIGN_IN)
    run.settings["askEveryMinutes"] = 10
    run.clock = Moved(RESET - 3600)
    route = {"model": "glm-5.3", "effort": "high"}
    assert run.run_phase("build", {"handle": "it"}, route, "ours", False, None)["result"] == "COMMIT: it: done"
    assert 600 <= run.clock.now() - (RESET - 3600) < 700
    started = json.loads(script.read_text())["started"]
    assert len(started) == 2 and "resume" in started[1]["argv"]
    assert any("Rate limited (five_hour)" in x for x in run.lines)


def test_its_routes(tmp_path, monkeypatch, repo):
    w = worker(routes={"high": {"model": "kimi-k3"}})
    run = on_worker(tmp_path, monkeypatch, repo, w, trial=None, model="opus",
                    opencodeRoutes={"triage": {"model": "qwen4-max", "effort": "low"}, "high": {"effort": "max"}},
                    codexRoutes={"low": {"model": "gpt-6.2-sol"}})
    monkeypatch.setattr(run, "tried", lambda handle, model: True, raising=False)
    # Neither Claude's models nor Codex's: Go's default, at the effort of routes.
    assert run.plan(READY).route == {"model": "glm-5.3", "effort": "high"}
    assert run.plan({**READY, "complexity": "high"}).route == {"model": "kimi-k3", "effort": "max"}
    assert run.plan({**READY, "stage": "filed"}).route == {"model": "qwen4-max", "effort": "low"}


def test_a_session_holds_codex_from_an_update(tmp_path, go, monkeypatch):
    held = []

    class Held(Exception):
        pass

    def in_use(program):
        held.append(program)
        raise Held

    monkeypatch.setattr(cliupdate, "in_use", in_use)
    for its in (engine.CLAUDE, engine.CODEX, engine.OPENCODE):
        with pytest.raises(Held):
            session.run_session(spec(tmp_path, engine.OPENCODE, engine=its))
    assert held == ["claude", "codex", "codex"]


# Its settings, on the command line and the page

def test_it_is_read_from_the_settings(tmp_path):
    w = parsed(tmp_path, engine="opencode", opencode="~/.go-b", signIn=SIGN_IN, limits={"monthly": 0.9},
               prices={"m": {"input": 1, "cachedInput": 0, "output": 2}})
    assert engine.of(w) is engine.OPENCODE and engine.OPENCODE.account(w) == "~/.go-b" and w.codex is None
    layer = {"opencodeRoutes": {"low": {"model": "kimi-k3", "effort": None}}}
    config.check_run_settings("settings.json", "defaults", layer)
    assert layer["opencodeRoutes"] == {"low": {"model": "kimi-k3"}}
    merged = config.effective_settings(layer, {"opencodeRoutes": {"high": {"effort": "max"}}})
    assert merged["opencodeRoutes"] == {"low": {"model": "kimi-k3"}, "high": {"effort": "max"}}


@pytest.mark.parametrize("given, where", [
    ({"engine": "opencode", "codex": "~/.codex"}, "codex"),
    ({"engine": "opencode", "claude": "~/.claude"}, "claude"),
    ({"engine": "codex", "opencode": "~/.go"}, "opencode"),
    ({"opencode": "~/.go"}, "opencode"),
    ({"engine": "opencode", "opencode": 3}, "opencode"),
    ({"engine": "opencode", "signIn": {"token": "T"}}, "signIn"),
    ({"engine": "opencode", "prices": {"m": 1}}, "prices.m"),
])
def test_what_its_settings_refuse(tmp_path, given, where):
    with pytest.raises(ConfigError, match=f"settings.json: workers\\[0\\].{where}: "):
        parsed(tmp_path, **given)


def test_auto_leaves_it_out_unless_autoworkers_brings_it_in(tmp_path, go, monkeypatch):
    home = tmp_path
    both = settings_of(home, worker("go", overseer=reach(home)), config.Worker("claude", None, reach(home)))
    assert [w.name for w in choose.candidates(both, a_loop())] == ["claude"]
    assert [w.name for w in choose.candidates(both, a_loop(), {"go": "include"})] == ["go", "claude"]
    # Its key is what it signs in with: a folder not made yet is no matter, a variable not set is.
    keyless = settings_of(home, worker("go", sign_in=None, opencode="~/.not-yet", overseer=reach(home)), config.Worker("claude", None, reach(home)))
    assert choose.left_out(keyless, a_loop())["go"] == "has no sign-in: OPENCODE_API_KEY is not set"
    monkeypatch.setenv("OPENCODE_API_KEY", KEY)
    assert "go" not in choose.left_out(keyless, a_loop())


def test_on_the_command_line(tmp_path, go, capsys, monkeypatch):
    monkeypatch.setattr(engine.OPENCODE, "find_program", lambda setting=None: "codex")
    assert cli.main(["accounts", "add", "default", "--engine", "opencode"]) == 0
    written = json.loads(config.paths().settings.read_text(encoding="utf-8"))["workers"]
    assert written == [{"name": "opencode", "engine": "opencode", "opencode": None, "overseer": None}]
    capsys.readouterr()
    assert cli.main(["accounts", "list"]) == 0
    said = capsys.readouterr().out
    assert "not signed in: OPENCODE_API_KEY is not set" in said and "opencode.ai/console" in said
    assert cli.main(["accounts", "login", "opencode"]) == 0
    assert "set OPENCODE_API_KEY to an API key" in capsys.readouterr().out
    assert cli.main(["accounts", "login", "opencode", "--run"]) == 2
    assert signin.how(worker()).startswith("set GO_KEY to an API key")


def test_on_the_page(tmp_path, go, monkeypatch):
    monkeypatch.setattr(engine.OPENCODE, "find_program", lambda setting=None: "codex")
    page = server.Server(0, token="t" * 24)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        # A machine with no such worker asks Go for nothing.
        assert call(page, "GET", "/api/opencode-models") == (200, {"models": []}) and go.asked == []
        assert call(page, "POST", "/api/accounts", {"engine": "opencode", "opencode": None}) == (200, {"added": "opencode"})
        assert [m["model"] for m in call(page, "GET", "/api/opencode-models")[1]["models"]] == ["glm-5.3", "plain"]
        (w,) = call(page, "GET", "/api/accounts")[1]["workers"]
        assert (w["engine"], w["opencode"], w["login"]["state"]) == ("opencode", None, "out")
        assert call(page, "GET", "/api/settings")[1]["appDefaults"]["opencodeRoutes"] == {}
    finally:
        page.shutdown()
        page.server_close()


# The Codex installed here

@real
def test_the_real_codex_takes_the_profile_and_the_catalog(tmp_path, go, monkeypatch):
    opencode.models(go.base)
    with ModelServer([calls("exec_command", cmd="echo made")], [says("done")]) as model:
        monkeypatch.setattr(engine.OpenCode, "base", f"http://127.0.0.1:{model._http.server_address[1]}")
        its = engine.OPENCODE
        r = session.run_session(spec(tmp_path, its, program=its.find_program()))
        assert r.final["result"] == "done" and not r.unguarded and r.exit_code == 0
        asked = model.asked[0]
        assert asked["model"] == "glm-5.3" and "The guide." in json.dumps(asked["input"])
        # The catalog is what gives a model Codex does not know its patch tool.
        assert "apply_patch" in json.dumps(asked["tools"])
        assert "made" in "".join(model.outputs())
        # The command ran with the key in its environment, and nothing kept it.
        kept = [f for folder in (tmp_path / ".codex-opencode", tmp_path / "loops") for f in folder.rglob("*") if f.is_file()]
        assert kept and not any(KEY.encode() in f.read_bytes() for f in kept)
        assert not any((tmp_path / ".codex-opencode").glob("shell_snapshots/*"))
