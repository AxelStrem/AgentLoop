"""The session that split its item is carried on once the item's parts are done (item split-resume):
what a session leaves that is kept, when the loop goes on with it and when it begins a new one, and
that everything kept is cleared in the end. Driven on the bare Run of test_resume with transcripts
that are files, its items what the stubbed tracker says; once on a tracker served by
overseer-server; and once on the fake Codex."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from agentloop import accounts, config, engine, loop, session

from fake_accounts import account, put_on, settings_of
from test_choose import NOW, auto_run, home, rate  # noqa: F401 - home is a fixture
from test_codex import FAKE, plays
from test_quick_add import served, tool  # noqa: F401 - served is a fixture
from test_resume import Cut, attempts, bare_run, done, record, repo  # noqa: F401 - repo is a fixture

CLEAR = session.clear_session
ITEM = {"handle": "alpha", "title": "T", "stage": "ready", "complexity": "low"}
WAITS = {**ITEM, "waiting": ["one"], "related": [{"relation": "part", "handle": "one"}], "work": []}
SPLIT = {"kind": "split"}


class World:
    """The tracker and the engine's saved sessions, which outlive the runs of a loop."""

    def __init__(self, tmp_path, monkeypatch, repo):
        self.tmp, self.monkeypatch, self.repo = tmp_path, monkeypatch, repo
        self.items = {"alpha": dict(ITEM)}
        self.saved = tmp_path / "saved"
        self.runs = 0

    def transcript(self, name: str, account: str | None = None) -> Path:
        return self.saved / (Path(account).name if account else "default") / f"{name}.jsonl"

    def transcripts(self) -> list[str]:
        return sorted(path.stem for path in self.saved.glob("*/*.jsonl"))

    def stub(self, run: loop.Run) -> loop.Run:
        """The run with sessions that are saved, and really cleared."""
        inner = session.run_session

        def run_session(spec, on_event=None, on_start=None):
            path = self.transcript(spec.session_id, run.account.claude)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("saved")
            return inner(spec, on_event, on_start)

        def find(name, account=None):
            path = self.transcript(name, account)
            return path if path.is_file() else None

        self.monkeypatch.setattr(session, "run_session", run_session)
        self.monkeypatch.setattr(session, "clear_session", CLEAR)
        self.monkeypatch.setattr(engine.CLAUDE, "find_transcript", find)
        self.monkeypatch.setattr(engine.CLAUDE, "remove_transcript", lambda name, account=None: self.transcript(name, account).unlink(missing_ok=True))
        return run

    def run(self, sessions, picks, **settings) -> loop.Run:
        """The next start of the loop: its picks are handles, each read from the items as it is made."""
        self.runs += 1
        # One folder for every run of the loop, as it has.
        base = self.tmp / f"run{self.runs}"
        base.mkdir()
        run = bare_run(base, self.monkeypatch, self.repo, sessions, self.items, **settings)
        run.loop_dir = self.tmp / "theloop"
        run.interrupted_file = loop.interrupted_path(run.loop_dir)
        queue = list(picks)
        run.read_next = lambda *args: dict(self.items[queue.pop(0)]) if queue else {"signal": "Nothing to work."}
        return self.stub(run)

    # What sessions do

    def splits(self, spec, context: int = 50_000, **left):
        (Path(spec.variables["AGENT_SCRATCH"]) / "notes.md").write_text("what I read")
        self.items["alpha"] = {**WAITS, **left}
        r = done("COMMIT: alpha: split")
        r.context, r.spent = context, session.Spent(cost=1.0, output=100)
        return r

    def parts_done(self, **changed) -> None:
        self.items["alpha"] = {**ITEM, "waiting": [], "related": WAITS["related"], "work": [SPLIT], **changed}

    def builds(self, spec):
        self.items["alpha"] = {**ITEM, "stage": "testing"}
        r = done("COMMIT: alpha: built")
        r.context, r.spent = 60_000, session.Spent(cost=1.5, output=150)
        return r

    def part(self, spec):
        """A session on another item, during which the parts are finished."""
        self.items["one"] = {"handle": "one", "title": "P", "stage": "testing", "complexity": "low"}
        self.parts_done()
        return done("COMMIT: one: built")


@pytest.fixture
def world(tmp_path, monkeypatch, repo) -> World:
    given = World(tmp_path, monkeypatch, repo)
    given.items["one"] = {"handle": "one", "title": "P", "stage": "ready", "complexity": "low"}
    return given


def kept(run: loop.Run) -> dict:
    return run._kept_sessions()


def scratches(run: loop.Run) -> list[str]:
    home = run.loop_dir / "scratch"
    return sorted(p.name for p in home.iterdir()) if home.is_dir() else []


def all_clear(world: World, run: loop.Run) -> bool:
    return not world.transcripts() and not scratches(run) and not loop.kept_sessions_path(run.loop_dir).exists()


# Carried on

def test_the_session_that_split_an_item_is_carried_on_in_the_same_run(world):
    seen = []

    def builds(spec):
        seen.append((Path(spec.variables["AGENT_SCRATCH"]) / "notes.md").read_text())
        seen.append((record(run)["session"], kept(run)))
        return world.builds(spec)

    run = world.run([world.splits, world.part, builds], ["alpha", "one", "alpha"])
    assert run._loop() == 0, run.lines
    first, part, again = run.specs
    assert again.resume and again.session_id == first.session_id != part.session_id
    # Its scratch folder is as it left it, and it is the session at work: cut off, it is one like any other.
    assert seen == ["what I read", (first.session_id, {})]
    assert "You split alpha into parts in this session" in again.prompt and "tracker.py show alpha" in again.prompt
    assert "Build it as its plan says" in again.prompt and "was cut off" not in again.prompt
    assert [(a["handle"], a["kind"], a["cost"]) for a in attempts(run)] == [("alpha", "split", 1), ("one", "build", 0), ("alpha", "build", 0.5)]
    assert all_clear(world, run)


def test_it_is_carried_on_by_a_later_run(world):
    first = world.run([world.splits], ["alpha"])
    assert first._loop() == 0
    sid = first.specs[0].session_id
    assert world.transcripts() == scratches(first) == [sid] and kept(first)["alpha"]["context"] == 50_000
    world.parts_done(stage="planning")
    triaged = lambda spec: world.items.update(alpha={**ITEM, "stage": "testing"}) or done()  # noqa: E731
    run = world.run([triaged], ["alpha"], routes={**config.DEFAULTS["routes"], "triage": {"model": "sonnet", "effort": "max"}})
    assert run._loop() == 0, run.lines
    (spec,) = run.specs
    # At the stage the item is at now, and at the higher effort of the two.
    assert spec.resume and spec.session_id == sid and "Triage it" in spec.prompt and spec.route.effort == "max"
    assert all_clear(world, run)


def test_what_it_used_before_is_not_counted_again_by_a_later_run(world):
    world.run([world.splits], ["alpha"])._loop()
    world.parts_done()
    run = world.run([world.builds], ["alpha"])
    assert run._loop() == 0
    assert run.run_cost == 0.5


def test_one_cut_off_after_it_was_carried_on_is_taken_up_as_any_other(world):
    world.run([world.splits], ["alpha"])._loop()
    world.parts_done()

    def cut(spec):
        raise Cut

    run = world.run([cut], ["alpha"])
    with pytest.raises(Cut):
        run._loop()
    sid = run.specs[0].session_id
    assert record(run)["session"] == sid and not kept(run) and world.transcripts() == [sid]
    run = world.run([world.builds], [])
    assert run._loop() == 0
    assert run.specs[0].resume and run.specs[0].session_id == sid and "was cut off before it ended" in run.specs[0].prompt
    assert all_clear(world, run)


def test_a_session_kept_for_two_items_is_cleared_after_the_second(world):
    world.items["beta"] = dict(ITEM, handle="beta")
    def first(spec):
        world.splits(spec)
        return done("COMMIT: alpha: split\nNEXT: beta")

    def second(spec):
        world.items["beta"] = {**WAITS, "handle": "beta"}
        r = done("COMMIT: beta: split")
        r.context = 70_000
        return r

    run = world.run([first, second], [])
    run._over = run._refused = lambda: None
    answers = [dict(ITEM), {**ITEM, "handle": "beta", "preferred": True}]
    run.read_next = lambda *args: answers.pop(0) if answers else {"signal": "Nothing to work."}
    assert run._loop() == 0, run.lines
    sid = run.specs[0].session_id
    # Its context is what it had grown to by its end, for both.
    assert {h: (r["session"], r["context"]) for h, r in kept(run).items()} == {"alpha": (sid, 70_000), "beta": (sid, 70_000)}

    world.parts_done()
    run = world.run([world.builds], ["alpha"])
    assert run._loop() == 0
    assert run.specs[0].session_id == sid and list(kept(run)) == ["beta"]
    assert world.transcripts() == scratches(run) == [sid]

    world.items["beta"] = {**ITEM, "handle": "beta", "work": [SPLIT]}
    beta = lambda spec: world.items.update(beta={**ITEM, "handle": "beta", "stage": "testing"}) or done()  # noqa: E731
    run = world.run([beta], ["beta"])
    assert run._loop() == 0
    assert run.specs[0].session_id == sid and all_clear(world, run)


# A new session instead

@pytest.mark.parametrize("change, why", [
    ("account", "it ran on acct, which is not one of main's accounts now"),
    ("transcript", "claude has no transcript of it any more"),
    ("context", "its context is 130k tokens"),
    ("model", "the item is for opus high, and it was on sonnet high"),
])
def test_a_new_session_is_begun_where_it_cannot_be_carried_on(world, change, why):
    world.run([lambda spec: world.splits(spec, context=130_000 if change == "context" else 50_000)], ["alpha"])._loop()
    (sid,) = world.transcripts()
    world.parts_done(**({"complexity": "high"} if change == "model" else {}))
    if change == "transcript":
        world.transcript(sid).unlink()
    run = world.run([world.builds], ["alpha"])
    if change == "account":
        put_on(run, world.monkeypatch, settings_of(world.tmp, account("other")))
    assert run._loop() == 0, run.lines
    (spec,) = run.specs
    assert not spec.resume and spec.session_id != sid and "You split" not in spec.prompt
    assert any(f"is not carried on, as {why}; a new session" in line for line in run.lines), run.lines
    assert all_clear(world, run)


@pytest.mark.parametrize("changed, why", [
    ({"closed": True}, "the item is closed"),
    ({"stage": "testing"}, "the item is at testing"),
    ({"working": "true", "loop": "another"}, "another loop is working on the item"),
    ({"work": [SPLIT, {"kind": "voice"}, {"kind": "triage"}]}, "another session has worked on the item since"),
])
def test_one_whose_item_went_elsewhere_is_cleared(world, changed, why):
    world.run([world.splits], ["alpha"])._loop()
    # As long as it waits - and a voice message was heard, which is no session on it - it is kept.
    world.items["alpha"] = {**WAITS, "work": [SPLIT, {"kind": "voice"}]}
    run = world.run([], [])
    assert run._loop() == 0 and list(kept(run)) == ["alpha"]
    world.parts_done(**changed)
    run = world.run([], [])
    assert run._loop() == 0
    assert any(line.endswith(f"is let go of: {why}.") for line in run.lines), run.lines
    assert all_clear(world, run)


def test_one_too_old_is_cleared_and_no_scratch_folder_before_it(world):
    first = world.run([world.splits], ["alpha"])
    first._loop()
    days = lambda n: type("Later", (), {"now": lambda self: 1_800_000_000.0 + n * 86400, "sleep": lambda self, s: None})()  # noqa: E731
    for after, left in ((loop.SCRATCH_DAYS - 1, ["alpha"]), (loop.SCRATCH_DAYS + 1, [])):
        run = world.run([], [])
        run.clock = days(after)
        run._clear_scratch()
        assert len(scratches(run)) == 1
        assert run._loop() == 0
        assert list(kept(run)) == left
    assert all_clear(world, run)


def test_a_session_is_not_kept_for_an_item_at_parts_or_free(world):
    for left in ({"stage": "parts"}, {"waiting": []}, {"waiting": ["x"]}):
        world.items["alpha"] = dict(ITEM)
        run = world.run([lambda spec: world.splits(spec, **left)], ["alpha"])
        assert run._loop() == 0
        assert all_clear(world, run)


@pytest.mark.parametrize("written", ["not JSON", "[]", '{"alpha": {"session": "s"}}', '{"alpha": 3}'])
def test_a_record_that_does_not_say_enough_is_no_record(world, written):
    run = world.run([world.builds], ["alpha"])
    loop.kept_sessions_path(run.loop_dir).parent.mkdir(parents=True, exist_ok=True)
    loop.kept_sessions_path(run.loop_dir).write_text(written)
    assert run._loop() == 0
    assert not run.specs[0].resume


# With several accounts

@pytest.mark.parametrize("case", ["free", "blocked", "barred", "model"])
def test_a_loop_goes_back_to_its_account_if_it_may(world, home, case):  # noqa: F811
    accounts.save_usage("w1", rate(used5=0.1, used7=0.1), NOW - 60)
    accounts.save_usage("w2", rate(used5=1.0 if case == "blocked" else 0.1, used7=0.9), NOW - 60)
    world.parts_done(**({"complexity": "high"} if case == "model" else {}))
    pick = {**world.items["alpha"], **({"takers": ["w1"]} if case == "barred" else {})}
    (world.tmp / "run").mkdir(exist_ok=True)
    run = world.stub(auto_run(world.tmp, world.monkeypatch, world.repo, home, [world.builds], [pick]))
    # Its tracker says the item as it is, not as auto_run has it.
    run.read_tracker = lambda *args: dict(world.items["alpha"]) if args[0] == "show" else None
    account = str(home / "c2")
    world.transcript("s1", account).parent.mkdir(parents=True)
    world.transcript("s1", account).write_text("saved")
    loop.write_json(loop.kept_sessions_path(run.loop_dir), {"alpha": {
        "session": "s1", "worker" if case == "free" else "accountName": "w2", "engine": "claude", "account": account, "route": {"model": "sonnet", "effort": "high"},
        "scratch": str(run.loop_dir / "scratch" / "s1"), "context": 1000, "at": NOW, "sessions": 1, "spent": None}})
    assert run._loop() == 0, run.lines
    (spec,) = run.specs
    if case == "free":
        assert spec.resume and spec.session_id == "s1" and run.accounts_used == [account]
    else:
        assert not spec.resume and run.accounts_used == [str(home / "c1")]
    # On the account it ran on, whichever the loop is on.
    assert all_clear(world, run)


# On a server, and on Codex

def test_on_a_served_tracker(tmp_path, monkeypatch, repo, served):  # noqa: F811
    def said(*args):
        ended = tool(served, *args)
        assert ended.returncode == 0, ended.stderr
        return ended.stdout

    said("move", "alpha", "ready", "--complexity", "low", "--note", "The plan.")

    def splits(spec):
        said("file", "one", "Part one", "--parent", "alpha", "--complexity", "trivial", "--note", "Its plan.")
        said("move", "alpha", "ready", "--note", "Putting <#one> to use is left.")
        return done("COMMIT: alpha: split")

    def builds(handle):
        return lambda spec: said("move", handle, "testing", "--note", "Built.") and done(f"COMMIT: {handle}: built")

    world = World(tmp_path, monkeypatch, repo)
    run = world.run([splits, builds("one"), builds("alpha")], [])

    def tracker(*args):
        ended = tool(served, *args)
        return subprocess.CompletedProcess(args, ended.returncode, ended.stdout.encode(), ended.stderr.encode())

    run._tracker = tracker
    run.read_tracker = lambda *args: loop.Run.read_tracker(run, *args)
    run.read_next = lambda *args: run.read_tracker("next", *args)
    assert run._loop() == 0, run.lines
    first, part, again = run.specs
    assert again.resume and again.session_id == first.session_id and not part.resume
    assert [(a["handle"], a["kind"]) for a in attempts(run)] == [("alpha", "split"), ("one", "build"), ("alpha", "build")]
    assert all_clear(world, run)


def test_a_codex_session_is_carried_on_under_its_own_name(tmp_path, monkeypatch, repo):
    real = session.run_session
    clear, find = session.clear_session, engine.CODEX.find_transcript
    codex_home = tmp_path / "codex home"
    codex_home.mkdir()
    script = plays(tmp_path, monkeypatch, [["say", "COMMIT: alpha: split"]], [["say", "COMMIT: alpha: built"]])
    command_line = engine.Codex.command_line
    monkeypatch.setattr(engine.Codex, "command_line", lambda self, spec: [sys.executable, str(FAKE), *command_line(self, spec)[1:]])
    world = World(tmp_path, monkeypatch, repo)

    def start(after: dict) -> loop.Run:
        run = world.run([], ["alpha"])
        put_on(run, monkeypatch, settings_of(tmp_path, account("cx", engine="codex", codex=str(codex_home))))
        run.system_file.parent.mkdir(parents=True, exist_ok=True)
        run.system_file.write_text("The guide.")
        run.loop_dir.mkdir(exist_ok=True)

        def run_session(spec, on_event=None, on_start=None):
            r = real(spec, on_event, on_start)
            world.items["alpha"] = after
            return r

        monkeypatch.setattr(session, "run_session", run_session)
        monkeypatch.setattr(session, "clear_session", clear)
        monkeypatch.setattr(session, "session_variables",
                            lambda **k: {**engine.CODEX.session_variables(k["account"]), "AGENT_SCRATCH": str(k["scratch"])})
        assert run._loop() == 0, run.lines
        return run

    run = start(dict(WAITS))
    started = lambda: json.loads(script.read_text())["started"]  # noqa: E731
    name = started()[0]["name"]
    assert kept(run)["alpha"]["session"] == name and find(name, str(codex_home))
    world.parts_done()
    # A run of its own, which was never told the name.
    run = start({**ITEM, "stage": "testing"})
    assert run.engine_ids == {}
    assert "resume" in started()[1]["argv"] and started()[1]["name"] == name
    assert find(name, str(codex_home)) is None and not kept(run) and not scratches(run)
