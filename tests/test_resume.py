"""A session cut off before its commit is taken up again as the next run starts (item smart-resume):
interrupted.json names it from just before it runs until its commit; a start that finds it carries
the same session on when claude saved it, or begins one afresh on its item when it did not, and
commits what the cut-off session changed as the session's own. Driven on a bare Run whose sessions
and tracker calls are stubbed, in real git repositories, as test_leftfiles and test_voice_limit
drive theirs."""
import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import choose, colours, commits, config, engine, loop, session, unfinished

from fake_accounts import account, put_on, settings_of
from test_commits import git, make_repo

ROUTE = {"model": "opus", "effort": "medium"}


class Clock:
    def now(self) -> float:
        return 1_800_000_000.0

    def sleep(self, seconds: float) -> None:
        pass


def done(text: str = "COMMIT: item: did it") -> session.SessionResult:
    return session.SessionResult(final={"is_error": False, "result": text, "subtype": "success"}, rate={"status": "allowed"})


def failed() -> session.SessionResult:
    return session.SessionResult(final={"is_error": True, "result": "it broke", "subtype": "error_during_execution"})


class Cut(Exception):
    """The loop's process ending under a session: nothing after it runs."""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path / "repo", {"README.md": "readme\n", "owner.txt": "owner\n", "code.py": "x = 1\n"})


def bare_run(tmp_path: Path, monkeypatch, repo: Path, sessions, items: dict, transcripts=(), **settings) -> loop.Run:
    """A Run with what `_loop` reads, its outside world stubbed: `sessions` are what each session
    does in turn - a callable given its spec, returning its result or raising Cut - and `items` the
    items as `tracker.py show --json` gives them. Each session's spec is kept in `run.specs`, and
    each tracker call in `run.calls`."""
    # One for all the runs of a test, whose loops are of one machine.
    if "AGENTLOOP_HOME" not in os.environ:
        monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(commits, "lock_file", lambda: tmp_path / "state" / "commit.lock")
    run = object.__new__(loop.Run)
    folder = tmp_path / "loop"
    folder.mkdir()
    run.project = "proj"
    run.loop = SimpleNamespace(name="l")
    run.repos = [repo]
    run.workdir = repo
    run.loop_dir = folder
    run.log_dir = tmp_path / "logs"
    run.attempts = run.log_dir / "attempts.jsonl"
    for name, path in (("stop_file", "stop"), ("kill_file", "kill"), ("state_file", "running.json"),
                       ("status_file", "status.json"), ("left_file", "left.json"), ("claims_file", "claims.json"),
                       ("system_file", "system.md"), ("session_settings", "session-settings.json")):
        setattr(run, name, folder / path)
    run.interrupted_file = loop.interrupted_path(folder)
    run.settings = {**config.DEFAULTS, **settings}
    run.clock = Clock()
    run.lines = []
    run.out = run.lines.append
    run.paint = colours.plain
    run.status = {}
    run.tracker = "proj.os"
    run.tracker_env = {}
    run.overseer = None
    run.project_env = None
    run.program = "claude"
    put_on(run, monkeypatch, settings_of(tmp_path, account("acct")), {k: v for k, v in settings.items() if k in ("routes", "escalation")})
    run.on_start = None
    run.lock = None
    run.iteration = 0
    run.started_at = "20261128-000000"
    run.run_cost = 0.0
    run.last_rate = None
    run.killed = False
    run.limit_stopped = False
    run.ended_by = None
    run.moving_to = None
    run.seen = {}
    run.session_spent = {}
    run.session_context = 0
    run.suggested = None
    run.went_on_from = None
    run.commits = []
    run.phase = loop.Phase()
    run.variables = {}
    run.scratch = None
    run.last_shown = None
    run.resuming = None
    run.claimed = set()
    run.kept = set()
    run.requests_claimed = set()
    run.inbox_failed, run.inbox_left, run.unheard_failed = {}, set(), {}
    run.conflict = run.combined = None
    run.found = False
    run.tracker_said = ""
    run.overrides = {}
    run.taken = None
    run.refused = ""
    run.told_untouched = set()
    run.setup_only = False
    run.specs = []
    run.calls = []
    run.order = []
    run.others = set()
    sessions = list(sessions)
    transcripts = set(transcripts)

    def run_session(spec, on_event=None, on_start=None):
        run.specs.append(spec)
        return sessions.pop(0)(spec)

    def read_tracker(*args):
        run.calls.append(args)
        if args[0] == "show":
            return dict(items[args[1]]) if args[1] in items else None
        if args[0] == "next":
            return {"signal": "Nothing to work."}
        return None

    def tracker(*args):
        run.calls.append(args)
        if args[0] == "finish":
            run.order.append("finish")
        return subprocess.CompletedProcess(args, 0, b"", b"")

    def claim(handle, worker=None, hold_only=False, again=False):
        if handle in run.others:
            run.refused = ""
            return False
        run.claimed.add(handle)
        return True

    monkeypatch.setattr(session, "run_session", run_session)
    monkeypatch.setattr(session, "session_variables", lambda **k: {"AGENT_SCRATCH": str(k["scratch"])})
    monkeypatch.setattr(engine.CLAUDE, "find_transcript", lambda sid, claude=None: Path(sid) if sid in transcripts else None)
    monkeypatch.setattr(session, "clear_session", lambda *a, **k: None)
    run.read_tracker = read_tracker
    run.read_next = lambda *args: read_tracker("next", *args)
    run._tracker = tracker
    run.claim = claim
    run.release = lambda handle: run.claimed.discard(handle)
    run.item_context = lambda item: "\n\n(the item)\n\n"
    run.beside = lambda: []
    run.hear = lambda answer, *args: answer
    run._clear_seat = lambda: None
    run._definition = lambda read: None
    run._brew = lambda: None
    run._setup = lambda: None
    run._pause = lambda between=True: None
    run._auto_start = lambda: False
    hold = run._left_hold
    run._left_hold = lambda: run.order.append("left") or hold()
    return run


def record(run: loop.Run) -> dict | None:
    return json.loads(run.interrupted_file.read_text(encoding="utf-8")) if run.interrupted_file.exists() else None


def attempts(run: loop.Run) -> list[dict]:
    if not run.attempts.exists():
        return []
    return [json.loads(line) for line in run.attempts.read_text(encoding="utf-8").splitlines()]


def cut_off(tmp_path, monkeypatch, repo, item: dict, transcripts=()):
    """A first run whose session on `item` edits code.py and makes new.py, then is cut off; the
    owner had owner.txt changed before it. Returns the run's record and the session's id."""
    (repo / "owner.txt").write_text("the owner's work\n")

    def work(spec):
        (repo / "code.py").write_text("x = 2\n")
        (repo / "new.py").write_text("y = 1\n")
        raise Cut

    run = bare_run(tmp_path / "first", monkeypatch, repo, [work], {item["handle"]: item}, transcripts=transcripts)
    with pytest.raises(Cut):
        run.read_next = lambda *args: {"handle": item["handle"], "title": "T", **item}
        run._loop()
    return record(run), run.specs[0].session_id


@pytest.fixture(autouse=True)
def _folders(tmp_path):
    for name in ("first", "second", "third"):
        (tmp_path / name).mkdir()


def again(tmp_path, monkeypatch, repo, kept: dict, sessions, items, transcripts=(), start="second", **settings) -> loop.Run:
    """The next start of the loop, with the record the cut-off run left."""
    run = bare_run(tmp_path / start, monkeypatch, repo, sessions, items, transcripts=transcripts, **settings)
    loop.write_json(run.interrupted_file, kept)
    return run


# The record

def test_the_record_is_kept_while_the_session_runs_and_gone_after_its_commit(tmp_path, monkeypatch, repo):
    seen = []

    def work(spec):
        seen.append(record(run))
        (repo / "new.py").write_text("y = 1\n")
        return done()

    item = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}
    run = bare_run(tmp_path / "first", monkeypatch, repo, [work], {"item": dict(item, stage="testing")})
    picks = [item]
    run.read_next = lambda *args: dict(picks.pop(0)) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert seen[0]["item"] == "item" and seen[0]["kind"] == "build" and seen[0]["route"]["model"] == run.settings["routes"]["low"]["model"]
    assert seen[0]["session"] == run.specs[0].session_id and seen[0]["resumes"] == 0
    assert record(run) is None
    assert "new.py" in git(repo, "show", "--name-only", "--format=", "HEAD")


def test_a_cut_off_session_leaves_its_record(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    assert kept["session"] == sid and kept["stage"] == "ready" and "ended" not in kept
    assert kept["before"] == {str(repo): {"owner.txt": commits.changed(repo)["owner.txt"]}}


def test_a_failed_session_keeps_its_record_marked(tmp_path, monkeypatch, repo):
    def work(spec):
        (repo / "new.py").write_text("y = 1\n")
        return failed()

    run = bare_run(tmp_path / "first", monkeypatch, repo, [work], {"item": {"handle": "item", "stage": "ready"}})
    run.read_next = lambda *args: {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}
    assert run._loop() == 1
    assert record(run)["ended"] == "failed"
    assert [a["to"] for a in attempts(run)] == ["failed"]


# Taken up again

def test_a_saved_session_is_carried_on_and_its_changes_committed_as_its_own(tmp_path, monkeypatch, repo):
    item = {"handle": "item", "stage": "ready", "complexity": "low"}
    kept, sid = cut_off(tmp_path, monkeypatch, repo, item, transcripts={"never"})

    def finish(spec):
        (repo / "code.py").write_text("x = 3\n")
        return done()

    items = {"item": {"handle": "item", "stage": "testing", "complexity": "low", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [finish], items, transcripts={sid})
    assert run._loop() == 0
    spec = run.specs[0]
    assert spec.session_id == sid and spec.resume
    assert "cut off" in spec.prompt and "repo/code.py" in spec.prompt and "repo/new.py" in spec.prompt
    assert "AUTOTASK.md's rule to leave uncommitted changes alone does not hold" in spec.prompt
    assert "COMMIT: item:" in spec.prompt
    committed = git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == ["code.py", "new.py"]
    # The owner's file, changed before the cut-off session, is still theirs.
    assert " M owner.txt" in git(repo, "status", "--porcelain")
    assert record(run) is None
    # Taken up before files left too long hold the loop, and before items at testing are finished.
    assert run.order[0] == "finish" and "left" not in run.order[:1]
    assert [(a["to"], a["session"]) for a in attempts(run)] == [("interrupted", sid), ("testing", sid)]


def test_a_carried_on_session_is_told_where_the_tools_of_this_build_are(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "testing", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], items, transcripts={sid})
    # The app was updated in between: the system prompt the session keeps names the old build's.
    monkeypatch.setattr(loop.tools, "path", lambda name: tmp_path / "newer" / "tools" / name)
    assert run._loop() == 0
    assert f"{(tmp_path / 'newer' / 'tools').as_posix()}/tracker.py" in run.specs[0].prompt


def test_the_item_it_left_at_testing_is_not_finished_before_it_is_taken_up(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "testing", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], items, transcripts={sid})
    tracker = run._tracker
    finished_after = []

    def watched(*args):
        if args[0] == "finish":
            finished_after.append(len(run.specs))
        return tracker(*args)

    run._tracker = watched
    assert run._loop() == 0
    # Only by the resumed session, as any session finishes the item it left at testing.
    assert finished_after and finished_after[0] == 1


def test_an_unsaved_session_is_begun_again_as_the_queue_would_plan_it(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "filed"})
    items = {"item": {"handle": "item", "stage": "filed", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], items)
    assert run._loop() == 0
    spec = run.specs[0]
    assert spec.session_id != sid and not spec.resume
    assert "Triage it" in spec.prompt and "this is a new session in its place" in spec.prompt
    assert spec.prompt.index("repo/new.py") < spec.prompt.index("Uncommitted changes as the session begins")
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == ["code.py", "new.py"]
    assert record(run) is None


def test_an_unsaved_session_on_an_item_held_for_a_person_is_given_up(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "filed"})
    items = {"item": {"handle": "item", "stage": "planning", "flags": "asked", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [], items)
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None
    # Its changes are on a branch, for the session that takes it once the question is answered,
    # and nothing is said after the question, whose answer by a click must be to the last comment.
    assert not [c for c in run.calls if c[0] == "note"] and any("flagged asked" in line for line in run.lines)
    assert git(repo, "status", "--porcelain") == " M owner.txt\n"
    handed = unfinished.find("proj", "item")
    assert handed["repos"][0]["files"] == ["code.py", "new.py"] and git(repo, "show", f"{handed['repos'][0]['branch']}:new.py") == "y = 1\n"


def test_a_closed_item_is_given_up_without_a_note(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "finished", "closed": True}}
    run = again(tmp_path, monkeypatch, repo, kept, [], items, transcripts={sid})
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None
    assert not [c for c in run.calls if c[0] == "note"]
    assert any("is not taken up: it is closed" in line for line in run.lines)


def test_one_another_loop_has_is_given_up(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "ready", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [], items, transcripts={sid})
    run.others.add("item")
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None
    assert any("another loop is working on it" in line and "not taken up" in line for line in run.lines)


def test_it_is_taken_up_no_more_than_resume_up_to_times(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "ready", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: failed()], items, transcripts={sid}, resumeUpTo=1)
    assert run._loop() == 1
    assert record(run)["resumes"] == 1 and record(run)["ended"] == "failed"
    assert [a["to"] for a in attempts(run)] == ["interrupted", "failed"]
    # The next start: once is all it gets.
    run = again(tmp_path, monkeypatch, repo, record(run), [], items, transcripts={sid}, start="third", resumeUpTo=1)
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None
    assert any("taken up 1 time already" in line for line in run.lines)
    # The failed session had its line already: no second `interrupted` for it.
    assert attempts(run) == []


def test_none_is_taken_up_with_resume_up_to_zero(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "ready", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, kept, [], items, transcripts={sid}, resumeUpTo=0)
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None


# A new session asked for in its place (item start-afresh)

@pytest.mark.parametrize("resumes, up_to", [(0, 2), (2, 2), (0, 0)])
def test_a_marked_one_is_begun_afresh_though_it_was_saved(tmp_path, monkeypatch, repo, resumes, up_to):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}}
    seen = []

    def work(spec):
        seen.append(record(run))
        return done()

    run = again(tmp_path, monkeypatch, repo, dict(kept, resumes=resumes, fresh=True), [work], items, transcripts={sid}, resumeUpTo=up_to)
    assert run._loop() == 0
    spec = run.specs[0]
    assert spec.session_id != sid and not spec.resume
    assert "The owner asked for a new session in its place" in spec.prompt and "never saved" not in spec.prompt
    assert "repo/new.py" in spec.prompt and "Build it as its plan says" in spec.prompt
    # The new session's own record is unmarked: cut off in its turn, it is carried on.
    assert seen[0]["session"] == spec.session_id and "fresh" not in seen[0] and seen[0]["resumes"] == 1
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == ["code.py", "new.py"]
    assert " M owner.txt" in git(repo, "status", "--porcelain")
    assert record(run) is None


def test_a_marked_one_stays_marked_until_the_new_session_begins(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, dict(kept, fresh=True), [], items, transcripts={sid})
    taken = run.take_interrupted()
    assert taken.fresh and not taken.resume and record(run)["fresh"] is True


def test_a_marked_one_on_an_item_held_for_a_person_is_given_up(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    items = {"item": {"handle": "item", "stage": "planning", "flags": "manual", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, dict(kept, fresh=True), [], items, transcripts={sid})
    assert run._loop() == 0
    assert run.specs == [] and record(run) is None
    note = next(c for c in run.calls if c[0] == "note")
    text = Path(note[2][1:]).read_text(encoding="utf-8")
    assert "a new session was asked for in its place" in text and "never saved" not in text


@pytest.mark.parametrize("fresh, named", [(True, "accountName"), (False, "accountName"), (False, "worker")])
def test_it_goes_back_to_the_account_only_to_carry_the_session_on(tmp_path, monkeypatch, repo, fresh, named):
    """A record of a build from before accounts were apart names the account as its worker."""
    kept, sid = cut_off(tmp_path, monkeypatch, repo, {"handle": "item", "stage": "ready", "complexity": "low"})
    kept.pop("accountName")
    items = {"item": {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, {**kept, named: "other", **({"fresh": True} if fresh else {})}, [], items, transcripts={sid})
    put_on(run, monkeypatch, settings_of(tmp_path, account("acct"), account("other")))
    # A pick would take the other loop's tracker into account, and go to acct.
    choose.note("beta", "proj", run.tracker, "other", busy=True, now=run.clock.now())
    run._alive_other = lambda name, entry: True
    assert run.take_interrupted().resume is not fresh
    assert run.account.name == ("acct" if fresh else "other")


def test_a_record_that_cannot_be_read_is_let_go_of(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "second", monkeypatch, repo, [], {})
    run.interrupted_file.write_text("{not json", encoding="utf-8")
    assert run._loop() == 0
    assert not run.interrupted_file.exists() and run.specs == []


def test_since_names_the_sessions_files_and_the_owners_it_changed(tmp_path, repo):
    lock = tmp_path / "state" / "commit.lock"
    (repo / "owner.txt").write_text("the owner's\n")
    (repo / "code.py").write_text("the owner's too\n")
    before = commits.snapshot([repo], lock=lock)
    (repo / "code.py").write_text("and the agent's\n")
    (repo / "new.py").write_text("y\n")
    assert commits.since(before, [repo], lock=lock) == {"repo": {"mine": ["new.py"], "mixed": ["code.py"]}}
    assert commits.snapshot_from(json.loads(json.dumps(commits.snapshot_record(before)))) == before
    with pytest.raises(ValueError):
        commits.snapshot_from({"repo": "not files"})


def test_a_brewfile_a_given_up_session_left_is_committed_by_the_next(tmp_path, monkeypatch, repo):
    # Item ryvw: the cut-off session added a tool and was given up; every later session's own
    # tools went uncommitted with it, and the loop held for the file.
    (repo / "owner.txt").write_text("the owner's work\n")

    def adds_a_tool(spec):
        (repo / "Brewfile").write_text('brew "pytest"\n')
        raise Cut

    item = {"handle": "item", "stage": "ready", "complexity": "low"}
    first = bare_run(tmp_path / "first", monkeypatch, repo, [adds_a_tool], {"item": item})
    first.read_next = lambda *args: {"handle": "item", "title": "T", **item}
    with pytest.raises(Cut):
        first._loop()
    kept, sid = record(first), first.specs[0].session_id
    assert "Brewfile" not in kept["before"][str(repo)]
    # Given up: taken up once already.
    items = {"item": {"handle": "item", "stage": "ready", "title": "T"}}
    run = again(tmp_path, monkeypatch, repo, dict(kept, resumes=1), [], items, transcripts={sid}, resumeUpTo=1)
    assert run._loop() == 0
    assert any("not taken up" in line and "repo/Brewfile" in line for line in run.lines)
    # Put on a branch with the rest; one left changed in the clone some other way is still the loop's.
    assert "Brewfile" not in git(repo, "status", "--porcelain")
    (repo / "Brewfile").write_text('brew "pytest"\n')

    # Each later session adds a tool of its own: each is committed, and nothing is left or held.
    for n, tool in enumerate(("actionlint", "jq")):
        def adds_another(spec, tool=tool):
            path = repo / "Brewfile"
            path.write_text(path.read_text() + f'brew "{tool}"\n')
            (repo / f"other{n}.py").write_text("z = 1\n")
            return done()

        other = {"handle": f"other{n}", "stage": "ready", "complexity": "low", "title": "T"}
        start = tmp_path / f"later{n}"
        start.mkdir()
        run = bare_run(start, monkeypatch, repo, [adds_another], {other["handle"]: dict(other, stage="testing")}, leftSessions=1)
        picks = [other]
        run.read_next = lambda *args: dict(picks.pop(0)) if picks else {"signal": "Nothing to work."}
        assert run._loop() == 0
        assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == ["Brewfile", f"other{n}.py"]
        assert not run.left_file.exists() and run.clock.now() and not any("Left uncommitted" in line for line in run.lines)
    assert git(repo, "show", "HEAD:Brewfile") == 'brew "pytest"\nbrew "actionlint"\nbrew "jq"\n'
    assert " M owner.txt" in git(repo, "status", "--porcelain")


@pytest.mark.parametrize("complexity, said", [("high", "its complexity, high, was set already and stays"),
                                               ("unassigned", "move it to ready with its complexity,"),
                                               (None, "move it to ready with its complexity,")])
def test_a_triage_is_told_to_keep_a_complexity_set_already(tmp_path, monkeypatch, repo, complexity, said):
    # Item cmap: a complexity the item came with stays, and the triage is told so.
    item = {"handle": "item", "stage": "filed", "title": "T"}
    if complexity:
        item["complexity"] = complexity
    run = bare_run(tmp_path, monkeypatch, repo, [], {"item": item})
    assert said in run.prompt("triage", item, None)
