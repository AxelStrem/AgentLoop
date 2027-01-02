"""Format 2 settings (item work-settings): accounts apart from workers, and the table of what each kind
of work runs on. What is refused and where; the rows a loop and a copy put over their worker's; what
fills in a choice's model and effort; and the conversion of format 1, whose loops have to go on with
the routes they had: what a loop's routes were in format 1 (`routes_before`, as `Run.routes` was) is
what `work.choices` gives after. And the switch: a format 1 file is run as it is, and written anew with
its copy beside it at the first save (item work-pick)."""
import copy
import itertools
import json
import random
import threading
from types import SimpleNamespace

import pytest

from agentloop import cli, config, convert, definition, engine, loop, server, work
from agentloop.config import ConfigError

from test_check_usage import call

OVERSEER = {"server": "https://overseer.example.com", "keyFile": "~/.overseer/agents.key"}


def settings_raw() -> dict:
    """One of each thing, as the settings are written."""
    return {
        "format": 2,
        "accounts": [
            {"name": "claude-a", "engine": "claude", "claude": "~/.claude-a", "limits": {"five_hour": 0.9}},
            {"name": "claude-b", "signIn": {"token": "TOKEN_B"}, "extraUsage": True},
            {"name": "codex-a", "engine": "codex", "codex": "~/.codex", "prices": {"m": {"input": 1, "cachedInput": 0, "output": 2}}},
            {"name": "go-a", "engine": "opencode", "signIn": {"apiKey": "GO_KEY"}}],
        "workers": [
            {"name": "main", "accounts": ["claude-a", "claude-b", "codex-a"], "overseer": OVERSEER, "manager": "alice",
             "assignedOnly": True,
             "work": {"triage": {"engine": "claude", "model": "opus", "effort": "medium"},
                      "low": [{"engine": "codex", "model": "gpt-6.2-sol", "effort": "medium"},
                              {"accounts": ["claude-a"], "model": "sonnet", "effort": "high", "priority": 2}],
                      "high": [], "medium": None}},
            {"name": "go", "accounts": ["go-a"], "work": {"low": {"engine": "opencode"}}},
            {"name": "empty"}],
        "loops": [
            {"name": "x", "worker": "main", "tracker": "alice/projects/x.os",
             "settings": {"work": {"low": {"engine": "claude"}, "triage": None}, "accountTags": {"codex-a": {"exclude": ["ui"]}}}},
            {"name": "x-2", "like": "x", "worker": "go",
             "settings": {"work": {"triage": {"engine": "opencode"}}, "accountTags": {"go-a": {"require": ["ui"]}}}}],
        "defaults": {"askEveryMinutes": 60},
    }


def parse(raw: dict, tmp_path) -> config.Settings:
    return config.parse_settings(raw, tmp_path / "settings.json")


# Reading

def test_it_is_read(tmp_path):
    raw = settings_raw()
    s = parse(raw, tmp_path)
    assert raw == settings_raw()
    a, b, codex, go = s.accounts
    assert (a.engine, a.claude, a.enforced_limits) == ("claude", "~/.claude-a", {"overage": 0.0, "five_hour": 0.9})
    assert (b.sign_in_kind, b.sign_in_variable, b.enforced_limits) == ("token", "TOKEN_B", None)
    assert engine.of(codex) is engine.CODEX and codex.prices["m"]["output"] == 2.0
    assert engine.of(go).account(go) is None
    main = s.worker("main")
    assert (main.accounts, main.manager, main.assigned_only) == (["claude-a", "claude-b", "codex-a"], "alice", True)
    # One choice alone is a list of one, and a row null or empty is one the worker does not have.
    assert list(main.work) == ["triage", "low"]
    assert main.work["triage"] == [{"engine": "claude", "model": "opus", "effort": "medium", "priority": 1}]
    assert [c["priority"] for c in main.work["low"]] == [1, 2]
    assert s.worker("empty").accounts == [] and s.worker("empty").work == {}
    assert s.account("codex-a") is codex and s.account("gone") is None


# The switch

OLD = {"format": 1, "note": "mine", "workers": [{"name": "a", "claude": "~/.claude-a", "routes": {"low": {"effort": "max"}}}],
       "loops": [{"name": "x", "worker": "a", "tracker": "alice/projects/x.os", "repos": {"x": "~/x"}}],
       "defaults": {"routes": {"high": {"model": "sonnet", "effort": "low"}}}}


def test_a_format_1_file_is_run_as_it_is_until_it_is_saved(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    path = config.paths().settings
    path.parent.mkdir(parents=True)
    written = json.dumps(OLD)
    path.write_text(written, encoding="utf-8")
    # The definition the loop keeps is read for what its project says of routes.
    folder = loop.loop_dir("x", "x")
    folder.mkdir(parents=True)
    definition.keep(folder, "alice/projects/x.os", {"repos": ["x"], "settings": {"routes": {"high": {"model": "p", "effort": "q"}}}})
    s = config.load_settings()
    assert s.converted and path.read_text(encoding="utf-8") == written and [p.name for p in path.parent.iterdir()] == ["settings.json"]
    assert s.account("a").claude == "~/.claude-a" and s.worker("a").accounts == ["a"]
    project = definition.kept(folder, "alice/projects/x.os")["definition"]["settings"]
    assert chosen(s, "x", "low", project)[0].route == {"model": "sonnet", "effort": "max"}
    assert chosen(s, "x", "high", project)[0].route == {"model": "p", "effort": "q"}
    # The first save writes the new format, the file as it was beside it.
    s.raw["defaults"]["askEveryMinutes"] = 5
    saved = config.save_settings(s.raw)
    assert not saved.converted and json.loads(path.read_text(encoding="utf-8"))["format"] == 2
    copy_ = path.with_name("settings.format1.json")
    assert json.loads(copy_.read_text(encoding="utf-8")) == OLD
    again = config.load_settings()
    assert not again.converted and again.raw == saved.raw and again.raw["note"] == "mine"
    # Never written over: not by a later save, nor by an old file put back.
    path.write_text(json.dumps({**OLD, "note": "later"}), encoding="utf-8")
    config.save_settings(config.load_settings().raw)
    assert json.loads(copy_.read_text(encoding="utf-8")) == OLD


def test_what_is_wrong_in_a_format_1_file_is_said_of_its_own_fields(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({**OLD, "workers": [{"name": "a", "levels": ["huge"]}]}), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"settings.json: workers\[0\].levels"):
        config.load_settings(path)
    with pytest.raises(ConfigError, match=r"workers\[0\].levels"):
        config.save_settings({**OLD, "workers": [{"name": "a", "levels": ["huge"]}]}, path)
    assert not path.with_name("settings.format1.json").exists()


# Served, and on the command line

@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    for its in engine.ENGINES.values():
        monkeypatch.setattr(its, "find_program", lambda setting=None, name=its.name: name)
        monkeypatch.setattr(its, "status", lambda program, account, sign_in=None: engine.Login("in", "it", "IT"))
    config.paths().settings.parent.mkdir(parents=True)
    served = server.Server(0, token="t" * 24)
    threading.Thread(target=served.serve_forever, daemon=True).start()
    yield served
    served.shutdown()
    served.server_close()


def test_the_page_is_told_of_the_format_and_where_the_old_file_is_kept(page):
    config.paths().settings.write_text(json.dumps(OLD), encoding="utf-8")
    status, got = call(page, "GET", "/api/settings")
    assert status == 200 and got["converted"] and got["keptAs"].endswith("/settings.format1.json")
    assert got["settings"]["format"] == 2 and [a["name"] for a in got["settings"]["accounts"]] == ["a"]
    status, put = call(page, "PUT", "/api/settings", {"version": got["version"], "settings": got["settings"]})
    assert status == 200 and not put["converted"] and put["keptAs"] is None
    assert json.loads(config.paths().settings.with_name("settings.format1.json").read_text(encoding="utf-8")) == OLD


def test_the_page_is_told_what_fills_a_choice(page):
    """For a field of a choice left empty: the app's own where no project is known, and a loop's
    project's, once it has read its definition."""
    config.save_settings({"format": 2, "accounts": [{"name": "a"}], "workers": [{"name": "w", "accounts": ["a"]}],
                          "loops": [{"name": "x", "worker": "w", "tracker": "alice/projects/x.os"}]})
    fills = call(page, "GET", "/api/settings")[1]["fills"]
    assert set(fills) == set(config.ENGINES) and all(set(rows) == set(config.WORK_ROWS) for rows in fills.values())
    assert fills["claude"]["low"] == config.DEFAULTS["routes"]["low"] and fills["claude"]["retry"] == config.DEFAULTS["escalation"]
    assert fills["codex"]["low"]["model"] == "" and fills["opencode"]["low"]["model"] == engine.OPENCODE.default_model
    assert call(page, "GET", "/api/loops/x")[1]["fills"] == fills
    folder = loop.loop_dir("x", "x")
    folder.mkdir(parents=True)
    definition.keep(folder, "alice/projects/x.os", {"repos": [{"name": "x"}], "settings": {
        "routes": {"low": {"model": "opus", "effort": "max"}}, "codexRoutes": {"low": {"model": "gpt-6-luna"}}}})
    (found,) = call(page, "GET", "/api/loops")[1]["loops"]
    assert found["fills"]["claude"]["low"] == {"model": "opus", "effort": "max"}
    assert found["fills"]["codex"]["low"] == {"model": "gpt-6-luna", "effort": "max"}
    assert found["fills"]["claude"]["high"] == fills["claude"]["high"]


def test_an_account_a_worker_or_a_row_names_cannot_be_taken_out(page):
    raw = {"format": 2, "accounts": [{"name": "a"}, {"name": "b", "claude": "~/.b"}], "loops": [],
           "workers": [{"name": "w", "accounts": ["a"], "work": {"low": {"accounts": ["a"]}}}]}
    config.save_settings(raw)
    got = call(page, "GET", "/api/settings")[1]
    put = lambda **changed: call(page, "PUT", "/api/settings", {"version": got["version"], "settings": {**got["settings"], **changed}})
    status, said = put(accounts=raw["accounts"][1:])
    assert status == 400 and 'no account named "a"' in json.dumps(said).replace("\\", "")
    status, said = put(accounts=raw["accounts"][1:], workers=[{"name": "w", "accounts": ["b"], "work": {"low": {"accounts": ["a"]}}}])
    assert status == 400 and "workers[0].work.low" in json.dumps(said)
    assert put(accounts=raw["accounts"][:1])[0] == 200


def test_a_loop_on_a_worker_with_no_account_says_so(page):
    config.save_settings({"format": 2, "accounts": [], "workers": [{"name": "w", "accounts": []}],
                          "loops": [{"name": "x", "worker": "w", "tracker": "alice/projects/x.os"}]})
    status, said = call(page, "GET", "/api/loops/x")
    assert status == 200 and any("has no accounts to run a session on" in m["message"] for m in said["missing"])


def test_an_account_is_added_to_a_worker_named(page, capsys):
    assert cli.main(["accounts", "add", "default", "--name", "one"]) == 0
    assert cli.main(["accounts", "add", "~/.claude-b", "--name", "two", "--worker", "main"]) == 0
    assert "uses it for triage, trivial" in capsys.readouterr().out
    # Its engine has no row but those that name it.
    assert cli.main(["accounts", "add", "~/.codex-b", "--engine", "codex", "--name", "three", "--worker", "main"]) == 0
    assert "no row of its work runs on codex" in capsys.readouterr().out
    assert cli.main(["accounts", "add", "~/.codex-c", "--engine", "codex", "--worker", "nobody"]) == 2
    s = config.load_settings()
    assert [a.name for a in s.accounts] == ["one", "two", "three"] and s.worker("main").accounts == ["one", "two", "three"]
    assert [c.accounts for c in work.choices(s.worker("main"), None, "retry", None, s.accounts)] == [["one", "two"]]
    capsys.readouterr()
    assert cli.main(["accounts", "list"]) == 0
    assert "worker main: one, two, three" in capsys.readouterr().out


def row(given):
    return lambda s: s["workers"][0]["work"].update(low=given)


def loop_work(given):
    return lambda s: s["loops"][0]["settings"].update(work=given)


ROUTE = {"model": "opus", "effort": "high"}


@pytest.mark.parametrize("change, where", [
    (lambda s: s.update(format=3), "format"),
    (lambda s: s.update(format=True), "format"),
    # Accounts
    (lambda s: s.update(accounts={}), "accounts"),
    (lambda s: s["accounts"].append("claude-c"), "accounts[4]"),
    (lambda s: s["accounts"].append({"name": "C"}), "accounts[4].name"),
    (lambda s: s["accounts"].append({"name": "claude-a"}), "accounts[4].name"),
    (lambda s: s["accounts"][0].update(engine="gpt"), "accounts[0].engine"),
    (lambda s: s["accounts"][0].update(codex="~/.codex"), "accounts[0].codex"),
    (lambda s: s["accounts"][0].update(claude=" "), "accounts[0].claude"),
    (lambda s: s["accounts"][0].update(signIn={"token": "sk-ant-x"}), "accounts[0].signIn"),
    (lambda s: s["accounts"][2].update(signIn={"token": "VARIABLE"}), "accounts[2].signIn"),
    (lambda s: s["accounts"][3].update(signIn={"token": "VARIABLE"}), "accounts[3].signIn"),
    (lambda s: s["accounts"][0].update(limits={"five_hour": 90}), "accounts[0].limits.five_hour"),
    (lambda s: s["accounts"][0].update(extraUsage="yes"), "accounts[0].extraUsage"),
    (lambda s: s["accounts"][0].update(prices={}), "accounts[0].prices"),
    (lambda s: s["accounts"][0].update(overseer=OVERSEER), "accounts[0].overseer"),
    (lambda s: s["accounts"][0].update(levels=["low"]), "accounts[0].levels"),
    # Workers
    (lambda s: s["workers"][0].update(accounts="claude-a"), "workers[0].accounts"),
    (lambda s: s["workers"][0].update(accounts=["claude-a", "gone"]), "workers[0].accounts[1]"),
    (lambda s: s["workers"][0].update(accounts=["claude-a", "claude-a"]), "workers[0].accounts[1]"),
    (lambda s: s["workers"][0].update(claude="~/.claude"), "workers[0].claude"),
    (lambda s: s["workers"][0].update(limits=None), "workers[0].limits"),
    (lambda s: s["workers"][0].update(routes={"low": ROUTE}), "workers[0].routes"),
    (lambda s: s["workers"][0].update(levels=["low"]), "workers[0].levels"),
    (lambda s: s["workers"][0].update(manager="Alice"), "workers[0].manager"),
    (lambda s: s["workers"][0].update(work=[]), "workers[0].work"),
    (lambda s: s["workers"][0]["work"].update(escalation=ROUTE), "workers[0].work.escalation"),
    (lambda s: s["workers"][0]["work"].update(unassigned=ROUTE), "workers[0].work.unassigned"),
    # Choices
    (row("opus"), "workers[0].work.low"),
    (row(["opus"]), "workers[0].work.low[0]"),
    (row(ROUTE), "workers[0].work.low"),
    (row([{"engine": "claude"}, {"engine": "claude", "accounts": ["claude-a"]}]), "workers[0].work.low[1]"),
    (row({"engine": "gpt"}), "workers[0].work.low.engine"),
    (row({"accounts": []}), "workers[0].work.low.accounts"),
    (row({"accounts": "claude-a"}), "workers[0].work.low.accounts"),
    (row({"accounts": ["gone"]}), "workers[0].work.low.accounts[0]"),
    (row({"accounts": ["go-a"]}), "workers[0].work.low.accounts[0]"),
    (row({"accounts": ["claude-a", "codex-a"]}), "workers[0].work.low.accounts"),
    (row({"engine": "claude", "model": ""}), "workers[0].work.low.model"),
    (row({"engine": "claude", "effort": 3}), "workers[0].work.low.effort"),
    (row({"engine": "claude", "priority": 0}), "workers[0].work.low.priority"),
    (row({"engine": "claude", "priority": True}), "workers[0].work.low.priority"),
    (row({"engine": "claude", "priority": 1.5}), "workers[0].work.low.priority"),
    (row({"engine": "claude", "worker": "main"}), "workers[0].work.low.worker"),
    # Loops
    (lambda s: s["loops"][0].update(worker="auto"), "loops[0].worker"),
    (loop_work(None), "loops[0].settings.work"),
    (loop_work({"huge": None}), "loops[0].settings.work.huge"),
    (loop_work({"low": {"accounts": ["gone"]}}), "loops[0].settings.work.low.accounts[0]"),
    (lambda s: s["loops"][0]["settings"].update(accountTags=["ui"]), "loops[0].settings.accountTags"),
    (lambda s: s["loops"][0]["settings"].update(accountTags={"claude-a": {"require": ["ui"], "exclude": ["ui"]}}),
     "loops[0].settings.accountTags.claude-a"),
    (lambda s: s["loops"][0]["settings"].update(maxIteration=3), "loops[0].settings.maxIteration"),
    # Every loop's
    (lambda s: s["defaults"].update(work={}), "defaults.work"),
    (lambda s: s["defaults"].update(accountTags={}), "defaults.accountTags"),
    *[(lambda s, key=key: s["defaults"].update({key: None}), f"defaults.{key}") for key in config.GONE_SETTINGS],
    *[(lambda s, key=key: s["loops"][0]["settings"].update({key: None}), f"loops[0].settings.{key}") for key in config.GONE_SETTINGS],
])
def test_wrong_settings_are_refused_where_they_are(tmp_path, change, where):
    raw = settings_raw()
    change(raw)
    with pytest.raises(ConfigError) as error:
        parse(raw, tmp_path)
    assert f"settings.json: {where}: " in str(error.value)


def test_what_is_gone_is_said_to_be_where_it_went(tmp_path):
    for key, went in (("routes", "`work`"), ("escalation", "`retry`"), ("workerTags", "`accountTags`"), ("autoWorkers", "`priority`")):
        raw = settings_raw()
        raw["defaults"][key] = {}
        with pytest.raises(ConfigError, match=went):
            parse(raw, tmp_path)


def test_a_worker_may_be_named_auto(tmp_path):
    raw = settings_raw()
    raw["workers"][0]["name"] = raw["loops"][0]["worker"] = "auto"
    assert parse(raw, tmp_path).worker("auto").accounts


def test_a_project_keeps_its_tables_and_names_no_account():
    project = {"repos": ["x"], "settings": {"routes": {"low": ROUTE}, "codexRoutes": {"low": {"model": "m"}}, "escalation": ROUTE,
                                            "trial": None}}
    config.check_project(project, "x definition")
    for key in ("work", "accountTags"):
        with pytest.raises(ConfigError, match=f"settings.{key}: names a machine's accounts"):
            config.check_project({"repos": ["x"], "settings": {key: {}}}, "x definition")


# The choices

def chosen(s: config.Settings, loop: str | None, name: str, project: dict | None = None, worker: str | None = None):
    l = s.loop(loop) if loop else None
    return work.choices(s.worker(worker or l.worker), l, name, project, s.accounts)


def test_a_rows_choices(tmp_path):
    s = parse(settings_raw(), tmp_path)
    assert chosen(s, None, "low", worker="main") == [
        work.Choice("codex", ["codex-a"], {"model": "gpt-6.2-sol", "effort": "medium"}, 1),
        work.Choice("claude", ["claude-a"], {"model": "sonnet", "effort": "high"}, 2)]
    assert chosen(s, None, "high", worker="main") == chosen(s, None, "low", worker="empty") == []
    with pytest.raises(ValueError):
        chosen(s, None, "unassigned", worker="main")


def test_a_loop_and_a_copy_replace_and_null_rows(tmp_path):
    raw = settings_raw()
    raw["loops"].append({"name": "x-3", "like": "x", "settings": {"work": {"low": [], "voice": {"accounts": ["go-a", ]}}}})
    s = parse(raw, tmp_path)
    # The loop's row in place of the whole of its worker's, and one it does not take.
    assert [(c.engine, c.accounts) for c in chosen(s, "x", "low")] == [("claude", ["claude-a", "claude-b"])]
    assert chosen(s, "x", "triage") == []
    # A copy on another worker: its own row over its original's null; the original's other row stays,
    # and names an engine this worker has no account on.
    assert [(c.engine, c.accounts) for c in chosen(s, "x-2", "triage")] == [("opencode", ["go-a"])]
    assert [(c.engine, c.accounts) for c in chosen(s, "x-2", "low")] == [("claude", [])]
    assert s.loop("x-2").settings["accountTags"] == {"codex-a": {"exclude": ["ui"]}, "go-a": {"require": ["ui"]}}
    # A copy that nulls its original's row, and one that names an account its worker does not have.
    assert chosen(s, "x-3", "low") == [] and chosen(s, "x-3", "triage") == []
    assert [(c.engine, c.accounts) for c in chosen(s, "x-3", "voice")] == [("opencode", [])]
    assert config.effective_settings(s.defaults, None, s.loop("x-3").settings)["work"]["low"] == []


PROJECT = {"routes": {"low": {"model": "p-low", "effort": "p1"}, "high": {"model": "p-high", "effort": "p2"},
                      "unassigned": {"model": "p-merge", "effort": "p3"}},
           "codexRoutes": {"low": {"model": "c-low"}, "high": {"model": "c-high", "effort": "c2"}, "unassigned": {"effort": "c3"}},
           "opencodeRoutes": {"low": {"effort": "g1"}},
           "escalation": {"model": "p-retry", "effort": "p4"}}


@pytest.mark.parametrize("its, name, project, route", [
    ("claude", "low", PROJECT, ("p-low", "p1")),
    ("claude", "low", None, ("sonnet", "high")),
    ("claude", "medium", PROJECT, ("opus", "medium")),
    ("claude", "merge", PROJECT, ("p-merge", "p3")),
    ("claude", "retry", PROJECT, ("p-retry", "p4")),
    ("claude", "retry", None, ("opus", "medium")),
    # The engine's own table, then the effort of `routes`, then the app's.
    ("codex", "high", PROJECT, ("c-high", "c2")),
    ("codex", "low", PROJECT, ("c-low", "p1")),
    ("codex", "merge", PROJECT, ("", "c3")),
    ("codex", "low", None, ("", "high")),
    ("codex", "retry", PROJECT, ("", "p2")),
    ("codex", "retry", None, ("", "high")),
    ("opencode", "low", PROJECT, ("glm-5.3", "g1")),
    ("opencode", "high", PROJECT, ("glm-5.3", "p2")),
    ("opencode", "voice", None, ("glm-5.3", "medium")),
    ("opencode", "retry", None, ("glm-5.3", "high")),
])
def test_what_fills_in_a_choice(its, name, project, route):
    account = config.Account("a", engine=its)
    model, effort = route

    def route_of(given: dict) -> dict:
        worker = config.Worker("w", accounts=["a"], work={name: [{"engine": its, **given}]})
        return work.choices(worker, None, name, project, [account])[0].route

    before = copy.deepcopy((project, config.DEFAULTS))
    assert route_of({}) == {"model": model, "effort": effort}
    # Each of the two alone leaves the other to be filled in.
    assert route_of({"model": "own"}) == {"model": "own", "effort": effort}
    assert route_of({"effort": "own"}) == {"model": model, "effort": "own"}
    assert before == (project, config.DEFAULTS)


# The conversion

def before(raw: dict, tmp_path) -> SimpleNamespace:
    """Format 1 settings as the app ran on them before accounts were apart: `_parsed` checks them and
    settles their loops, and each worker here has the engine, routes and levels it then had."""
    s = config._parsed(copy.deepcopy(raw), tmp_path / "settings.json")
    workers = []
    for w in raw["workers"]:
        routes = {name: {k: v for k, v in route.items() if v is not None} for name, route in (w.get("routes") or {}).items()}
        workers.append(SimpleNamespace(name=w["name"], engine=w.get("engine") or "claude", routes=routes, levels=w.get("levels"),
                                       overseer=w.get("overseer"), manager=w.get("manager")))
    by = {w.name: w for w in workers}
    return SimpleNamespace(workers=workers, worker=by.get, loops=s.loops, loop=s.loop, defaults=s.defaults,
                           default=by.get(s.default_worker.name) if s.default_worker else None)


def auto_base(s: SimpleNamespace, loop: config.Loop):
    """The worker an `auto` loop reached its tracker as: among those that name a server, or any when the
    loop does, one on Claude if it could, and the default one if it could."""
    able = [w for w in s.workers if loop.overseer or w.overseer]
    for group in ([w for w in able if w.engine == "claude"], able):
        if group:
            return s.default if s.default in group else group[0]
    return None


def old(workers: list, loops: list = (), **more) -> dict:
    return {"format": 1, "workers": workers, "loops": [{"tracker": "alice/projects/x.os", **l} if "like" not in l else l for l in loops], **more}


def converted(tmp_path, raw: dict, copies: dict | None = None) -> dict:
    """The conversion, of settings that load into ones that do, the argument let be."""
    parse(copy.deepcopy(raw), tmp_path)
    before = copy.deepcopy((raw, copies))
    new = convert.to_work_format(raw, copies)
    assert before == (raw, copies)
    parse(copy.deepcopy(new), tmp_path)
    return new


def test_a_worker_becomes_an_account_and_a_worker(tmp_path):
    worker = {"name": "a", "claude": None, "limits": {"five_hour": 0.8}, "extraUsage": True, "signIn": {"token": "T"},
              "overseer": OVERSEER, "manager": "alice", "assignedOnly": True, "note": "mine", "levels": ["low", "unassigned"],
              "routes": {"low": {"effort": "max"}, "high": {"effort": "max"}}}
    raw = old([worker, {"name": "c", "engine": "codex", "codex": "~/.codex", "prices": {}}],
              [{"name": "x", "worker": "a", "repos": {"x": "~/x"}, "settings": {"chainUpTo": 1, "workerTags": {"a": {"require": ["ui"]}}}}],
              defaults={"askEveryMinutes": 5, "trial": None, "escalation": ROUTE, "autoWorkers": {"c": "include"},
                        "codexRoutes": {"low": {"model": "gpt-6.2-sol"}}},
              defaultWorker="c", loopTree=["x"], port="kept")
    its = {"engine": "claude"}
    codex = {"engine": "codex"}
    assert converted(tmp_path, raw) == {
        "format": 2,
        "accounts": [{"name": "a", "engine": "claude", "claude": None, "signIn": {"token": "T"}, "limits": {"five_hour": 0.8}, "extraUsage": True},
                     {"name": "c", "engine": "codex", "codex": "~/.codex", "prices": {}}],
        "workers": [
            {"name": "a", "accounts": ["a"], "overseer": OVERSEER, "manager": "alice", "assignedOnly": True, "note": "mine",
             # The levels it takes alone, and always the work that is no item's. Nothing nobody set.
             "work": {"triage": [its], "low": [{**its, "effort": "max"}], "retry": [{**its, **ROUTE}], "merge": [its], "voice": [its],
                      "file": [its]}},
            {"name": "c", "accounts": ["c"],
             "work": {"triage": [codex], "trivial": [codex], "low": [{**codex, "model": "gpt-6.2-sol"}], "medium": [codex], "high": [codex],
                      "merge": [codex], "voice": [codex], "file": [codex]}}],
        "loops": [{"name": "x", "tracker": "alice/projects/x.os", "worker": "a", "repos": {"x": "~/x"},
                   "settings": {"chainUpTo": 1, "accountTags": {"a": {"require": ["ui"]}}}}],
        "defaults": {"askEveryMinutes": 5}, "defaultWorker": "c", "loopTree": ["x"], "port": "kept"}


def test_two_workers_on_one_folder_stay_two_accounts(tmp_path):
    new = parse(converted(tmp_path, old([{"name": "a", "claude": "~/.claude-a"}, {"name": "b", "claude": "~/.claude-a"}])), tmp_path)
    assert [a.name for a in new.accounts] == ["a", "b"] and engine.same_account(*new.accounts)


def test_a_loops_tables_become_its_rows(tmp_path):
    raw = old([{"name": "a", "levels": ["low", "medium"], "routes": {"low": {"effort": "max"}}}, {"name": "c", "engine": "codex"}],
              [{"name": "x", "worker": "a", "settings": {
                  "routes": {"low": ROUTE, "high": ROUTE, "unassigned": ROUTE}, "escalation": ROUTE, "codexRoutes": {"low": {"model": "m"}}}},
               {"name": "y", "worker": "c", "settings": {"routes": {"low": ROUTE}, "codexRoutes": {"high": {"model": "m"}}, "escalation": ROUTE}}])
    x, y = converted(tmp_path, raw)["loops"]
    # None for a level its worker does not take, and the worker's own over the loop's.
    assert x["settings"] == {"work": {"low": [{"engine": "claude", "model": "opus", "effort": "max"}],
                                      "retry": [{"engine": "claude", **ROUTE}], "merge": [{"engine": "claude", **ROUTE}]}}
    # On Codex the effort alone of `routes`, whose models are Claude's.
    assert y["settings"] == {"work": {"low": [{"engine": "codex", "effort": "high"}], "high": [{"engine": "codex", "model": "m"}]}}


def test_a_project_still_goes_over_the_machines_defaults(tmp_path):
    raw = old([{"name": "a", "routes": {"high": {"effort": "max"}}}], [{"name": "x", "worker": "a"}, {"name": "y", "worker": "a"}],
              defaults={"routes": {"low": ROUTE, "high": ROUTE, "medium": ROUTE}, "escalation": ROUTE})
    project = {"routes": {"low": {"model": "p", "effort": "q"}, "high": {"model": "p", "effort": "q"}, "triage": ROUTE}, "escalation": ROUTE}
    new = converted(tmp_path, raw, {"x": {"settings": project}, "gone": {}})
    x, y = new["loops"]
    # The fields that were the defaults' are left out, for the project's to fill in; the worker's own stay.
    assert x["settings"] == {"work": {"low": [{"engine": "claude"}], "high": [{"engine": "claude", "effort": "max"}],
                                      "retry": [{"engine": "claude"}]}}
    # One whose project was never read needs nothing.
    assert "settings" not in y


def test_an_auto_loop_gets_a_worker(tmp_path):
    workers = [{"name": "c", "engine": "codex", "overseer": {**OVERSEER, "server": "https://c"}},
               {"name": "a", "overseer": OVERSEER, "manager": "alice", "levels": ["low"], "routes": {"low": {"effort": "max"}}},
               {"name": "b"}, {"name": "auto-z"}]
    raw = old(workers, [{"name": "w", "worker": "auto"}, {"name": "same", "worker": "auto", "settings": {"routes": {"high": ROUTE}}},
                        {"name": "x", "worker": "auto", "settings": {"autoWorkers": {"c": "force", "b": "exclude"}}},
                        {"name": "x-2", "like": "x"},
                        {"name": "x-3", "like": "x", "settings": {"autoWorkers": {"c": "exclude"}}},
                        {"name": "z", "worker": "auto", "settings": {"autoWorkers": {"a": "exclude"}}},
                        {"name": "plain", "like": "same", "worker": "b"}],
              defaults={"autoWorkers": {"auto-z": "exclude"}})
    new = converted(tmp_path, raw)
    made = {w["name"]: w for w in new["workers"]}
    assert list(made) == ["c", "a", "b", "auto-z", "auto", "auto-x", "auto-x-3", "auto-z-2"]
    assert {l["name"]: l.get("worker") for l in new["loops"]} == {
        "w": "auto", "same": "auto", "x": "auto-x", "x-2": None, "x-3": "auto-x-3", "z": "auto-z-2", "plain": "b"}
    # The accounts on Claude, and the worker it reached the tracker as: the first on Claude with a server.
    auto = made["auto"]
    assert (auto["accounts"], auto["overseer"], auto["manager"]) == (["a", "b"], OVERSEER, "alice")
    assert auto["work"]["low"] == [{"accounts": ["a"], "effort": "max"}, {"accounts": ["b"]}]
    assert auto["work"]["high"] == [{"accounts": ["b"]}]
    # A forced one before the others, where there are others.
    forced = made["auto-x"]["work"]
    assert forced["low"] == [{"accounts": ["c"]}, {"accounts": ["a"], "effort": "max", "priority": 2}]
    assert forced["retry"] == [{"accounts": ["a"]}] and forced["high"] == [{"accounts": ["c"]}]
    loops = {l["name"]: l for l in new["loops"]}
    assert loops["same"]["settings"] == {"work": {"high": [{"accounts": ["b"], **ROUTE}]}}
    # A copy of it on a worker of its own has that worker's choice, not its original's.
    assert loops["plain"]["settings"] == {"work": {"high": [{"engine": "claude", **ROUTE}]}}


def test_the_auto_worker_reaches_the_tracker_as_the_loop_did(tmp_path):
    claude, codex = {"name": "a"}, {"name": "c", "engine": "codex", "manager": "cleo"}
    for first, second, default, own in itertools.product(({}, {"overseer": OVERSEER}), ({}, {"overseer": OVERSEER}), (None, "a", "c"), (None, OVERSEER)):
        raw = old([{**codex, **first}, {**claude, **second}], [{"name": "x", "worker": "auto", "overseer": own}], defaultWorker=default)
        s = before(raw, tmp_path)
        base = auto_base(s, s.loop("x"))
        made = parse(converted(tmp_path, raw), tmp_path).worker("auto")
        assert (made.overseer, made.manager) == ((base.overseer, base.manager) if base else (None, None))


def routes_before(s: SimpleNamespace, loop: config.Loop, worker: SimpleNamespace, project: dict | None) -> dict:
    """Each row's route on a worker as the loop ran in format 1, without the levels it did not take: the
    settings' routes, on another engine their effort alone with that engine's table over it, and the
    worker's own over both."""
    settings = config.effective_settings(s.defaults, project, loop.settings)
    its = engine.of(worker)
    over, none = ({}, {}) if its.project_models else (settings.get(its.routes_setting) or {}, {"model": its.default_model})
    routes = {name: {**route, **none, **over.get(name, {}), **worker.routes.get(name, {})} for name, route in settings["routes"].items()}
    rows = {"merge": routes.pop("unassigned"), **routes, **({"retry": settings["escalation"]} if its.project_models else {})}
    level = lambda row: "unassigned" if row == "triage" else row
    return {row: route for row, route in rows.items()
            if worker.levels is None or level(row) not in config.COMPLEXITIES or level(row) in worker.levels}


def unsayable(loop: config.Loop, worker: SimpleNamespace, row: str, project: dict | None) -> bool:
    """A loop's codexRoutes that names an effort alone over a project's model: format 2 has no word for
    Codex's own default model."""
    name = "unassigned" if row == "merge" else row
    over = (loop.settings.get("codexRoutes") or {}).get(name)
    return (worker.engine == "codex" and over is not None and "model" not in over and "model" not in worker.routes.get(name, {})
            and "model" in ((project or {}).get("codexRoutes") or {}).get(name, {}))


def assert_same_routes(tmp_path, raw: dict, project: dict | None, copies: dict) -> int:
    """Every loop's routes, on every worker it could be on, the same after the conversion. Returns how
    many could not be."""
    s1, s2 = before(raw, tmp_path), parse(convert.to_work_format(raw, copies), tmp_path)
    lost = 0
    for loop in s1.loops:
        after = s2.loop(loop.name)
        on = s2.worker(after.worker)
        modes = config.effective_settings(s1.defaults, loop.settings).get("autoWorkers") or {}
        takes_part = lambda w: modes.get(w.name, "include" if w.engine == "claude" else "exclude") != "exclude"
        workers = [w for w in s1.workers if takes_part(w)] if loop.worker == "auto" else [s1.worker(loop.worker)]
        assert on.accounts == [w.name for w in workers]
        had = {w.name: routes_before(s1, loop, w, project) for w in workers}
        for row in config.WORK_ROWS:
            given = {name: c for c in work.choices(on, after, row, project, s2.accounts) for name in c.accounts}
            assert set(given) == {name for name, routes in had.items() if row in routes}, (loop.name, row, raw)
            for name, choice in given.items():
                if choice.route != had[name][row]:
                    assert unsayable(loop, s1.worker(name), row, project), (loop.name, name, row, raw, project)
                    lost += 1
                elif loop.worker == "auto" and len(given) > 1:
                    first = [n for n in given if modes.get(n) == "force"]
                    assert choice.priority == (1 if not first or name in first else 2)
    return lost


@pytest.mark.parametrize("its, table", [("claude", None), ("codex", "codexRoutes"), ("opencode", "opencodeRoutes")])
def test_every_route_is_the_same_after_it(tmp_path, its, table):
    """Each way a worker's own routes, the machine's defaults, a loop and a project's kept definition can
    name one route, all together."""
    def layers(tag: str) -> list[dict]:
        routes = {"routes": {"low": {"model": f"{tag}-claude", "effort": f"{tag}-e"}}, "escalation": {"model": f"{tag}-r", "effort": f"{tag}-r"}}
        if table is None:
            return [{}, routes]
        its_own = [{table: {"low": {k: f"{tag}-its-{k}" for k in keys}}} for keys in (("model",), ("effort",), ("model", "effort"))]
        return [{}, routes, *its_own, {**routes, **its_own[0]}, {**routes, **its_own[1]}]

    own = [{}, {"low": {"model": "own"}}, {"low": {"effort": "own"}}, {"low": {"model": "own", "effort": "own"}}]
    lost = 0
    for routes, defaults, loop, project in itertools.product(own, layers("d"), layers("l"), [None, *layers("p")]):
        raw = old([{"name": "w", "engine": its, "routes": routes}], [{"name": "x", "worker": "w", "settings": loop}], defaults=defaults)
        lost += assert_same_routes(tmp_path, raw, project, {"x": {"settings": project}} if project else {})
    assert (lost > 0) == (its == "codex")


def test_any_settings_keep_their_routes(tmp_path):
    """Settings made up at random: workers on each engine with and without levels, loops on them and
    on auto, and copies of those on the same and on other workers. The seed is fixed."""
    any_of = random.Random(20270102)
    names = ("triage", "low", "high", "unassigned", "voice")

    def tables(tag: str) -> dict:
        full = lambda: {"model": f"{tag}{any_of.randrange(3)}", "effort": f"{tag}{any_of.randrange(3)}"}
        part = lambda: {k: v for k, v in full().items() if any_of.random() < 0.7}
        found = {"routes": {n: full() for n in names if any_of.random() < 0.3}, "escalation": full(),
                 "codexRoutes": {n: part() for n in names if any_of.random() < 0.3},
                 "opencodeRoutes": {n: part() for n in names if any_of.random() < 0.3}}
        return {k: v for k, v in found.items() if any_of.random() < 0.5}

    def modes() -> dict:
        return {"autoWorkers": {n: any_of.choice(config.AUTO_MODES) for n in "abcd" if any_of.random() < 0.4}} if any_of.random() < 0.5 else {}

    for _ in range(400):
        workers = [{"name": n, "engine": any_of.choice(config.ENGINES), "overseer": OVERSEER,
                    "routes": {r: {"effort": "own"} if any_of.random() < 0.5 else {"model": "own"} for r in names if any_of.random() < 0.2},
                    "levels": any_of.choice([None, None, ["low"], ["high", "unassigned"]])} for n in "abcd"]
        on = lambda: any_of.choice(["a", "b", "c", "d", "auto", "auto"])
        loops = [{"name": "x", "worker": on(), "settings": {**tables("l"), **modes()}},
                 {"name": "x-2", "like": "x", "settings": {**tables("m"), **modes()}},
                 {"name": "x-3", "like": "x", "worker": on()},
                 {"name": "y", "worker": on(), "settings": modes()}]
        any_of.shuffle(loops)
        project = any_of.choice([None, tables("p")])
        # A copy whose own folder has no definition yet goes by its original's.
        copies = {n: {"settings": project} for n in ("x", "x-2", "y")} if project else {}
        assert_same_routes(tmp_path, old(workers, loops, defaults={**tables("d"), **modes()}), project, copies)
