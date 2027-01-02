"""Format 2 settings (item work-settings): accounts apart from workers, and the table of what each kind
of work runs on. What is refused and where; the rows a loop and a copy put over their worker's; what
fills in a choice's model and effort; and the conversion of format 1, whose loops have to go on with
the routes they had: what `Run.routes` gives before it is what `work.choices` gives after."""
import copy
import itertools
import json
import random
from types import SimpleNamespace

import pytest

from agentloop import config, convert, engine, work
from agentloop.config import ConfigError
from agentloop.loop import Run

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


def test_no_loop_runs_on_it_yet(tmp_path):
    path = tmp_path / "settings.json"
    with pytest.raises(ConfigError, match="settings.json: format:"):
        config.save_settings(settings_raw(), path)
    assert not path.exists()
    path.write_text(json.dumps(settings_raw()), encoding="utf-8")
    with pytest.raises(ConfigError, match="settings.json: format:"):
        config.load_settings(path)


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
        worker = config.Worker("w", None, None, accounts=["a"], work={name: [{"engine": its, **given}]})
        return work.choices(worker, None, name, project, [account])[0].route

    before = copy.deepcopy((project, config.DEFAULTS))
    assert route_of({}) == {"model": model, "effort": effort}
    # Each of the two alone leaves the other to be filled in.
    assert route_of({"model": "own"}) == {"model": "own", "effort": effort}
    assert route_of({"effort": "own"}) == {"model": model, "effort": "own"}
    assert before == (project, config.DEFAULTS)


# The conversion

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
        s = parse(copy.deepcopy(raw), tmp_path)
        base = config.auto_base(s, s.loop("x"))
        made = parse(converted(tmp_path, raw), tmp_path).worker("auto")
        assert (made.overseer, made.manager) == ((base.overseer, base.manager) if base else (None, None))


def routes_before(s: config.Settings, loop: config.Loop, worker: config.Worker, project: dict | None) -> dict:
    """Each row's route on a worker as the loop runs in format 1, without the levels it does not take."""
    settings = config.loop_settings(config.Machine(s), loop, SimpleNamespace(settings=project) if project else None)
    its = engine.of(worker)
    routes = Run.routes.fget(SimpleNamespace(settings=settings, worker=worker, engine=its))
    rows = {"merge": routes.pop("unassigned"), **routes, **({"retry": settings["escalation"]} if its.project_models else {})}
    level = lambda row: "unassigned" if row == "triage" else row
    return {row: route for row, route in rows.items()
            if worker.levels is None or level(row) not in config.COMPLEXITIES or level(row) in worker.levels}


def unsayable(loop: config.Loop, worker: config.Worker, row: str, project: dict | None) -> bool:
    """A loop's codexRoutes that names an effort alone over a project's model: format 2 has no word for
    Codex's own default model."""
    name = "unassigned" if row == "merge" else row
    over = (loop.settings.get("codexRoutes") or {}).get(name)
    return (worker.engine == "codex" and over is not None and "model" not in over and "model" not in worker.routes.get(name, {})
            and "model" in ((project or {}).get("codexRoutes") or {}).get(name, {}))


def assert_same_routes(tmp_path, raw: dict, project: dict | None, copies: dict) -> int:
    """Every loop's routes, on every worker it could be on, the same after the conversion. Returns how
    many could not be."""
    s1, s2 = parse(copy.deepcopy(raw), tmp_path), parse(convert.to_work_format(raw, copies), tmp_path)
    lost = 0
    for loop in s1.loops:
        after = s2.loop(loop.name)
        on = s2.worker(after.worker)
        modes = config.effective_settings(s1.defaults, loop.settings)["autoWorkers"]
        takes_part = lambda w: modes.get(w.name, "include" if w.engine == "claude" else "exclude") != "exclude"
        workers = [w for w in s1.workers if takes_part(w)] if loop.worker == "auto" else [s1.worker(loop.worker)]
        assert on.accounts == [w.name for w in workers]
        before = {w.name: routes_before(s1, loop, w, project) for w in workers}
        for row in config.WORK_ROWS:
            given = {name: c for c in work.choices(on, after, row, project, s2.accounts) for name in c.accounts}
            assert set(given) == {name for name, routes in before.items() if row in routes}, (loop.name, row, raw)
            for name, choice in given.items():
                if choice.route != before[name][row]:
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
