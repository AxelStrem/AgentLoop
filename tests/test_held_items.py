"""An item stays its loop's until its work is upstream (item held-items): kept claimed when its
session ends without a commit, gone on with first, handed over or set aside where it cannot be, and
no item begun while a drive is full. Driven as test_resume drives a run."""
import errno
import json
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import accounts, cli, commits, config, disk, loop, runner, server, session, unfinished

from test_commits import git, make_repo
from fake_accounts import account, put_on, settings_of
from test_resume import _folders, again, attempts, bare_run, cut_off, done, failed, record, repo  # noqa: F401 - fixtures
from test_start_afresh import folder  # noqa: F401

READY = {"handle": "item", "stage": "ready", "complexity": "low"}


def shown(**more) -> dict:
    return {"item": {**READY, "title": "T", **more}}


def full(*_, **__):
    raise OSError(errno.ENOSPC, "No space left on device")


def handed(tmp_path, monkeypatch, repo, **more) -> dict:
    """The cut-off session's work, handed over: its record in unfinished.json."""
    kept, _ = cut_off(tmp_path, monkeypatch, repo, READY)
    kept.update(more)
    unfinished.put_aside("proj", "first", kept, "It was handed over", hand_over=True)
    return unfinished.find("proj", "item")


# Kept

@pytest.mark.parametrize("ends", [failed, lambda: session.SessionResult(final=None), lambda: done("STOP_LOOP: no way on")])
def test_an_item_whose_session_does_not_commit_stays_the_loops(tmp_path, monkeypatch, repo, ends):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [lambda spec: ends()], shown())
    run.read_next = lambda *args: dict(READY, title="T")
    assert run._loop() == 1
    assert run.claimed == {"item"} and run.held == {"item"} and ("halt", "item", "--loop", "l") in run.calls
    assert record(run)["stopped"]


def test_a_committed_one_is_let_go_of(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [lambda spec: done()], shown(stage="testing"))
    picks = [dict(READY, title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert run.claimed == set() and not run.held and not [c for c in run.calls if c[0] == "halt"]


def test_what_a_dead_run_left_is_released_but_for_the_unfinished_item(tmp_path, monkeypatch):
    released = []
    monkeypatch.setattr(loop, "_run_tracker", lambda tracker, env, *args: released.append(args) or subprocess.CompletedProcess(args, 0, b"", b""))
    loop.write_json(loop.claims_path(tmp_path), {"tracker": "t", "env": {}, "handles": ["item", "other"]})
    loop.write_json(loop.interrupted_path(tmp_path), {"item": "item"})
    assert loop.release_left(tmp_path) == ["other"] and released == [("release", "other")]
    assert loop.held_left(tmp_path) == {"item"}


def test_a_dead_loops_item_is_marked_halted_once(folder, monkeypatch):
    calls = []
    monkeypatch.setattr(loop, "_run_tracker", lambda tracker, env, *args: calls.append(args) or subprocess.CompletedProcess(args, 0, b"", b""))
    loop.write_json(loop.claims_path(folder), {"tracker": "t", "env": {}, "handles": ["it"]})
    loop.write_json(loop.interrupted_path(folder), {"item": "it", "resumes": 1})
    with loop.file_lock(loop.lock_path("p", "l")):
        assert not loop.mark_halted("p", "l") and calls == []
    assert loop.mark_halted("p", "l", killed=True) and not loop.mark_halted("p", "l")
    assert calls == [("halt", "it", "--loop", "l")]
    kept = loop.read_record(loop.interrupted_path(folder))
    assert kept["stopped"] and kept["killed"] and loop.takes_of(kept) == 0


@pytest.mark.parametrize("kept, takes", [({"resumes": 2, "ended": "failed"}, 2), ({"resumes": 2, "ended": "killed"}, 1),
                                         ({"resumes": 0, "ended": "killed"}, 0), ({}, 0)])
def test_a_kill_does_not_count_as_taken_up(kept, takes):
    assert loop.takes_of(kept) == takes


# Gone on with

def test_no_other_item_is_begun_while_the_tracker_cannot_be_read(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], shown(), transcripts={sid})
    read, fails = run.read_tracker, [None] * 5
    run.read_tracker = lambda *args: fails.pop() if fails and args[0] == "show" else read(*args)
    states = []
    status = run._status
    run._status = lambda **changes: states.append(changes.get("heldFor")) or status(**changes)
    assert run._loop() == 0
    assert run.specs[0].session_id == sid and "tracker" in states and run.status["heldFor"] is None


def test_a_stop_ends_that_wait_and_keeps_the_session(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [], {}, transcripts={sid})

    def unread(*args):
        run.stop_file.touch()

    run.read_tracker = unread
    assert run._loop() == 0
    assert run.specs == [] and record(run)["session"] == sid


def test_a_session_on_another_account_is_told_what_the_first_one_did(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    log = Path(kept["logs"][0])
    log.parent.mkdir(parents=True, exist_ok=True)
    said = [{"type": "assistant", "message": {"content": [{"type": "text", "text": f"Step {n}"}, {"type": "tool_use"}]}} for n in range(9)]
    log.write_text("\n".join(map(json.dumps, said)) + '\nnot json\n{"type":"item.completed","item":{"type":"agent_message","text":"On Codex"}}\n')
    run = again(tmp_path, monkeypatch, repo, dict(kept, accountName="before"), [lambda spec: done()], shown())
    seen = []
    run._write_interrupted = lambda value, write=run._write_interrupted: seen.append(value) or write(value)
    assert run._loop() == 0
    prompt = run.specs[0].prompt
    assert "ran on another account, before" in prompt and "repo/new.py" in prompt and log.as_posix() in prompt
    assert "Step 8" in prompt and "On Codex" in prompt and "Step 3" not in prompt
    assert seen[-1]["logs"][0] == str(log) and len(seen[-1]["logs"]) == 2


def test_one_its_session_moved_to_testing_is_seen_to_its_commit_by_a_new_one(tmp_path, monkeypatch, repo):
    kept, _ = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], shown(stage="testing"))
    assert run._loop() == 0
    assert "It had moved item to testing already" in run.specs[0].prompt
    assert sorted(git(repo, "show", "--name-only", "--format=", "HEAD").split()) == ["code.py", "new.py"]


def test_a_loop_with_another_account_does_not_wait_for_a_blocked_one(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, dict(kept, accountName="other"), [], shown(), transcripts={sid})
    put_on(run, monkeypatch, settings_of(tmp_path, account("acct"), account("other", claude=str(tmp_path))))
    accounts.save_usage("other", {"status": "rejected", "resetsAt": run.clock.now() + 900}, run.clock.now())
    taken = run.take_interrupted()
    assert not taken.resume and taken.other_account == "other" and run.account.name == "acct"


# Not gone on with

def test_one_closed_elsewhere_is_set_aside_and_the_loop_moves_on(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [], shown(stage="finished", closed=True), transcripts={sid})
    run.claimed = {"item"}
    run.held = {"item"}
    assert run._loop() == 0
    assert git(repo, "status", "--porcelain") == " M owner.txt\n" and record(run) is None
    assert git(repo, "show", "agentloop/unfinished/item:new.py") == "y = 1\n"
    assert unfinished.find("proj", "item") is None and run.claimed == set() and not run.held


@pytest.mark.parametrize("marked, now, why, hands", [
    (True, {"working": "false"}, "freed in the tracker", True),
    (True, {"working": "true", "loop": "beta"}, "the loop beta is working on it", False)])
def test_one_freed_or_taken_in_the_tracker_is_not_taken_back(tmp_path, monkeypatch, repo, marked, now, why, hands):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, dict(kept, marked=marked), [], shown(**now), transcripts={sid})
    run.release = lambda handle: pytest.fail("another's claim let go of")
    assert run._loop() == 0
    assert run.specs == [] and any(why in line for line in run.lines)
    assert (unfinished.find("proj", "item") is not None) is hands
    note = next(c for c in run.calls if c[0] == "note")
    assert "agentloop/unfinished/item" in Path(note[2][1:]).read_text(encoding="utf-8")


@pytest.mark.parametrize("theirs", [True, False])
def test_without_the_loops_name_the_other_loops_here_are_asked(tmp_path, monkeypatch, repo, theirs):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [lambda spec: done()], shown(working="true"), transcripts={sid})
    beta = run.loop_dir.parent / "beta"
    beta.mkdir()
    loop.write_json(loop.claims_path(beta), {"handles": ["item"] if theirs else ["else"]})
    assert run._loop() == 0
    assert (run.specs == []) is theirs


def test_one_cut_off_too_often_is_flagged_for_a_person(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, dict(kept, resumes=2, ended="failed"), [], shown(), transcripts={sid})
    asked = []
    run.tracker_for = lambda handle, *args: asked.append((args[0], args[1], Path(args[2][1:]).read_text(encoding="utf-8"))) or subprocess.CompletedProcess(args, 0, b"", b"")
    assert run._loop() == 0
    [(command, handle, text)] = asked
    assert (command, handle) == ("ask-unpushed", "item") and "- ( ) Go on from that work" in text and "`new.py`" in text
    assert unfinished.find("proj", "item") and git(repo, "status", "--porcelain") == " M owner.txt\n"


def test_no_item_is_begun_until_the_changes_are_on_a_branch(tmp_path, monkeypatch, repo):
    kept, sid = cut_off(tmp_path, monkeypatch, repo, READY)
    run = again(tmp_path, monkeypatch, repo, kept, [], shown(closed=True), transcripts={sid})
    real, fails = commits.set_aside, [1, 1]

    def sometimes(*args, **more):
        if fails:
            fails.pop()
            raise commits.NotSetAside("no room")
        return real(*args, **more)

    monkeypatch.setattr(commits, "set_aside", sometimes)
    assert run._loop() == 0
    assert not fails and git(repo, "status", "--porcelain") == " M owner.txt\n"


# Handed over

def test_another_loop_goes_on_from_what_was_handed_over(tmp_path, monkeypatch, repo):
    other = tmp_path / "elsewhere"
    git(tmp_path, "clone", "-q", "-c", "core.autocrlf=false", str(repo), str(other))
    git(other, "config", "user.name", "T")
    git(other, "config", "user.email", "t@example.com")
    handed(tmp_path, monkeypatch, repo)

    def work(spec):
        assert (other / "code.py").read_text() == "x = 2\n" and (other / "new.py").exists()
        assert record(run)["handed"]["brought"][str(repo)] == {"into": "elsewhere", "why": None}
        return done()

    run = bare_run(tmp_path / "second", monkeypatch, other, [work], shown(stage="testing"))
    picks = [dict(READY, title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    prompt = run.specs[0].prompt
    assert "of the loop first" in prompt and "In elsewhere, its changes are in your working tree now" in prompt
    assert sorted(git(other, "show", "--name-only", "--format=", "HEAD").split()) == ["code.py", "new.py"]
    assert unfinished.find("proj", "item") is None


def test_a_triage_is_told_of_it_and_the_build_is_given_it(tmp_path, monkeypatch, repo):
    handed(tmp_path, monkeypatch, repo)
    monkeypatch.setattr(commits, "same_history", lambda *a: True)

    def triage(spec):
        assert (repo / "code.py").read_text() == "x = 1\n"
        items["item"]["stage"] = "ready"
        return done()

    def build(spec):
        assert (repo / "code.py").read_text() == "x = 2\n"
        items["item"]["stage"] = "testing"
        return done()

    items = shown(stage="planning")
    run = bare_run(tmp_path / "second", monkeypatch, repo, [triage, build], items, buildInTriageUpTo=8)
    picks = [dict(READY, stage="planning", title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert "a build is given them" in run.specs[0].prompt and "in your working tree now" in run.specs[1].prompt
    assert unfinished.find("proj", "item") is None


def test_one_that_does_not_apply_is_left_to_the_session(tmp_path, monkeypatch, repo):
    kept = handed(tmp_path, monkeypatch, repo)
    (repo / "code.py").write_text("x = 9\n")
    git(repo, "commit", "-q", "-m", "moved on", "code.py")
    run = bare_run(tmp_path / "second", monkeypatch, repo, [lambda spec: done()], shown(stage="testing"))
    picks = [dict(READY, title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    prompt = run.specs[0].prompt
    assert "Bring over by hand" in prompt and kept["repos"][0]["commit"][:12] in prompt and not (repo / "new.py").exists()


# Given back by a person

@pytest.fixture
def halted(folder, tmp_path, monkeypatch):
    """A loop `l` of project `p`, stopped with unfinished work on `it`."""
    monkeypatch.setattr(commits, "lock_file", lambda: tmp_path / "state" / "commit.lock")
    calls = []

    def tracker(doc, env, *args):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, b'{"flags": ""}', b"")

    monkeypatch.setattr(loop, "_run_tracker", tracker)
    clone = make_repo(tmp_path / "clone", {"code.py": "x = 1\n"})
    before = commits.snapshot([clone])
    (clone / "code.py").write_text("x = 2\n")
    loop.write_json(loop.interrupted_path(folder), {"item": "it", "session": "s", "before": commits.snapshot_record(before), "stopped": "2026-12-27T10:00:00+00:00"})
    loop.write_json(loop.claims_path(folder), {"tracker": "t", "env": {}, "handles": ["it"]})
    return SimpleNamespace(folder=folder, clone=clone, calls=calls)


@pytest.mark.parametrize("discard", [False, True])
def test_a_person_hands_it_over_or_discards_it(halted, discard):
    r = runner.Runner()
    assert r.status("l").cutOff["since"] == "2026-12-27T10:00:00+00:00"
    given = r.give_back("l", discard=discard)
    assert given.item == "it" and given.freed and given.files == ["clone/code.py"]
    assert git(halted.clone, "status", "--porcelain") == "" and git(halted.clone, "show", "agentloop/unfinished/it:code.py") == "x = 2\n"
    assert (unfinished.find("p", "it") is None) is discard
    assert [args[0] for args in halted.calls] == ["show", "note", "release"]
    assert r.status("l").cutOff is None and not loop.claims_path(halted.folder).exists()
    with pytest.raises(runner.RunnerError, match="no unfinished item"):
        r.give_back("l")


def test_it_is_refused_while_the_loop_runs(halted):
    with loop.file_lock(loop.lock_path("p", "l")), pytest.raises(runner.RunnerError, match="is running"):
        runner.Runner().give_back("l")
    assert (halted.clone / "code.py").read_text() == "x = 2\n"


def test_a_tracker_out_of_reach_frees_it_at_the_next_start(halted, monkeypatch, capsys):
    monkeypatch.setattr(loop, "_run_tracker", lambda *args: subprocess.CompletedProcess(args, 1, b"", b"no network"))
    assert cli.main(["hand-over", "l"]) == 0
    assert "at the next start of l" in capsys.readouterr().out
    assert loop.held_left(halted.folder) == {"it"} and not loop.interrupted_path(halted.folder).exists()


# Room on the drives

def test_a_status_with_no_room_does_not_end_the_loop(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [], {})
    monkeypatch.setattr(loop, "write_json", full)
    run._status(state="idle")
    assert run.status["state"] == "idle"
    monkeypatch.setattr(loop, "write_json", lambda *a: (_ for _ in ()).throw(PermissionError("no")))
    with pytest.raises(PermissionError):
        run._status(state="idle")


def test_nothing_is_left_of_a_record_there_was_no_room_for(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: self.touch() or full())
    with pytest.raises(OSError):
        loop.write_json(tmp_path / "a.json", {})
    assert [path for path in tmp_path.iterdir() if path.is_file()] == []


def test_a_record_the_next_start_needs_waits_for_room(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [], {})
    real, fails = loop.write_json, [1, 1, 1]
    monkeypatch.setattr(loop, "write_json", lambda *a: full() if fails and not fails.pop() is None else real(*a))
    run._write_interrupted({"item": "item"})
    assert record(run) == {"item": "item"} and sum("No room" in line for line in run.lines) == 1


def test_no_item_is_begun_while_a_drive_is_short(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [lambda spec: done()], shown(stage="testing"))
    picks = [dict(READY, title="T")]
    looks = [[("C:", 2.5)], [("C:", 2.5)], [("C:", 1.0)]]
    held = []
    monkeypatch.setattr(disk, "short", lambda folders, gb: looks.pop(0) if looks and gb == 10 else [])
    status = run._status
    run._status = lambda **changes: held.append(changes.get("heldWhy")) or status(**changes)

    def read_next(*args):
        assert not looks
        return picks.pop(0) if picks else {"signal": "Nothing to work."}

    run.read_next = read_next
    assert run._loop() == 0
    assert len(run.specs) == 1 and [why for why in held if why] == [
        "waiting for room on the drive: C: has 2.5 GB free", "waiting for room on the drive: C: has 1.0 GB free"]


def test_a_session_that_failed_for_want_of_room_goes_on(tmp_path, monkeypatch, repo):
    monkeypatch.setattr(disk, "short", lambda folders, gb: [])
    ended = session.SessionResult(final={"is_error": True, "result": "write: No space left on device", "subtype": "error"})
    run = bare_run(tmp_path / "first", monkeypatch, repo, [lambda spec: ended, lambda spec: done()], shown(), transcripts=())
    picks = [dict(READY, title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert len(run.specs) == 2 and [a["to"] for a in attempts(run)] == ["failed", "ready"]


def test_only_a_small_share_of_a_small_drive_is_asked_for(tmp_path, monkeypatch):
    use = SimpleNamespace(free=2 * disk.GB, total=100 * disk.GB)
    monkeypatch.setattr(disk.shutil, "disk_usage", lambda folder: use)
    assert [free for _, free in disk.short([tmp_path, tmp_path / "not" / "there"], 10)] == [2.0]
    use.total = 15 * disk.GB
    assert disk.short([tmp_path], 10) == [] and disk.short([tmp_path], 0) == []


def test_a_log_goes_on_after_a_full_drive(tmp_path):
    with disk.Log(tmp_path / "a.jsonl") as log:
        log.line("one")
        real = log._file

        class Full:
            def write(self, data):
                real.write(data[:2])
                full()

        log._file = Full()
        log.line("two")
        log._file = real
        log.line("three")
    assert (tmp_path / "a.jsonl").read_text().splitlines() == ["one", "tw", "three"]


def test_old_scratch_folders_are_cleared_but_the_unfinished_sessions(tmp_path, monkeypatch, repo):
    import os

    run = bare_run(tmp_path / "first", monkeypatch, repo, [], {})
    home = run.loop_dir / "scratch"
    names = {name: str(uuid.uuid4()) for name in ("old", "new", "kept", "touched")}
    for name in (*names.values(), "mine"):
        (home / name).mkdir(parents=True)
    now = run.clock.now()
    for name, days in (("old", 20), ("new", 3), ("kept", 20), ("touched", 20)):
        if name == "touched":
            (home / names[name] / "a").touch()
            os.utime(home / names[name] / "a", (now, now))
        os.utime(home / names[name], (now - days * 86400,) * 2)
    os.utime(home / "mine", (now - 90 * 86400,) * 2)
    loop.write_json(run.interrupted_file, {"scratch": (home / names["kept"]).as_posix()})
    run._clear_scratch()
    assert {path.name for path in home.iterdir()} == {names["new"], names["kept"], names["touched"], "mine"}


def test_scratch_folders_go_where_the_setting_says(tmp_path, monkeypatch, repo):
    run = bare_run(tmp_path / "first", monkeypatch, repo, [lambda spec: done()], shown(stage="testing"), scratchDir=str(tmp_path / "big"))
    picks = [dict(READY, title="T")]
    run.read_next = lambda *args: picks.pop(0) if picks else {"signal": "Nothing to work."}
    assert run._loop() == 0
    assert Path(run.specs[0].variables["AGENT_SCRATCH"]).parent == tmp_path / "big" / "proj" / "l"


@pytest.mark.parametrize("value, ok", [(None, True), ("~/scratch", True), ("scratch", False), ("", False), (3, False)])
def test_the_scratch_folder_is_a_full_path(value, ok):
    if ok:
        config.check_run_settings("settings", "defaults", {"scratchDir": value})
    else:
        with pytest.raises(config.ConfigError):
            config.check_run_settings("settings", "defaults", {"scratchDir": value})


def test_the_server_gives_back(folder):
    import threading

    from test_read_definition import call

    asked = []
    fake = SimpleNamespace(give_back=lambda name, discard=False: asked.append((name, discard)) or unfinished.GivenBack("it", not discard))
    page = server.Server(0, token="t" * 24, the_runner=fake)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    try:
        status, given = call(page, "POST", "/api/loops/l/give-back", {})
        assert status == 200 and given["item"] == "it" and given["handed_over"] is True
        assert call(page, "POST", "/api/loops/l/give-back", {"discard": True})[1]["handed_over"] is False
        assert call(page, "POST", "/api/loops/l/give-back", {"discard": 1})[0] == 400
    finally:
        page.shutdown()
        page.server_close()
    assert asked == [("l", False), ("l", True)]


# On a real server

from test_quick_add import served  # noqa: E402, F401 - a fixture


def test_the_marks_on_a_real_tracker(served):
    """A claim, a halt, a second claim by the same loop and one by another, and the release - with
    the marks where the server's template has them, and the claim alone where it has not."""
    def ask(*args):
        ran = loop._run_tracker(served.tracker, served.env, *args)
        assert ran.returncode == 0, ran.stderr.decode()
        return ran.stdout.decode()

    served.tracker = "agent/proj.os"
    ask("file", "held-one", "An item to hold", "--points", "1")
    claim = json.loads(ask("claim", "held-one", "--worker", "opus", "--loop", "one"))
    assert claim["claimed"]
    ask("halt", "held-one", "--loop", "one")
    now = json.loads(ask("show", "held-one", "--json"))
    assert now["working"] == "true" and bool(now.get("halted")) is claim["loop"] and (now.get("loop") == "one") is claim["loop"]
    assert not json.loads(ask("claim", "held-one", "--loop", "two"))["claimed"]
    if claim["loop"]:
        assert not json.loads(ask("claim", "held-one", "--loop", "two", "--again"))["claimed"]
    assert json.loads(ask("claim", "held-one", "--loop", "one", "--again"))["claimed"]
    assert not json.loads(ask("show", "held-one", "--json")).get("halted")
    ask("halt", "held-one", "--loop", "one")
    ask("release", "held-one")
    now = json.loads(ask("show", "held-one", "--json"))
    assert now.get("working") != "true" and not now.get("halted") and not now.get("loop")
    assert json.loads(ask("claim", "held-one", "--loop", "two"))["claimed"]
