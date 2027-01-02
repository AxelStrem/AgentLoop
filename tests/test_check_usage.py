"""Checking an account's usage now (item zxwv): one probe of it, asked for by a person, whose
report is kept as the account's last, so that a loop paused on an old report goes on once the account
was reset. The probe itself is stubbed: no claude is run."""
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from agentloop import accounts, cli, config, engine, server, usage

from fake_accounts import own_workers

FAR = 4_000_000_000.0
ON_OVERAGE = {"status": "allowed", "isUsingOverage": True, "rateLimitType": "five_hour", "resetsAt": FAR,
              "unifiedWindows": {"five_hour": {"utilization": 1.0, "resetsAt": FAR}}}
UNDER = {"status": "allowed", "unifiedWindows": {"five_hour": {"utilization": 0.02, "resetsAt": FAR}}}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    return tmp_path


def machine(given: list[dict]) -> config.Settings:
    """Settings with these accounts, and a claude that exists, written where the app reads them."""
    path = config.paths().settings
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = {**config.empty_settings(), "claude": sys.executable,
           "accounts": [{"name": "w", "claude": None, **a} for a in given], "workers": own_workers("w") if given else []}
    path.write_text(json.dumps(raw), encoding="utf-8")
    return config.load_settings()


@pytest.fixture
def probed(monkeypatch):
    """The probes asked, and what the next answers: a list of Probes, the last repeated."""
    asked, answers = [], [usage.Probe(True, UNDER)]

    def probe(claude, variables, settings, logdir):
        asked.append({"claude": claude, "variables": dict(variables), "settings": Path(settings), "cwd": Path(logdir)})
        return answers.pop(0) if len(answers) > 1 else answers[0]

    monkeypatch.setattr(engine.CLAUDE, "probe", probe)
    return asked, answers


def test_a_fresh_report_ends_the_extra_usage_pause(home, probed):
    asked, _ = probed
    account = machine([{}]).accounts[0]
    accounts.save_usage("w", ON_OVERAGE)
    assert accounts.over_limit(account).window == usage.OVERAGE
    checked = accounts.check_usage(account, sys.executable)
    assert checked.reported and checked.over is None
    assert "past none" in checked.line
    assert accounts.last_usage("w")[1] == UNDER
    assert accounts.over_limit(account) is None
    # Asked once, on the default account (no CLAUDE_CONFIG_DIR), outside any folder with a CLAUDE.md.
    assert len(asked) == 1
    assert asked[0]["variables"]["CLAUDE_CONFIG_DIR"] is None
    assert asked[0]["cwd"] == accounts.usage_file("w").parent
    assert asked[0]["settings"].is_file()


def test_a_report_still_on_extra_usage_is_kept(home, probed):
    _, answers = probed
    account = machine([{}]).accounts[0]
    old = {**ON_OVERAGE, "resetsAt": FAR - 100}
    accounts.save_usage("w", old)
    answers[:] = [usage.Probe(False, ON_OVERAGE)]
    checked = accounts.check_usage(account, sys.executable)
    assert checked.reported and checked.over.window == usage.OVERAGE
    assert "still past its extra usage limit" in checked.line
    assert accounts.last_usage("w")[1] == ON_OVERAGE


def test_no_report_leaves_the_last_as_it_was(home, probed):
    _, answers = probed
    account = machine([{}]).accounts[0]
    accounts.save_usage("w", ON_OVERAGE, 123.0)
    answers[:] = [usage.Probe(False)]
    checked = accounts.check_usage(account, sys.executable)
    assert not checked.reported and checked.over.window == usage.OVERAGE
    assert accounts.last_usage("w") == (123.0, ON_OVERAGE)


def test_the_account_s_folder_is_asked(home, probed, tmp_path):
    asked, _ = probed
    folder = tmp_path / "acct"
    folder.mkdir()
    account = machine([{"claude": str(folder)}]).accounts[0]
    accounts.check_usage(account, sys.executable)
    assert asked[0]["variables"]["CLAUDE_CONFIG_DIR"] == str(folder.resolve())


def test_an_api_key_account_is_not_asked(home, probed):
    asked, _ = probed
    account = machine([{"signIn": {"apiKey": "SOME_KEY_VAR"}}]).accounts[0]
    with pytest.raises(ValueError, match="API key"):
        accounts.check_usage(account, sys.executable)
    assert asked == []


def test_an_unset_sign_in_variable_is_named_not_asked(home, probed, monkeypatch):
    asked, _ = probed
    monkeypatch.delenv("ZXWV_TOKEN_UNSET", raising=False)
    account = machine([{"signIn": {"token": "ZXWV_TOKEN_UNSET"}}]).accounts[0]
    with pytest.raises(ValueError, match="ZXWV_TOKEN_UNSET"):
        accounts.check_usage(account, sys.executable)
    assert asked == []


def test_the_command(home, probed, capsys):
    _, answers = probed
    machine([{}])
    accounts.save_usage("w", ON_OVERAGE)
    assert cli.main(["check-usage", "w"]) == 0
    assert "past none" in capsys.readouterr().out
    answers[:] = [usage.Probe(False, ON_OVERAGE)]
    assert cli.main(["check-usage", "w"]) == 1
    assert "still past" in capsys.readouterr().out
    assert cli.main(["check-usage", "nobody"]) == 2
    assert "no account named nobody" in capsys.readouterr().err


def call(page, method, path, body=None):
    request = urllib.request.Request(f"http://127.0.0.1:{page.port}{path}", method=method,
                                     data=json.dumps(body or {}).encode(),
                                     headers={"Authorization": f"Bearer {page.token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_the_page_s_route(home, probed):
    machine([{}, {"name": "k", "signIn": {"apiKey": "SOME_KEY_VAR"}}])
    accounts.save_usage("w", ON_OVERAGE)
    page = server.Server(0, token="t" * 24)
    thread = threading.Thread(target=page.serve_forever, daemon=True)
    thread.start()
    try:
        status, answer = call(page, "POST", "/api/accounts/w/check-usage")
        assert status == 200 and answer["reported"] and answer["usage"]["over"] is None
        assert "past none" in answer["line"]
        status, _ = call(page, "POST", "/api/accounts/nobody/check-usage")
        assert status == 404
        status, refused = call(page, "POST", "/api/accounts/k/check-usage")
        assert status == 409 and "API key" in refused["error"]
    finally:
        page.shutdown()
        page.server_close()


def test_a_paused_loop_goes_on_once_the_check_finds_the_reset(home, probed, monkeypatch):
    """The loop needs nothing of its own: `_pause` reads the account's last report as it polls, and
    the check, made while it waits, is what it reads."""
    from types import SimpleNamespace

    from agentloop import loop

    account = machine([{}]).accounts[0]
    accounts.save_usage("w", ON_OVERAGE)
    run = object.__new__(loop.Run)
    run.account = account
    run.lines, run.statuses = [], []
    checked = []

    def sleep(seconds):
        # Someone clicks Check usage now while the loop is paused.
        if not checked:
            checked.append(accounts.check_usage(account, sys.executable))

    run.clock = SimpleNamespace(now=usage.Clock().now, sleep=sleep)
    monkeypatch.setattr(run, "_account_now", lambda: account)
    monkeypatch.setattr(run, "say", lambda text, colour=None: run.lines.append(text))
    monkeypatch.setattr(run, "_status", lambda **k: run.statuses.append(k))
    monkeypatch.setattr(run, "_stop_asked", lambda why: False)
    assert run._pause(between=False) is None
    assert checked and checked[0].over is None
    assert any("Paused:" in line for line in run.lines)
    assert "has reset" in run.lines[-1]
    assert run.statuses[-1]["state"] == "running"
