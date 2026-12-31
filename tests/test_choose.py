"""The auto worker (item auto-worker-choice): how a worker is judged and picked, the record of
which loop is on which worker, the settings that allow `auto`, and an auto loop moving to another
worker between items but not before a build. Driven on usage reports written as sessions keep
them, and on a bare Run as test_resume drives one; no claude is run."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import accounts, choose, config, engine, loop, server, session

from test_check_usage import call
from test_resume import bare_run, done, repo  # noqa: F401 - repo is a fixture

NOW = 1_800_000_000.0
DAY = 86400.0


def rate(used5: float | None = None, used7: float | None = None, days7: float = 3.5, status: str = "allowed",
         resets5: float | None = None) -> dict:
    windows = {}
    if used5 is not None:
        windows["five_hour"] = {"utilization": used5, "resetsAt": resets5 or NOW + 2 * 3600}
    if used7 is not None:
        windows["seven_day"] = {"utilization": used7, "resetsAt": NOW + days7 * DAY}
    return {"status": status, "unifiedWindows": windows}


def worker(name: str, **more) -> config.Worker:
    return config.Worker(name, more.pop("claude", None), more.pop("overseer", None), **more)


def judged(rate_: dict | None, **more) -> choose.Judged:
    w = more.pop("w", None) or worker("w", limits=more.pop("limits", None))
    return choose.judge(w, (NOW - 60, rate_) if rate_ is not None else None, more.pop("approved", {}), NOW, **more)


# Judging one worker

def test_a_used_up_five_hour_window_blocks_it():
    j = judged(rate(used5=1.0, used7=0.2))
    assert j.blocked and "5-hour" in j.blocked and j.until == NOW + 2 * 3600


def test_a_window_whose_reset_has_passed_counts_as_unused():
    j = judged(rate(used5=1.0, used7=0.2, resets5=NOW - 10))
    assert j.blocked is None and j.left5 == 1.0


def test_its_own_limit_blocks_it_unless_approved():
    limits = {"seven_day": 0.5}
    assert judged(rate(used5=0.1, used7=0.6), limits=limits).blocked.startswith("past its own weekly limit")
    assert judged(rate(used5=0.1, used7=0.6), limits=limits, approved={"seven_day": NOW + 100}).blocked is None


def test_a_refusal_holds_until_its_reset():
    refused = dict(rate(used5=0.2, used7=0.2), status="rejected", resetsAt=NOW + 600)
    assert judged(refused).until == NOW + 600
    assert judged(dict(refused, resetsAt=NOW - 1)).blocked is None


def test_little_five_hour_usage_left_lowers_it():
    assert judged(rate(used5=0.9, used7=0.5)).score < judged(rate(used5=0.2, used7=0.5)).score


def test_weekly_usage_left_is_weighed_against_the_week_left():
    # The same share left, one resetting tomorrow: that one is used first.
    assert judged(rate(used5=0.1, used7=0.5, days7=1)).score > judged(rate(used5=0.1, used7=0.5, days7=6)).score
    # More left, the same reset: more wins.
    assert judged(rate(used5=0.1, used7=0.2)).score > judged(rate(used5=0.1, used7=0.6)).score


def test_an_idle_account_wins_over_a_busy_one_of_about_the_same_usage():
    assert judged(rate(used5=0.1, used7=0.4)).score > judged(rate(used5=0.1, used7=0.4), running=1).score


def test_a_large_imbalance_still_wins_over_an_idle_account():
    # Much weekly usage left and room for several tasks, two at work on it already, against
    # an idle account with half as much left.
    busy = judged(rate(used5=0.1, used7=0.2), running=2)
    idle = judged(rate(used5=0.1, used7=0.6))
    assert busy.score > idle.score


def test_an_account_never_reported_is_tried_without_beating_a_good_one():
    unknown = judged(None)
    assert unknown.blocked is None and not unknown.reported
    assert judged(rate(used5=0.0, used7=0.1)).score > unknown.score > judged(rate(used5=0.9, used7=0.9)).score


def test_the_last_account_counts_a_little_less():
    assert judged(rate(used5=0.1, used7=0.5), was_last=True).score < judged(rate(used5=0.1, used7=0.5)).score


# Picking among the settings' workers

@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    key = tmp_path / "agents.key"
    key.write_text("k")
    return tmp_path


def settings_of(home: Path, *workers: config.Worker) -> config.Settings:
    return config.Settings(home / "settings.json", {}, list(workers))


def reach(home: Path, server: str = "http://127.0.0.1:1") -> dict:
    return {"server": server, "keyFile": str(home / "agents.key")}


def a_loop(name: str = "l", tracker: str = "a/projects/proj.os", overseer: dict | None = None) -> config.Loop:
    return config.Loop(name, "proj", config.AUTO, {}, {}, tracker=tracker, overseer=overseer)


def folders(home: Path, *names: str) -> dict[str, str]:
    made = {}
    for name in names:
        (home / name).mkdir(exist_ok=True)
        made[name] = str(home / name)
    return made


def everyone_alive(name, entry):
    return True


def test_it_picks_the_worker_with_more_left_and_says_why(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.1, used7=0.7), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.1, used7=0.2), NOW - 60)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW)
    assert picked.worker.name == "w2"
    assert picked.line().startswith("Auto: picked w2: weekly 80% left with 3.5 of 7 days to go")
    assert choose._read()["loops"]["l"]["worker"] == "w2"


def test_only_workers_that_reach_the_tracker_as_it_does_and_can_sign_in(home, monkeypatch):
    f = folders(home, "c1", "c2")
    monkeypatch.delenv("NO_SUCH_TOKEN", raising=False)
    s = settings_of(home,
                    worker("w1", claude=f["c1"], overseer=reach(home)),
                    worker("other", claude=f["c2"], overseer=reach(home, "http://127.0.0.1:2")),
                    worker("gone", claude=str(home / "missing"), overseer=reach(home)),
                    worker("token", claude=None, overseer=reach(home), sign_in={"token": "NO_SUCH_TOKEN"}),
                    worker("none", claude=f["c2"]))
    assert [w.name for w in choose.candidates(s, a_loop())] == ["w1"]
    # A loop that names its own server takes every worker that can sign in.
    assert [w.name for w in choose.candidates(s, a_loop(overseer=reach(home)))] == ["w1", "other", "none"]


def test_only_workers_that_take_the_same_items_as_the_base_worker(home):
    f = folders(home, "c1", "c2", "c3")
    mine = worker("mine", claude=f["c1"], overseer=reach(home), assigned_only=True)
    any_ = worker("any", claude=f["c2"], overseer=reach(home))
    too = worker("too", claude=f["c3"], overseer=reach(home), assigned_only=True)
    assert [w.name for w in choose.candidates(settings_of(home, mine, any_, too), a_loop())] == ["mine", "too"]
    assert [w.name for w in choose.candidates(settings_of(home, any_, mine, too), a_loop())] == ["any"]


def test_an_account_another_loop_works_this_tracker_with_is_left_out_unless_it_is_the_only_free_one(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.0, used7=0.1), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.0, used7=0.8), NOW - 60)
    choose.note("other", "proj", "a/projects/proj.os", "w1", busy=False, now=NOW)
    assert choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW).worker.name == "w2"
    # On another tracker it does not count.
    choose.note("other", "proj", "a/projects/else.os", "w1", busy=False, now=NOW)
    assert choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW).worker.name == "w1"
    # The only free one is taken all the same.
    choose.note("other", "proj", "a/projects/proj.os", "w1", busy=False, now=NOW)
    accounts.save_usage("w2", rate(used5=1.0, used7=0.8), NOW - 60)
    assert choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW).worker.name == "w1"


def test_a_loop_that_is_gone_is_not_counted(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.0, used7=0.1), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.0, used7=0.5), NOW - 60)
    choose.note("dead", "proj", "a/projects/proj.os", "w1", busy=True, now=NOW)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=lambda name, e: name != "dead", now=NOW)
    assert picked.worker.name == "w1"
    choose.leave("dead")
    assert "dead" not in choose._read()["loops"]


def test_loops_at_work_on_an_account_spread_the_next_pick(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.1, used7=0.4), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.1, used7=0.45), NOW - 60)
    one = choose.pick(s, a_loop("one"), "a/projects/x.os", alive=everyone_alive, now=NOW)
    two = choose.pick(s, a_loop("two"), "a/projects/y.os", alive=everyone_alive, now=NOW)
    assert (one.worker.name, two.worker.name) == ("w1", "w2")


def test_two_workers_on_one_account_share_its_report_and_its_loops(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("a", claude=f["c1"], overseer=reach(home)), worker("b", claude=f["c1"], overseer=reach(home)),
                    worker("c", claude=f["c2"], overseer=reach(home)))
    # b's report is the newer: the account is used up, so neither a nor b is picked.
    accounts.save_usage("a", rate(used5=0.0, used7=0.1), NOW - 600)
    accounts.save_usage("b", rate(used5=1.0, used7=0.1), NOW - 60)
    accounts.save_usage("c", rate(used5=0.5, used7=0.9), NOW - 60)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW)
    assert picked.worker.name == "c"
    assert [j.worker.name for j in picked.judged if j.blocked] == ["a", "b"]


def test_every_worker_blocked_picks_none_and_says_when_one_is_free(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=1.0, used7=0.1, resets5=NOW + 900), NOW - 60)
    accounts.save_usage("w2", rate(used5=1.0, used7=0.1, resets5=NOW + 300), NOW - 60)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW)
    assert picked.worker is None and picked.until == NOW + 300
    assert picked.line().startswith("Auto: every worker is blocked")
    assert "l" not in choose._read()["loops"]


# The workers left out (item auto-left-out)

def test_why_each_worker_is_left_out(home, monkeypatch):
    f = folders(home, "c1", "c2")
    monkeypatch.delenv("NO_SUCH_TOKEN", raising=False)
    (home / "secret.key").write_text("ovk-secret")
    own = {**reach(home), "keyFile": str(home / "secret.key")}
    s = settings_of(home,
                    worker("w1", claude=f["c1"], overseer=reach(home)),
                    worker("fine", claude=f["c2"], overseer=reach(home, "http://127.0.0.1:1/")),
                    worker("server", claude=f["c2"], overseer=reach(home, "http://127.0.0.1:2")),
                    worker("key", claude=f["c2"], overseer=own),
                    worker("keyless", claude=f["c2"], overseer={**own, "keyFile": str(home / "no.key")}),
                    worker("mine", claude=f["c2"], overseer=reach(home), assigned_only=True),
                    worker("gone", claude=str(home / "missing"), overseer=reach(home)),
                    worker("token", claude=None, overseer=reach(home), sign_in={"token": "NO_SUCH_TOKEN"}),
                    worker("none", claude=f["c2"]))
    out = choose.left_out(s, a_loop())
    assert out == {
        "server": "reaches the tracker on another server (http://127.0.0.1:2) than w1 (http://127.0.0.1:1)",
        "keyless": f"its key file ({home / 'no.key'}) is not there",
        "mine": "takes only the items assigned to it, and w1 takes any",
        "gone": f"has no sign-in: its folder {home / 'missing'} is missing",
        "token": "has no sign-in: NO_SUCH_TOKEN is not set",
        "none": "names no server to reach the tracker with",
    }
    assert [w.name for w in choose.candidates(s, a_loop())] == ["w1", "fine", "key"]
    # One whose account the loop found may not work the tracker is no candidate, and says so.
    assert [w.name for w in choose.candidates(s, a_loop(), refused={"key": "may not"})] == ["w1", "fine"]
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, refused={"key": "may not"})
    assert picked.left_out["key"] == "may not"
    # A loop with a server of its own is reached alike by them all.
    assert set(choose.left_out(s, a_loop(overseer=reach(home)))) == {"mine", "gone", "token"}


def test_workers_for_assigned_items_only_share_the_loops_key(home):
    f = folders(home, "c1", "c2")
    (home / "b.key").write_text("k2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home), assigned_only=True),
                    worker("w2", claude=f["c2"], overseer={**reach(home), "keyFile": str(home / "b.key")}, assigned_only=True))
    assert "its own account" in choose.left_out(s, a_loop())["w2"]
    assert choose.left_out(s, a_loop(overseer=reach(home))) == {}


def test_a_pick_names_those_left_out_but_not_the_excluded(home):
    f = folders(home, "c1", "c2")
    other = reach(home, "http://127.0.0.1:2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=other),
                    worker("w3", claude=f["c2"], overseer=other), worker("cx", engine="codex", overseer=other))
    pick = lambda modes: choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, modes=modes)
    # A Codex worker is excluded until it is named.
    assert set(pick({"w2": "exclude"}).left_out) == {"w3"}
    assert pick({"w2": "exclude"}).left_line().startswith("Left out: w3 (reaches the tracker on another server")
    assert set(pick({"cx": "force"}).left_out) == {"w2", "w3", "cx"}
    # Said when every worker is blocked too, and nothing when none is left out.
    accounts.save_usage("w1", rate(used5=1.0, resets5=NOW + 900), NOW - 60)
    blocked = pick({"w2": "exclude"})
    assert blocked.worker is None and set(blocked.left_out) == {"w3"}
    assert pick({"w2": "exclude", "w3": "exclude"}).left_line() == ""


def test_a_run_says_who_is_left_out_once_and_again_when_it_changes(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    w2 = run.machine.settings.workers[1]
    said = lambda: [line for line in run.lines if "Left out: w2" in line]
    w2.overseer = reach(home, "http://127.0.0.1:2")
    # A pick that prints no line leaves it to the next one that does.
    assert run._choose(busy=False) is None and not run.lines
    assert run._choose() is None and len(said()) == 1
    assert run._choose() is None and len(said()) == 1
    w2.overseer = {**reach(home), "keyFile": str(home / "b.key")}
    assert run._choose() is None and len(said()) == 2 and "is not there" in said()[1]
    # Back in the pick, then out again for the same reason: news again.
    w2.overseer = reach(home)
    assert run._choose() is None and len(said()) == 2
    w2.overseer = {**reach(home), "keyFile": str(home / "b.key")}
    run.worker = run.machine.settings.workers[0]
    assert run._choose() is None and len(said()) == 3


def test_the_page_is_given_who_auto_leaves_out(home):
    f = folders(home, "c1", "c2")
    workers = [{"name": "w1", "claude": f["c1"], "overseer": reach(home)},
               {"name": "w2", "claude": f["c2"], "overseer": {**reach(home), "keyFile": str(home / "b.key")}}]
    loops = [{"name": "l", "tracker": "a/projects/proj.os", "worker": "auto"},
             {"name": "own", "tracker": "a/projects/else.os", "worker": "w1", "overseer": reach(home)}]
    config.save_settings({"format": 1, "workers": workers, "loops": loops, "defaults": {}}, config.paths().settings)
    page = server.Server(0, token="t" * 24)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        status, got = call(page, "GET", "/api/settings")
        assert status == 200 and list(got["autoLeftOut"]["l"]) == ["w2"] and got["autoLeftOut"]["own"] == {}
        assert "is not there" in got["autoLeftOut"]["l"]["w2"]
        # A key of its own that is there keeps it out no more, and is not in the answer.
        (home / "b.key").write_text("ovk-secret")
        status, put = call(page, "PUT", "/api/settings", {"version": got["version"], "settings": got["settings"]})
        assert status == 200 and put["autoLeftOut"] == {"l": {}, "own": {}} and "ovk-secret" not in json.dumps(put)
    finally:
        page.shutdown()
        page.server_close()


# The settings

def test_auto_is_a_loops_worker_and_no_workers_name(home):
    w = {"name": "w1", "claude": None, "overseer": reach(home)}
    looped = {"name": "l", "tracker": "a/projects/proj.os", "worker": "auto"}
    path = home / "s.json"
    config.save_settings({"format": 1, "workers": [w], "loops": [looped], "defaults": {}}, path)
    s = config.load_settings(path)
    assert s.loops[0].worker == config.AUTO
    assert config.loop_worker(s, s.loops[0]).name == "w1"
    assert config.overseer_for(s, s.loops[0]) == reach(home)
    with pytest.raises(config.ConfigError):
        config.save_settings({"format": 1, "workers": [dict(w, name="auto")], "loops": [], "defaults": {}}, path)


def test_auto_base_is_the_default_worker_with_a_server_else_the_first():
    s = config.Settings(Path("s.json"), {}, [worker("bare"), worker("served", overseer={"server": "x", "keyFile": "k"})])
    assert config.auto_base(s, a_loop()).name == "served"
    assert config.auto_base(s, a_loop(overseer={"server": "x", "keyFile": "k"})).name == "bare"


# An auto loop

def auto_run(tmp_path, monkeypatch, repo, home, sessions, picks: list[dict]) -> loop.Run:
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    monkeypatch.setattr(config, "load_settings", lambda path=None: s)
    run = bare_run(tmp_path / "run", monkeypatch, repo, sessions, {p["handle"]: dict(p, stage="testing") for p in picks})
    run.auto = run.choosing = True
    run.told_left_out, run.access = {}, {}
    run.loop = a_loop(tracker=run.tracker)
    run.machine = SimpleNamespace(settings=s)
    run.worker = s.workers[0]
    run._pause = lambda between=True: loop.Run._pause(run, between)
    run.claudes = []
    monkeypatch.setattr(session, "session_variables", lambda **k: run.claudes.append(k["account"]) or {"AGENT_SCRATCH": str(k["scratch"])})
    queue = list(picks)
    run.read_next = lambda *args: dict(queue.pop(0)) if queue else {"signal": "Nothing to work."}
    return run


def test_an_auto_loop_picks_again_for_each_item(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    accounts.save_usage("w1", rate(used5=0.1, used7=0.5), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.1, used7=0.5), NOW - 60)

    def work(spec):
        return done()

    items = [{"handle": "one", "stage": "ready", "complexity": "low", "title": "T"},
             {"handle": "two", "stage": "ready", "complexity": "low", "title": "T"}]
    run = auto_run(tmp_path, monkeypatch, repo, home, [work, work], items)
    assert run._loop() == 0
    # The two are about equal: the second item goes to the one the first did not have.
    assert run.claudes == [str(home / "c1"), str(home / "c2")]
    assert any(line.startswith(" Auto: picked w1") for line in run.lines)
    assert any(line.startswith(" Auto: picked w2") for line in run.lines)


def test_before_a_build_an_auto_loop_stays_on_its_worker(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    accounts.save_usage("w1", rate(used5=0.1, used7=0.9), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.1, used7=0.1), NOW - 60)
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    assert run._pause(between=False) is None
    assert run.worker.name == "w1"
    assert run._pause() is None
    assert run.worker.name == "w2"


def test_a_cut_off_session_is_taken_up_on_the_worker_it_ran_on(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    item = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}
    run.read_tracker = lambda *args: dict(item) if args[0] == "show" else None
    loop.write_json(run.interrupted_file, {"item": "item", "kind": "build", "route": {"model": "opus"}, "session": "s1",
                                           "before": {}, "ended": "killed", "worker": "w2"})
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda sid, claude=None: Path(sid) if claude == str(home / "c2") else None)
    taken = run.take_interrupted()
    assert run.worker.name == "w2" and taken is not None and taken.resume


# Which workers take part (item auto-select-agent-modes)

def test_a_worker_is_included_on_claude_and_excluded_on_codex_unless_named():
    claude, codex = worker("c"), worker("x", engine="codex")
    assert (choose.mode(claude, {}), choose.mode(codex, None)) == ("include", "exclude")
    assert (choose.mode(claude, {"c": "exclude"}), choose.mode(codex, {"x": "force"})) == ("exclude", "force")


def test_an_excluded_worker_is_no_candidate(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    assert [w.name for w in choose.candidates(s, a_loop(), {"w1": "exclude"})] == ["w2"]
    accounts.save_usage("w1", rate(used5=0.0, used7=0.0), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.5, used7=0.9), NOW - 60)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, modes={"w1": "exclude"})
    assert picked.worker.name == "w2" and [j.worker.name for j in picked.judged] == ["w2"]


def test_a_forced_worker_ignores_its_week():
    # Little of its week left, and most of the week still to go: forced, it scores as though full.
    plain = judged(rate(used5=0.1, used7=0.9, days7=6))
    forced = judged(rate(used5=0.1, used7=0.9, days7=6), forced=True)
    assert forced.score > plain.score and forced.score == pytest.approx(choose.WEEK_CAP)
    # Its blocks are any other's.
    assert judged(rate(used5=0.1, used7=1.0), forced=True).blocked
    assert judged(rate(used5=0.1, used7=0.6), forced=True, limits={"seven_day": 0.5}).blocked


def test_a_forced_worker_with_five_hour_room_is_picked_first(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.0, used7=0.0, days7=0.5), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.6, used7=0.8, days7=6), NOW - 60)
    assert choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, take=False).worker.name == "w1"
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, take=False, modes={"w2": "force"})
    assert picked.worker.name == "w2" and "forced" in picked.line()


def test_a_forced_worker_low_on_five_hour_usage_gives_way(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, worker("w1", claude=f["c1"], overseer=reach(home)), worker("w2", claude=f["c2"], overseer=reach(home)))
    accounts.save_usage("w1", rate(used5=0.0, used7=0.3), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.95, used7=0.5), NOW - 60)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, take=False, modes={"w2": "force"})
    assert picked.worker.name == "w1"
    # Loops at work on it take its 5-hour room as well.
    accounts.save_usage("w2", rate(used5=0.5, used7=0.5), NOW - 60)
    choose.note("a", "proj", "a/projects/x.os", "w2", busy=True, now=NOW)
    choose.note("b", "proj", "a/projects/y.os", "w2", busy=True, now=NOW)
    picked = choose.pick(s, a_loop(), "a/projects/proj.os", alive=everyone_alive, now=NOW, take=False, modes={"w2": "force"})
    assert picked.worker.name == "w1"


def test_autoworkers_is_checked_merged_per_worker_and_not_a_projects():
    config.check_run_settings("s", "defaults", {"autoWorkers": {"a": "force", "gone": "exclude"}})
    with pytest.raises(config.ConfigError, match="autoWorkers.a"):
        config.check_run_settings("s", "defaults", {"autoWorkers": {"a": "on"}})
    with pytest.raises(config.ConfigError, match="autoWorkers"):
        config.check_run_settings("s", "defaults", {"autoWorkers": ["a"]})
    merged = config.effective_settings({"autoWorkers": {"a": "force", "b": "exclude"}}, {"autoWorkers": {"b": "include"}})
    assert merged["autoWorkers"] == {"a": "force", "b": "include"}
    assert config.merge_layers({"autoWorkers": {"a": "force"}}, {"autoWorkers": {"b": "include"}})["autoWorkers"] == {"a": "force", "b": "include"}
    with pytest.raises(config.ConfigError, match="settings.autoWorkers"):
        config.check_project({"repos": ["x"], "settings": {"autoWorkers": {"a": "force"}}}, "proj")


def test_an_auto_loop_picks_by_the_loops_autoworkers_over_the_machines(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    accounts.save_usage("w1", rate(used5=0.1, used7=0.1), NOW - 60)
    accounts.save_usage("w2", rate(used5=0.1, used7=0.9), NOW - 60)
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    s = run.machine.settings
    s.defaults = {"autoWorkers": {"w1": "exclude", "w2": "exclude"}}
    looped = config.Loop("l", "proj", config.AUTO, {}, {"autoWorkers": {"w2": "force"}}, tracker=run.tracker)
    s.loops = [looped]
    run.overrides = {}
    assert run._auto_modes(s) == {"w1": "exclude", "w2": "force"}
    assert run._pause() is None and run.worker.name == "w2"


def programs(monkeypatch, *missing: str) -> None:
    """Each engine's program found by its name, but for those `missing`."""
    def find(its):
        def find_program(setting=None):
            if its.name in missing:
                raise session.SessionError(f"{its.name} not found")
            return f"/bin/{its.name}"
        return find_program

    for its in (engine.CLAUDE, engine.CODEX):
        monkeypatch.setattr(its, "find_program", find(its))


def two_engines(tmp_path, monkeypatch, repo, home, sessions=(), picks=()) -> loop.Run:
    """An auto run on w1, on Claude, that may pick x1, on Codex, too."""
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, list(sessions), list(picks))
    f = folders(home, "x1")
    s = run.machine.settings
    s.workers[1:] = [worker("x1", engine="codex", codex=f["x1"], overseer=reach(home))]
    s.defaults = {"autoWorkers": {"x1": "include"}}
    s.loops = [run.loop]
    run.overrides = {}
    run.program = "/bin/claude"
    return run


def test_a_session_runs_on_the_program_of_the_engine_picked(tmp_path, monkeypatch, repo, home):
    ran = []

    def work(spec):
        ran.append((spec.engine.name, spec.program))
        # Its account is used up now, so that the next item goes to the other engine's.
        accounts.save_usage(run.worker.name, rate(used5=0.1, used7=0.95), NOW)
        accounts.save_usage("x1" if run.worker.name == "w1" else "w1", rate(used5=0.1, used7=0.1), NOW)
        return done()

    accounts.save_usage("w1", rate(used5=0.1, used7=0.9), NOW - 60)
    accounts.save_usage("x1", rate(used5=0.1, used7=0.1), NOW - 60)
    items = [{"handle": h, "stage": "ready", "complexity": "low", "title": "T"} for h in ("one", "two", "three")]
    run = two_engines(tmp_path, monkeypatch, repo, home, [work] * 3, items)
    programs(monkeypatch)
    assert run._loop() == 0
    assert ran == [("codex", "/bin/codex"), ("claude", "/bin/claude"), ("codex", "/bin/codex")]


def test_a_worker_whose_program_is_missing_is_left_out_until_it_is_there(tmp_path, monkeypatch, repo, home):
    accounts.save_usage("w1", rate(used5=0.1, used7=0.9), NOW - 60)
    accounts.save_usage("x1", rate(used5=0.1, used7=0.1), NOW - 60)
    run = two_engines(tmp_path, monkeypatch, repo, home)
    programs(monkeypatch, "codex")
    assert run._choose() is None and run._choose() is None
    assert (run.worker.name, run.program) == ("w1", "/bin/claude")
    assert len([line for line in run.lines if "Left out: x1 (codex not found)" in line]) == 1
    programs(monkeypatch)
    assert run._choose() is None
    assert (run.worker.name, run.program) == ("x1", "/bin/codex")


def test_a_program_gone_since_the_pick_leaves_the_run_on_its_worker(tmp_path, monkeypatch, repo, home):
    accounts.save_usage("w1", rate(used5=0.1, used7=0.9), NOW - 60)
    accounts.save_usage("x1", rate(used5=0.1, used7=0.1), NOW - 60)
    run = two_engines(tmp_path, monkeypatch, repo, home)
    programs(monkeypatch, "codex")
    run._refused_workers = lambda settings, modes: {}
    assert run._choose() is None
    assert (run.worker.name, run.program) == ("w1", "/bin/claude")
    assert any("x1 cannot be used (codex not found); staying on w1" in line for line in run.lines)
    assert not any("picked x1" in line for line in run.lines)
    assert choose._read()["loops"]["l"]["worker"] == "w1"


def test_a_pick_onto_another_engine_writes_its_guide_again(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    f = folders(home, "x1")
    codex = worker("codex", engine="codex", codex=f["x1"], overseer=reach(home))
    programs(monkeypatch)
    written = []
    run._write_system = lambda: written.append(run.engine.name)
    run.system_file.write_text("claude's")
    run._take_worker(run.machine.settings.workers[1])
    assert written == []
    run._take_worker(codex)
    assert written == ["codex"]
    run._take_worker(run.machine.settings.workers[0])
    assert written == ["codex", "claude"]
