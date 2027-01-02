"""The Codex models (item codex-models): the roster the page offers a Codex choice, and the run setting
`codexRoutes` of a project's definition, which gives what a choice on Codex leaves out its model and
effort. No codex is run."""
import json
import threading

import pytest

from agentloop import config, engine, loop, server
from agentloop.config import ConfigError

from fake_accounts import account
from test_check_usage import call, home, machine  # noqa: F401 - home is a fixture
from test_codex_worker import READY, on_account
from test_resume import repo  # noqa: F401 - repo is a fixture


# The roster

def test_the_roster():
    models = [m["model"] for m in engine.CODEX_MODELS]
    assert models == ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]
    assert [m["name"] for m in engine.CODEX_MODELS] == ["Astra 6.3", "Sol 6.2", "Terra 6.1", "Luna 6"]
    for m in engine.CODEX_MODELS:
        assert {"low", "medium", "high", "xhigh", "max"} <= set(m["efforts"])
    luna = next(m for m in engine.CODEX_MODELS if m["name"] == "Luna 6")
    assert "ultra" not in luna["efforts"]


def test_the_page_is_given_the_roster(home):
    machine([])
    page = server.Server(0, token="t" * 24)
    thread = threading.Thread(target=page.serve_forever, daemon=True)
    thread.start()
    try:
        status, answer = call(page, "GET", "/api/settings")
        assert status == 200
        assert answer["codexModels"] == json.loads(json.dumps(engine.CODEX_MODELS))
        assert "codexRoutes" not in answer["appDefaults"]
    finally:
        page.shutdown()
        page.server_close()


# The setting

def test_it_is_checked_and_its_nulls_dropped():
    layer = {"codexRoutes": {"low": {"model": "gpt-6.2-sol", "effort": None}, "high": {"effort": "xhigh"}}}
    config.check_run_settings("settings.json", "defaults", layer)
    assert layer["codexRoutes"] == {"low": {"model": "gpt-6.2-sol"}, "high": {"effort": "xhigh"}}
    # Any model: another provider's, through Codex's config.toml, too.
    config.check_run_settings("settings.json", "defaults", {"codexRoutes": {"triage": {"model": "my-local-model"}}})


@pytest.mark.parametrize("given, where", [
    (["low"], "codexRoutes"),
    ({"lowest": {"model": "x"}}, "codexRoutes.lowest"),
    ({"low": "gpt-6.2-sol"}, "codexRoutes.low"),
    ({"low": {"model": ""}}, "codexRoutes.low.model"),
    ({"low": {"modal": "x"}}, "codexRoutes.low.modal"),
])
def test_what_it_refuses(given, where):
    with pytest.raises(ConfigError, match=f"settings.json: defaults.{where}: "):
        config.check_run_settings("settings.json", "defaults", {"codexRoutes": given})


def test_its_layers_merge_per_route():
    machine_layer = {"codexRoutes": {"low": {"model": "gpt-6.1-terra"}, "high": {"model": "gpt-6.3-astra", "effort": "high"}}}
    loop_layer = {"codexRoutes": {"low": {"model": "gpt-6-luna", "effort": "low"}}}
    merged = config.effective_settings(machine_layer, {}, loop_layer)
    assert merged["codexRoutes"] == {"low": {"model": "gpt-6-luna", "effort": "low"},
                                     "high": {"model": "gpt-6.3-astra", "effort": "high"}}
    assert config.merge_layers(machine_layer, loop_layer)["codexRoutes"] == merged["codexRoutes"]
    assert "codexRoutes" not in config.effective_settings()


def test_a_machine_has_it_no_more(tmp_path):
    raw = {"format": 2, "accounts": [], "workers": [], "loops": [], "defaults": {"codexRoutes": {"medium": {"model": "gpt-6.2-sol"}}}}
    with pytest.raises(ConfigError, match="defaults.codexRoutes: is gone"):
        config.parse_settings(raw, tmp_path / "settings.json")


# What a session runs on

def test_a_codex_choice_takes_them_for_what_it_leaves_out(tmp_path, monkeypatch, repo):
    codex_routes = {"low": {"model": "gpt-6.2-sol"}, "high": {"model": "gpt-6.3-astra", "effort": "max"},
                    "triage": {"effort": "xhigh"}}
    run = on_account(tmp_path, monkeypatch, repo, account("w", engine="codex"), {"codexRoutes": codex_routes},
                     high=[{"engine": "codex", "model": "gpt-6-luna"}])
    monkeypatch.setattr(run, "tried", lambda handle, model: False, raising=False)
    # The model from codexRoutes, the effort from routes beneath it.
    assert run.pick_for(READY).route == {"model": "gpt-6.2-sol", "effort": "high"}
    # The choice's model over codexRoutes', codexRoutes' effort over routes'.
    assert run.pick_for({**READY, "complexity": "high"}).route == {"model": "gpt-6-luna", "effort": "max"}
    # An effort alone: Codex's own default model.
    assert run.pick_for({**READY, "stage": "filed"}).route == {"model": "", "effort": "xhigh"}
    # A route it leaves out is as before.
    assert run.pick_for({**READY, "complexity": "trivial"}).route == {"model": "", "effort": "medium"}


def test_a_claude_choice_ignores_them(tmp_path, monkeypatch, repo):
    run = on_account(tmp_path, monkeypatch, repo, account("w"), {"codexRoutes": {"low": {"model": "gpt-6.2-sol", "effort": "max"}}})
    monkeypatch.setattr(run, "tried", lambda handle, model: False, raising=False)
    assert run.pick_for(READY).route == config.DEFAULTS["routes"]["low"]


def test_the_session_is_signed_with_the_model():
    route = {"model": "gpt-6.3-astra", "effort": "high"}
    assert loop.signature(loop.called(route), route) == "gpt-6.3-astra (high)"
