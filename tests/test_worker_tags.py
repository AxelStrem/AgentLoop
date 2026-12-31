"""Which items a worker may take, by their tags, for each loop (item account-tag-rules): the setting;
what tracker.py's `next` and `queue` make of `--takers`, on the stub server of test_tracker.py and on
overseer-server; the pick held to the workers an item is for; the loop, on the bare Run of
test_choose.py with a tracker that answers `next` from a list; and the tags the page is given."""
import json
import threading
import urllib.error
import urllib.request
from argparse import Namespace
from types import SimpleNamespace

import pytest

from agentloop import accounts, choose, config, loop, server

from test_choose import NOW, a_loop, auto_run, everyone_alive, folders, home, rate, reach, settings_of, worker  # noqa: F401 - home is a fixture
from test_quick_add import DOC as SERVED_DOC, served, tool  # noqa: F401 - served is a fixture
from test_resume import done, repo  # noqa: F401 - repo is a fixture
from test_tracker import DOC, StubServer, tracker

UI = {"require": ["ui"]}
NOT_UI = {"exclude": ["ui"]}


# The setting

def test_it_is_checked():
    check = lambda value: config.check_run_settings("s", "settings", {"workerTags": value})
    check({"a": {"require": ["ui", "core"], "exclude": ["docs"]}, "gone": {}, "b": {"exclude": []}})
    for wrong, where in ((["a"], "workerTags"), ({"a": ["ui"]}, "workerTags.a"), ({"a": {"only": ["ui"]}}, "workerTags.a"),
                         ({"a": {"require": "ui"}}, "workerTags.a.require"), ({"a": {"exclude": [1]}}, "workerTags.a.exclude"),
                         ({"a": {"require": ["ui"], "exclude": ["ui"]}}, "requires and excludes ui")):
        with pytest.raises(config.ConfigError, match=where):
            check(wrong)


def test_it_merges_per_worker_so_that_a_copy_can_clear_one():
    merged = config.merge_layers({"workerTags": {"a": UI, "b": NOT_UI}}, {"workerTags": {"a": {}}})
    assert merged["workerTags"] == {"a": {}, "b": NOT_UI}


def test_only_a_loop_may_say_it(tmp_path):
    with pytest.raises(config.ConfigError, match="settings.workerTags"):
        config.check_project({"repos": ["x"], "settings": {"workerTags": {"a": UI}}}, "proj")
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"format": 1, "defaults": {"workerTags": {"a": UI}}}), encoding="utf-8")
    with pytest.raises(config.ConfigError, match="defaults.workerTags"):
        config.load_settings(path)


# tracker.py

def test_every_required_tag_and_no_excluded_one():
    may = lambda rule, labels: tracker.may_take(rule, {"labels": labels})
    both = {"require": ["ui", "core"]}
    assert may(both, "core, ui, docs") and not may(both, "ui") and not may(both, "")
    either = {"exclude": ["ui", "core"]}
    assert may(either, "docs") and may(either, "") and not may(either, "core, docs")
    assert may({}, "ui") and may({}, "")
    assert not may({"require": ["core"], "exclude": ["ui"]}, "core, ui")


@pytest.fixture
def items():
    server = StubServer()
    server.people = lambda t: []
    text = "".join(f"""        - {{
            - added = "2026-10-01T00:00:00+00:00"
            - handle = "{handle}"
            - title = "An item"
            - stage = "ready"
            - labels = "{labels}"
        }}
""" for handle, labels in (("page", "ui"), ("loop", "core"), ("bare", "")))
    server.texts[DOC] = server.texts[DOC].replace("    - Items {\n", "    - Items {\n" + text, 1)
    return server


def _next(server, capsys, takers=None, prefer=None):
    given = None if takers is None else json.dumps(takers)
    tracker.next_item(tracker.Tracker(DOC, server), Namespace(owner=None, prefer=prefer, assigned_only=False, takers=given))
    return json.loads(capsys.readouterr().out)


def test_next_offers_what_one_of_the_workers_may_take(items, capsys):
    said = _next(items, capsys, {"a": NOT_UI, "b": {"require": ["core"]}})
    assert said["handle"] == "loop" and said["takers"] == ["a", "b"] and "page" in said["tagged"]
    said = _next(items, capsys, {"a": NOT_UI, "b": UI})
    assert said["handle"] == "page" and said["takers"] == ["b"] and "tagged" not in said


def test_next_goes_on_only_to_an_item_the_worker_may_take(items, capsys):
    assert _next(items, capsys, {"a": NOT_UI}, prefer="bare")["preferred"] is True
    said = _next(items, capsys, {"a": NOT_UI}, prefer="page")
    assert said["preferred"] is False and "page" in said["tagged"]


def test_next_signals_when_no_worker_may_take_any(items, capsys):
    said = _next(items, capsys, {"a": {"require": ["nothing-has-it"]}})
    assert said["signal"] and {"page", "loop", "bare"} <= set(said["tagged"])
    assert _next(items, capsys, {})["signal"]


def test_next_without_it_says_nothing_of_tags(items, capsys):
    said = _next(items, capsys)
    assert said["handle"] == "page" and "takers" not in said and "tagged" not in said


def test_rules_that_are_no_rules_are_refused(items):
    for wrong in ("{", "[]", '{"a": []}', '{"a": {"require": "ui"}}'):
        with pytest.raises(SystemExit, match="--takers"):
            tracker.takers_of(Namespace(takers=wrong))


def test_queue_lists_what_tags_hold(items, capsys):
    tracker.queue(tracker.Tracker(DOC, items), Namespace(owner=None, assigned_only=False, takers=json.dumps({"a": NOT_UI})))
    assert any(line.split()[:3] == ["tags", "ready", "page"] for line in capsys.readouterr().out.splitlines())


def test_next_on_a_server_takes_the_option(served):
    said = json.loads(tool(served, "next", "--takers", json.dumps({"a": {"exclude": ["core"]}, "b": {}})).stdout)
    assert said["handle"] == "alpha" and said["takers"] == ["b"]
    said = json.loads(tool(served, "next", "--takers", json.dumps({"a": {"exclude": ["core"]}})).stdout)
    assert said["signal"] and said["tagged"] == ["alpha"]


# The pick

def test_a_pick_is_held_to_the_workers_the_item_is_for(home):
    f = folders(home, "c1", "c2", "c3")
    s = settings_of(home, *(worker(f"w{i}", claude=f[f"c{i}"], overseer=reach(home)) for i in (1, 2, 3)))
    for name, used in (("w1", 0.1), ("w2", 0.6), ("w3", 0.3)):
        accounts.save_usage(name, rate(used5=0.1, used7=used), NOW - 60)
    pick = lambda only, **more: choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, only=only, **more)
    assert pick(None).worker.name == "w1"
    assert pick(["w2", "w3"]).worker.name == "w3"
    # Force holds among them, and brings in none that is not.
    assert pick(["w2", "w3"], modes={"w1": "force", "w2": "force"}).worker.name == "w2"
    accounts.save_usage("w2", rate(used5=1.0, used7=0.1), NOW - 60)
    assert pick(["w2"]).worker is None


# The loop

def tag_run(tmp_path, monkeypatch, repo, home, items: list[tuple[str, str]], rules: dict, auto=True, **settings) -> loop.Run:
    """auto_run's loop with its `next` answered from `items`, (handle, tags), as tracker.py answers
    it: each is taken off as its session runs. `run.worked` is (handle, account) of each session."""
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    left = [{"handle": h, "labels": labels, "stage": "ready", "complexity": "low", "title": "T"} for h, labels in items]
    run.worked, run.left = [], left
    run.auto = auto
    run.overrides = {}
    run.settings.update(settings)
    run._auto_start = lambda: run.settings["autoStart"]
    looped = a_loop(tracker=run.tracker)
    looped.settings = {"workerTags": rules}
    run.machine.settings.loops = [looped]
    asked = run.read_tracker

    def read_tracker(*args):
        if args[0] != "next":
            return dict(next((i for i in left if i["handle"] == args[1]), {"handle": args[1], "stage": "testing"})) if args[0] == "show" else asked(*args)
        takers = json.loads(args[args.index("--takers") + 1]) if "--takers" in args else None
        free, held = [], []
        for item in left:
            may = None if takers is None else [w for w, rule in takers.items() if tracker.may_take(rule, item)]
            barred = {w: tracker.kept_by([rule], item) for w, rule in (takers or {}).items() if w not in may}
            (held if may == [] else free).append(dict(item, **({"takers": may, "barred": barred} if may else {})))
        more = {"tagged": [i["handle"] for i in held],
                "taggedBy": {i["handle"]: tracker.kept_by(takers.values(), i) for i in held}} if held else {}
        if not free:
            return {"signal": "Nothing to work.", **more}
        prefer = args[args.index("--prefer") + 1] if "--prefer" in args else None
        first = next((i for i in free if i["handle"] == prefer), free[0])
        return dict(first, preferred=first["handle"] == prefer, **more)

    def invoke_item(item, *args):
        run.worked.append((item["handle"], run.worker.name))
        left[:] = [i for i in left if i["handle"] != item["handle"]]
        return True

    run.read_tracker = read_tracker
    run.read_next = lambda *args: loop.Run.read_next(run, *args)
    run.invoke_item = invoke_item
    return run


def reports(**used7):
    for name, used in used7.items():
        accounts.save_usage(name, rate(used5=0.1, used7=used), NOW - 60)


def test_each_item_goes_to_a_worker_its_tags_allow(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui"), ("core", "core"), ("page2", "ui")], {"w1": NOT_UI, "w2": UI})
    reports(w1=0.1, w2=0.9)
    assert run._loop() == 0
    assert run.worked == [("page", "w2"), ("core", "w1"), ("page2", "w2")]
    assert " Auto: page is not for w1, by its tags; it is for w2." in run.lines


def test_with_no_rules_next_is_asked_as_ever(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui")], {"w1": {}, "w2": {"require": []}})
    reports(w1=0.1, w2=0.9)
    assert run._takers() is None
    assert run._loop() == 0 and run.worked == [("page", "w1")]


def test_an_item_whose_only_worker_is_blocked_is_passed_over(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui"), ("core", "core")], {"w1": NOT_UI, "w2": UI})
    reports(w1=0.1, w2=1.0)
    awaited = []
    run._idle = lambda awaiting=None: awaited.append(awaiting)
    assert run._loop() == 0
    assert run.worked == [("core", "w1")]
    # Then what is left is only for the blocked one: it is waited for, though Auto start is off.
    assert awaited == [["w2"]] and run.status["awaiting"] == ["w2"]


def test_it_waits_for_the_blocked_worker_and_goes_on_once_it_is_free(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui")], {"w1": NOT_UI, "w2": UI}, autoStartMinutes=10_000)
    reports(w1=0.1, w2=0.1)
    accounts.save_usage("w2", rate(used5=0.1, used7=1.0, days7=0.01), NOW - 60)
    at = [NOW]
    run.clock = SimpleNamespace(now=lambda: at[0], sleep=lambda s: at.__setitem__(0, at[0] + 60))
    run._watcher = lambda say: SimpleNamespace(watching=False, changes=0, stop=lambda: None)
    run.bench = lambda action: True
    run._update_program = lambda: None
    run.update_looked = float("inf")
    run.finish_tested = lambda: None
    assert run._loop() == 0
    assert run.worked == [("page", "w2")] and run.ended_by == "empty"
    # Freed at its reset, long before the next set look.
    assert at[0] - NOW < 3600 and run.status["awaiting"] == []


def test_items_no_worker_may_take_do_not_keep_it_waiting(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("docs", "docs")], {"w1": UI, "w2": UI})
    reports(w1=0.1, w2=1.0)
    run._idle = lambda awaiting=None: pytest.fail("nothing is awaited")
    assert run._loop() == 0
    assert run.worked == [] and run.ended_by == "empty" and run.status["tagged"] == 1
    assert any("kept by its tags" in line for line in run.lines)


def test_a_loop_on_a_worker_of_its_own_passes_over_an_item(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui"), ("core", "core")], {"w1": NOT_UI}, auto=False)
    run._over = run._refused = lambda: None
    assert run._loop() == 0
    assert run.worked == [("core", "w1")] and run.status["tagged"] == 1


def test_a_session_goes_on_only_to_an_item_its_worker_may_take(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [("page", "ui"), ("core", "core")], {"w1": NOT_UI})
    run._over = run._refused = lambda: None
    run.tried = lambda *a: False
    run.suggested = "page"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0) is None
    assert any("page; not in this session: its tags keep it from w1" in line for line in run.lines)
    # Though w2, which has no rule, is free to take it.
    assert run._takers() == {"w1": NOT_UI, "w2": {}}
    run.suggested = "core"
    assert run.next_in_session({"model": "opus", "effort": "high"}, 0)[0]["handle"] == "core"


def test_one_that_only_transcribes_is_held_to_no_tags(tmp_path, monkeypatch, repo, home):
    run = tag_run(tmp_path, monkeypatch, repo, home, [], {"w1": UI}, transcribeOnly=True)
    assert run._takers() is None


# The tags the page offers

def test_the_page_is_given_the_trackers_tags(served, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(served.tmp / "home"))
    path = config.paths().settings
    path.parent.mkdir(parents=True, exist_ok=True)
    key = served.tmp / "agent.key"
    url = next(v for k, v in served.env.items() if k.endswith("URL"))
    path.write_text(json.dumps({"format": 1, "workers": [
        {"name": "w1", "overseer": {"server": url, "keyFile": str(key)}},
        {"name": "w2", "overseer": {"server": url, "keyFile": str(served.tmp / "gone.key")}}],
        "loops": [{"name": n, "tracker": SERVED_DOC, "worker": w, "repos": {}} for n, w in (("one", "w1"), ("two", "w2"))]}), encoding="utf-8")
    page = server.Server(0, token="t" * 24)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        def get(name):
            request = urllib.request.Request(f"{page.url.split('?')[0].rstrip('/')}/api/loops/{name}/tags", headers={"Authorization": f"Bearer {page.token}"})
            return json.loads(urllib.request.urlopen(request, timeout=30).read())

        assert get("one")["tags"] == {"core": "core", "ui": "UI"}
        with pytest.raises(urllib.error.HTTPError) as refused:
            get("two")
        said = refused.value.read().decode()
        assert refused.value.code == 502 and "could not be read" in said and "gone.key" not in said
    finally:
        page.shutdown()
        page.server_close()
