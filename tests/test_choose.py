"""The pick (items auto-worker-choice, work-pick): how an account is judged and picked, the priorities
of a row's choices before the usage of their accounts, the record of which loop is on which account,
and a loop moving to another account between items but not before a build, its builds after a failed
one and its own calls on their rows. Driven on usage reports written as sessions keep them, and on a
bare Run as test_resume drives one; no claude is run."""
from pathlib import Path

import pytest

from agentloop import accounts, choose, config, engine, loop, session, work

from fake_accounts import account, put_on, settings_of, table, worker
from test_resume import bare_run, done, repo  # noqa: F401 - repo is a fixture

NOW = 1_800_000_000.0
DAY = 86400.0
TRACKER = "a/projects/proj.os"


def rate(used5: float | None = None, used7: float | None = None, days7: float = 3.5, status: str = "allowed",
         resets5: float | None = None) -> dict:
    windows = {}
    if used5 is not None:
        windows["five_hour"] = {"utilization": used5, "resetsAt": resets5 or NOW + 2 * 3600}
    if used7 is not None:
        windows["seven_day"] = {"utilization": used7, "resetsAt": NOW + days7 * DAY}
    return {"status": status, "unifiedWindows": windows}


def judged(rate_: dict | None, **more) -> choose.Judged:
    a = account("a", limits=more.pop("limits", None), extra_usage=more.pop("extra", False))
    return choose.judge(a, (NOW - 60, rate_) if rate_ is not None else None, more.pop("approved", {}), NOW, **more)


# Judging one account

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


def test_the_loops_only_account_goes_on_past_a_used_up_window_where_it_may():
    used_up = rate(used5=1.0, used7=0.2)
    assert judged(used_up, extra=True).blocked and judged(used_up, alone=True).blocked
    assert judged(used_up, extra=True, alone=True).blocked is None


# Picking among the accounts of a row

@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    key = tmp_path / "agents.key"
    key.write_text("k")
    return tmp_path


def reach(home: Path, server: str = "http://127.0.0.1:1") -> dict:
    return {"server": server, "keyFile": str(home / "agents.key")}


def a_loop(name: str = "l", tracker: str = TRACKER, overseer: dict | None = None) -> config.Loop:
    return config.Loop(name, "proj", "main", {}, {}, tracker=tracker, overseer=overseer)


def folders(home: Path, *names: str) -> dict[str, str]:
    made = {}
    for name in names:
        (home / name).mkdir(exist_ok=True)
        made[name] = str(home / name)
    return made


def two(home: Path, **rows) -> config.Settings:
    """Two Claude accounts, w1 and w2, that every row runs on but those given."""
    f = folders(home, "c1", "c2")
    return settings_of(home, account("w1", claude=f["c1"]), account("w2", claude=f["c2"]),
                       worker=worker(accounts=("w1", "w2"), work=table(**rows)))


def everyone_alive(name, entry):
    return True


def pick(s: config.Settings, name: str = "l", tracker: str = TRACKER, row: str = "low", **how) -> choose.Picked:
    how = {"alive": everyone_alive, "now": NOW, **how}
    return choose.pick(s, a_loop(name, tracker), tracker, work.choices(s.workers[0], None, row, None, s.accounts), **how)


def reports(**used7: float) -> None:
    for name, used in used7.items():
        accounts.save_usage(name, rate(used5=0.1, used7=used), NOW - 60)


def test_it_picks_the_account_with_more_left_and_says_why(home):
    reports(w1=0.7, w2=0.2)
    picked = pick(two(home))
    assert picked.account.name == "w2" and picked.choice.route == config.DEFAULTS["routes"]["low"]
    assert picked.line().startswith("Picked w2: weekly 80% left with 3.5 of 7 days to go")
    # Under the name a loop of an older build reads it by.
    assert choose._read()["loops"]["l"]["worker"] == "w2"


def test_an_account_another_loop_works_this_tracker_with_is_left_out_unless_it_is_the_only_free_one(home):
    s = two(home)
    reports(w1=0.1, w2=0.8)
    choose.note("other", "proj", TRACKER, "w1", busy=False, now=NOW)
    assert pick(s).account.name == "w2"
    # On another tracker it does not count.
    choose.note("other", "proj", "a/projects/else.os", "w1", busy=False, now=NOW)
    assert pick(s).account.name == "w1"
    # The only free one is taken all the same.
    choose.note("other", "proj", TRACKER, "w1", busy=False, now=NOW)
    accounts.save_usage("w2", rate(used5=1.0, used7=0.8), NOW - 60)
    assert pick(s).account.name == "w1"


def test_a_loop_that_is_gone_is_not_counted(home):
    s = two(home)
    reports(w1=0.1, w2=0.5)
    choose.note("dead", "proj", TRACKER, "w1", busy=True, now=NOW)
    assert pick(s, alive=lambda name, e: name != "dead").account.name == "w1"
    choose.leave("dead")
    assert "dead" not in choose._read()["loops"]


def test_loops_at_work_on_an_account_spread_the_next_pick(home):
    s = two(home)
    reports(w1=0.4, w2=0.45)
    picked = [pick(s, name, f"a/projects/{name}.os").account.name for name in ("one", "two")]
    assert picked == ["w1", "w2"]


def test_two_names_of_one_account_share_its_report_and_its_loops(home):
    f = folders(home, "c1", "c2")
    s = settings_of(home, account("a", claude=f["c1"]), account("b", claude=f["c1"]), account("c", claude=f["c2"]))
    # b's report is the newer: the account is used up, so neither a nor b is picked.
    accounts.save_usage("a", rate(used5=0.0, used7=0.1), NOW - 600)
    accounts.save_usage("b", rate(used5=1.0, used7=0.1), NOW - 60)
    accounts.save_usage("c", rate(used5=0.5, used7=0.9), NOW - 60)
    picked = pick(s)
    assert picked.account.name == "c"
    assert [j.account.name for j in picked.judged if j.blocked] == ["a", "b"]


def test_every_account_blocked_picks_none_and_says_when_one_is_free(home):
    accounts.save_usage("w1", rate(used5=1.0, used7=0.1, resets5=NOW + 900), NOW - 60)
    accounts.save_usage("w2", rate(used5=1.0, used7=0.1, resets5=NOW + 300), NOW - 60)
    picked = pick(two(home))
    assert picked.account is None and picked.until == NOW + 300
    assert picked.line().startswith("Every account is blocked")
    assert "l" not in choose._read()["loops"]


# The priorities of a row's choices

FIRST_W1 = [{"accounts": ["w1"], "model": "opus"}, {"accounts": ["w2"], "model": "sonnet", "priority": 2}]


def test_priority_goes_before_usage(home):
    reports(w1=0.9, w2=0.1)
    s = two(home, low=FIRST_W1)
    picked = pick(s)
    assert picked.account.name == "w1" and picked.choice.route["model"] == "opus"
    assert "w2: " in picked.line() and "priority 2" in picked.line()
    # Equal priorities go by the usage, each with the route of its own choice.
    s.workers[0].work["low"] = [FIRST_W1[0], {**FIRST_W1[1], "priority": 1}]
    picked = pick(s)
    assert picked.account.name == "w2" and picked.choice.route["model"] == "sonnet"


def test_the_next_priority_serves_once_an_account_is_past_its_own_limit(home):
    reports(w1=0.6, w2=0.9)
    s = two(home, low=FIRST_W1)
    s.accounts[0].limits = {"seven_day": 0.5}
    assert pick(s).account.name == "w2"
    # Going on past it approved, it is the first again.
    accounts.approve(s.accounts[0], None, NOW)
    assert pick(s).account.name == "w1"


def test_another_loop_on_the_tracker_never_moves_the_pick_to_a_later_priority(home):
    reports(w1=0.6, w2=0.1)
    choose.note("other", "proj", TRACKER, "w1", busy=True, now=NOW)
    assert pick(two(home, low=FIRST_W1)).account.name == "w1"


def test_an_account_in_two_choices_has_the_first_of_the_lowest_priority(home):
    low = [{"accounts": ["w1"], "model": "haiku", "priority": 2}, {"accounts": ["w1"], "model": "opus"}, {"accounts": ["w1"], "model": "sonnet"}]
    assert pick(two(home, low=low)).choice.route["model"] == "opus"


# A loop with several accounts

def auto_run(tmp_path, monkeypatch, repo, home, sessions, picks: list[dict], **rows) -> loop.Run:
    """A bare run on `two`'s settings, its `next` answered from `picks`; `run.accounts_used` is the
    folder of each session's account."""
    run = bare_run(tmp_path / "run", monkeypatch, repo, sessions, {p["handle"]: dict(p, stage="testing") for p in picks})
    run.choosing = True
    run.loop = a_loop(tracker=run.tracker)
    put_on(run, monkeypatch, two(home, **rows))
    run._pause = lambda between=True: loop.Run._pause(run, between)
    run.accounts_used = []
    monkeypatch.setattr(session, "session_variables", lambda **k: run.accounts_used.append(k["account"]) or {"AGENT_SCRATCH": str(k["scratch"])})
    queue = list(picks)
    run.read_next = lambda *args: dict(queue.pop(0)) if queue else {"signal": "Nothing to work."}
    return run


ITEM = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}


@pytest.fixture(autouse=True)
def _run_folder(tmp_path):
    (tmp_path / "run").mkdir()


def test_a_loop_picks_again_for_each_item(tmp_path, monkeypatch, repo, home):
    reports(w1=0.5, w2=0.5)
    run = auto_run(tmp_path, monkeypatch, repo, home, [lambda spec: done()] * 2, [{**ITEM, "handle": "one"}, {**ITEM, "handle": "two"}])
    assert run._loop() == 0
    # The two are about equal: the second item goes to the one the first did not have.
    assert run.accounts_used == [str(home / "c1"), str(home / "c2")]
    assert any(line.startswith(" Picked w1") for line in run.lines)
    assert any(line.startswith(" Picked w2") for line in run.lines)


def test_before_a_build_a_loop_stays_on_its_account(tmp_path, monkeypatch, repo, home):
    reports(w1=0.9, w2=0.1)
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    assert run._pause(between=False) is None and run._pause() is None
    assert run.account.name == "w1"
    assert run.pick_for(ITEM).route == config.DEFAULTS["routes"]["low"] and run.account.name == "w2"


@pytest.mark.parametrize("named", ["accountName", "worker"])
def test_a_cut_off_session_is_taken_up_on_the_account_it_ran_on(tmp_path, monkeypatch, repo, home, named):
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    run.read_tracker = lambda *args: dict(ITEM) if args[0] == "show" else None
    loop.write_json(run.interrupted_file, {"item": "item", "kind": "build", "route": {"model": "opus"}, "session": "s1",
                                           "before": {}, "ended": "killed", named: "w2"})
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda sid, claude=None: Path(sid) if claude == str(home / "c2") else None)
    taken = run.take_interrupted()
    assert run.account.name == "w2" and taken is not None and taken.resume


def test_a_run_says_who_is_left_out_once_and_again_when_it_changes(tmp_path, monkeypatch, repo, home):
    monkeypatch.delenv("NO_SUCH_TOKEN", raising=False)
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    # A third, so that the loop still has two to pick from.
    settings = run.machine.settings
    settings.accounts.append(account("w3", claude=str(home / "missing")))
    settings.workers[0].accounts.append("w3")
    said = lambda: [line for line in run.lines if "Left out: w3" in line]
    run.pick_for(ITEM)
    assert len(said()) == 1 and "has no sign-in: its folder" in said()[0]
    run.pick_for(ITEM)
    assert len(said()) == 1
    settings.accounts[2].sign_in = {"token": "NO_SUCH_TOKEN"}
    run.pick_for(ITEM)
    assert len(said()) == 2 and "NO_SUCH_TOKEN is not set" in said()[1]
    # Back in the pick, then out again for the same reason: news again.
    settings.accounts[2].sign_in = None
    (home / "missing").mkdir()
    run.pick_for(ITEM)
    (home / "missing").rmdir()
    run.pick_for(ITEM)
    assert len(said()) == 3


def test_a_loop_with_every_account_blocked_waits_for_the_first_to_be_free(tmp_path, monkeypatch, repo, home):
    run = auto_run(tmp_path, monkeypatch, repo, home, [], [])
    at = [NOW]
    run.clock.now, run.clock.sleep = lambda: at[0], lambda seconds: at.__setitem__(0, at[0] + 60)
    states = []
    write = run._status
    run._status = lambda **changes: states.append(changes) or write(**changes)
    for name, after in (("w1", 900), ("w2", 300)):
        accounts.save_usage(name, rate(used5=1.0, used7=0.1, resets5=NOW + after), NOW - 60)
    assert run._pause() is None and NOW + 300 <= at[0] < NOW + 900
    assert states[0]["state"] == "paused" and states[0]["limit"] == "auto" and states[-1]["state"] == "running"
    assert run.pick_for(ITEM) is not None and run.account.name == "w2"


# Two engines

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


def two_engines(tmp_path, monkeypatch, repo, home, sessions=(), picks=(), project=None, **rows) -> loop.Run:
    """A run on w1, on Claude, that may pick x1, on Codex, too: for every row, unless given."""
    run = auto_run(tmp_path, monkeypatch, repo, home, list(sessions), list(picks))
    f = folders(home, "x1")
    settings = settings_of(home, account("w1", claude=str(home / "c1")), account("x1", engine="codex", codex=f["x1"]),
                           worker=worker(accounts=("w1", "x1"), work=table("claude", "codex", **rows)))
    put_on(run, monkeypatch, settings, project)
    run.program = "/bin/claude"
    programs(monkeypatch)
    return run


CLAUDE, CODEX = [{"engine": "claude"}], [{"engine": "codex", "model": "gpt-x"}]


def test_a_session_runs_on_the_program_of_the_engine_picked(tmp_path, monkeypatch, repo, home):
    ran = []

    def work(spec):
        ran.append((spec.engine.name, spec.program))
        # Its account is used up now, so that the next item goes to the other engine's.
        accounts.save_usage(run.account.name, rate(used5=0.1, used7=0.95), NOW)
        accounts.save_usage("x1" if run.account.name == "w1" else "w1", rate(used5=0.1, used7=0.1), NOW)
        return done()

    reports(w1=0.9, x1=0.1)
    run = two_engines(tmp_path, monkeypatch, repo, home, [work] * 3, [{**ITEM, "handle": h} for h in ("one", "two", "three")])
    assert run._loop() == 0
    assert ran == [("codex", "/bin/codex"), ("claude", "/bin/claude"), ("codex", "/bin/codex")]


def test_an_item_triaged_on_claude_is_built_on_codex_in_a_new_session(tmp_path, monkeypatch, repo, home):
    """The case of the item: triage on Claude, low on Codex."""
    ran = []
    items = {"item": {**ITEM, "stage": "filed", "complexity": "unassigned"}}

    def triage(spec):
        ran.append((spec.engine.name, spec.route.model, spec.session_id, spec.resume))
        items["item"] = dict(ITEM)
        return done("COMMIT: item: triaged")

    def build(spec):
        ran.append((spec.engine.name, spec.route.model, spec.session_id, spec.resume))
        items["item"] = {**ITEM, "stage": "testing"}
        return done()

    reports(w1=0.1, x1=0.9)
    run = two_engines(tmp_path, monkeypatch, repo, home, [triage, build], triage=CLAUDE, low=CODEX)
    answer = run.read_tracker
    run.read_tracker = lambda *args: dict(items["item"]) if args[0] == "show" else answer(*args)
    run.read_next = lambda *args: dict(items["item"]) if items["item"]["stage"] != "testing" else {"signal": "Nothing to work."}
    assert run._loop() == 0, run.lines
    assert [r[:2] for r in ran] == [("claude", "opus"), ("codex", "gpt-x")]
    assert ran[0][2] != ran[1][2] and not ran[1][3]
    assert any("is at level low, which is for x1: its build is left to a new session" in line for line in run.lines)


def test_an_account_whose_program_is_missing_is_left_out_until_it_is_there(tmp_path, monkeypatch, repo, home):
    reports(w1=0.9, x1=0.1)
    run = two_engines(tmp_path, monkeypatch, repo, home)
    programs(monkeypatch, "codex")
    assert run.pick_for(ITEM) and (run.account.name, run.program) == ("w1", "/bin/claude")
    assert "x1" in run._unusable(run.machine.settings, ["w1", "x1"]) and run._only_one(run.machine.settings).name == "w1"
    programs(monkeypatch)
    assert run.pick_for(ITEM) and (run.account.name, run.program) == ("x1", "/bin/codex")


def test_a_program_gone_since_the_pick_leaves_the_run_on_its_account(tmp_path, monkeypatch, repo, home):
    reports(w1=0.9, x1=0.1)
    run = two_engines(tmp_path, monkeypatch, repo, home)
    programs(monkeypatch, "codex")
    run._unusable = lambda settings, names: {}
    assert run.pick_for(ITEM) is None
    assert (run.account.name, run.program) == ("w1", "/bin/claude")
    assert any("x1 cannot be used (codex not found); staying on w1" in line for line in run.lines)


def test_a_pick_onto_another_engine_writes_its_guide_again(tmp_path, monkeypatch, repo, home):
    run = two_engines(tmp_path, monkeypatch, repo, home)
    w1, x1 = run.machine.settings.accounts
    written = []
    run._write_system = lambda: written.append(run.engine.name)
    run.system_file.write_text("claude's")
    run._take_account(w1)
    assert written == []
    run._take_account(x1)
    run._take_account(w1)
    assert written == ["codex", "claude"]


# A build after a failed one

RETRY = [{"engine": "claude", "model": "opus"}]


def test_a_build_codex_has_had_its_go_at_is_retried_on_claude(tmp_path, monkeypatch, repo, home):
    reports(w1=0.9, x1=0.1)
    run = two_engines(tmp_path, monkeypatch, repo, home, low=CODEX, retry=RETRY)
    gone = []
    run.tried = lambda handle, model: gone.append(model) or len(gone) > 1
    assert run.pick_for(ITEM).route["model"] == "gpt-x" and run.account.name == "x1"
    plan = run.pick_for(ITEM)
    assert plan.route == {"model": "opus", "effort": config.DEFAULTS["escalation"]["effort"]} and run.account.name == "w1"
    assert gone == ["gpt-x", "gpt-x"] and any("gpt-x has had its go at item; this build is on opus" in line for line in run.lines)


@pytest.mark.parametrize("case", ["same", "absent", "blocked", "tags"])
def test_it_is_built_at_its_level_where_retry_gives_nothing_else(tmp_path, monkeypatch, repo, home, case):
    reports(w1=0.1, x1=0.1)
    rows = {"low": CODEX, "retry": {"same": CODEX, "absent": None}.get(case, RETRY)}
    run = two_engines(tmp_path, monkeypatch, repo, home, **rows)
    run.tried = lambda handle, model: True
    if case == "blocked":
        reports(w1=1.0)
    plan = run.pick_for({**ITEM, **({"takers": ["x1"], "suits": ["x1"]} if case == "tags" else {})})
    assert plan.route["model"] == "gpt-x" and run.account.name == "x1"


def test_a_row_of_the_loops_goes_over_its_workers(tmp_path, monkeypatch, repo, home):
    reports(w1=0.9, x1=0.1)
    run = two_engines(tmp_path, monkeypatch, repo, home, low=CODEX)
    run.machine.settings.loops = [run.loop]
    run.loop.settings["work"] = {"low": [{"accounts": ["w1"], "effort": "max"}]}
    assert run.pick_for(ITEM).route == {"model": "sonnet", "effort": "max"} and run.account.name == "w1"
    # Null for work it does not take.
    run.loop.settings["work"] = {"low": None}
    assert run._choices("low") == [] and run._rules(run.machine.settings)["w1"]["work"] == ["triage", "trivial", "medium", "high"]


# The loop's own sessions and calls

def test_a_merge_is_on_its_row_or_the_first_there_is(tmp_path, monkeypatch, repo, home):
    run = two_engines(tmp_path, monkeypatch, repo, home, merge=CODEX)
    assert run._begin_merge(ITEM)["model"] == "gpt-x" and run.account.name == "x1"
    work_ = run.machine.settings.workers[0].work
    del work_["merge"], work_["high"]
    work_["medium"] = [{"engine": "claude", "model": "haiku"}]
    assert run._begin_merge(ITEM)["model"] == "haiku" and run.account.name == "w1"


def test_a_call_of_the_loops_own_is_on_its_row_and_the_run_back_on_its_account(tmp_path, monkeypatch, repo, home):
    run = two_engines(tmp_path, monkeypatch, repo, home, voice=CODEX, file=None)
    run.settings["transcribe"] = {"engine": "whisper"}
    assert run.transcribing() and not run._files() and run._ready("voice")
    with run._on_row("voice") as route:
        assert (run.account.name, run.program, route["model"]) == ("x1", "/bin/codex", "gpt-x")
    assert (run.account.name, run.program) == ("w1", "/bin/claude")
    accounts.save_usage("x1", rate(used5=1.0), NOW - 60)
    assert not run._ready("voice") and not run._ready("voice")
    assert len([line for line in run.lines if "that work waits for one" in line]) == 1
    # A loop for its account's items alone leaves both to others.
    run.worker.assigned_only = True
    assert not run.transcribing() and not run._files()


# The worker a loop runs on

def test_a_run_is_refused_on_a_worker_that_is_not_there_or_has_no_account(home):
    s = settings_of(home, account("w1"), worker=worker(accounts=()))
    machine = config.Machine(s)
    with pytest.raises(loop.LoopError, match='No worker named "auto"'):
        loop.Run(machine, a_loop(), worker="auto")
    with pytest.raises(loop.LoopError, match="main has no accounts"):
        loop.Run(machine, a_loop())
