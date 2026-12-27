"""A loop's clones kept in step with their upstream (items git-sync, merge-conflicts,
clean-replay-unchecked, triage-before-dirty-tree-repair): the pull before a session fast-forwards a
clone that is only behind, and pushes the commits an earlier run left local; both have a session
settle a conflict; what it cannot settle goes to a branch of its own and is asked about, the clone
going on without it; and neither is given up while a commit is still local, or the owner's changes
are in the way (item unpushed-finished). Driven in real
git repositories, an upstream and two clones of it, all on this machine; and on a bare Run, as
test_resume drives its, for what the loop asks, and on which item."""
import json
import re
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import commits, config, loop, sync
from agentloop.aside import Asked

from test_commits import git, make_repo
from test_quick_add import DOC, served, shown, tool  # noqa: F401 - served is a fixture
from test_resume import attempts, bare_run, done


def _clone(upstream: Path, path: Path) -> Path:
    # Checked out with autocrlf off: set only after, a machine's own setting would have written its
    # files with CRLF, and every one of them would read as changed.
    git(upstream.parent, "clone", "-q", "-c", "core.autocrlf=false", str(upstream), str(path))
    git(path, "config", "user.name", "Test")
    git(path, "config", "user.email", "test@example.com")
    return path.resolve()


@pytest.fixture
def world(tmp_path: Path):
    """An upstream, `mine` - the loop's clone - and `theirs`, another machine's."""
    origin = make_repo(tmp_path / "origin", {"README.md": "one\ntwo\nthree\n", "owner.txt": "owner\n"})
    upstream = tmp_path / "upstream.git"
    git(tmp_path, "clone", "-q", "--bare", str(origin), str(upstream))
    return upstream, _clone(upstream, tmp_path / "mine"), _clone(upstream, tmp_path / "theirs")


def _commit(repo: Path, name: str, text: str, message: str, send: bool = False) -> None:
    (repo / name).write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    if send:
        git(repo, "push", "-q", "origin", "HEAD:main")


def _head(repo: Path, ref: str = "HEAD") -> str:
    return git(repo, "rev-parse", ref).strip()


def _upstream_file(upstream: Path, name: str) -> str:
    return git(upstream, "show", f"main:{name}")


class Owner:
    """The loop's part in setting commits aside, recorded: `keeps` why they must stay, `writes`
    whether the question can be written."""

    def __init__(self, keeps=None, writes=True):
        self.asked = []
        self.keeps, self.writes = keeps, writes

    def aside(self):
        return sync.Aside(lambda found: self.keeps, lambda found: self.asked.append(found) or self.writes)


def _pull(mine, tmp_path: Path, owner=None, resolve=None, check=None, **more):
    said = []
    repos = mine if isinstance(mine, list) else [mine]
    owner = owner or Owner()
    stopped = sync.pull(repos, tmp_path / "sync", resolve or _never, check or _never, owner.aside(),
                        lambda text, colour=None: said.append(text), lock=tmp_path / "state" / "commit.lock", **more)
    return stopped, said


def _push(mine: Path, tmp_path: Path, resolve, check=None, owner=None):
    said = []
    stopped = sync.push([mine], tmp_path / "sync", resolve, check or _never, (owner or Owner()).aside(),
                        lambda text, colour=None: said.append(text), lock=tmp_path / "state" / "commit.lock")
    return stopped, said


def _unable(conflict):
    return "not plain"


def _never(conflict):
    raise AssertionError("no conflict or check was expected")


def test_a_clone_only_behind_is_fast_forwarded(world, tmp_path):
    upstream, mine, theirs = world
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    stopped, said = _pull(mine, tmp_path)
    assert stopped is None
    assert _head(mine) == _head(upstream, "main"), said
    assert any("pulled in mine" in line for line in said)


def test_the_owners_changes_in_a_file_the_pull_changes_stop_it_and_are_left_alone(world, tmp_path):
    upstream, mine, theirs = world
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    was = _head(mine)
    stopped, _ = _pull(mine, tmp_path)
    assert stopped.blocked == ("owner.txt",) and "owner.txt" in stopped.why and not stopped.waits
    assert _head(mine) == was
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"
    # A cut-off session's own changes do not keep it from going on.
    stopped, said = _pull(mine, tmp_path, own_changes=True)
    assert stopped is None and _head(mine) == was and any("not pulled" in line for line in said)


def test_changes_the_pull_brings_itself_are_no_obstacle(world, tmp_path):
    """Files copied from a clone whose session pushed them after: they are the upstream's own."""
    upstream, mine, theirs = world
    git(theirs, "rm", "-q", "README.md")
    (theirs / "new.txt").write_text("new\n", encoding="utf-8", newline="\n")
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "new.txt").write_text("new\n", encoding="utf-8", newline="\n")
    (mine / "owner.txt").write_text("theirs\n", encoding="utf-8", newline="\n")
    git(mine, "add", "owner.txt")
    (mine / "README.md").unlink()
    (mine / "own.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    stopped, said = _pull(mine, tmp_path)
    assert stopped is None and _head(mine) == _head(upstream, "main"), said
    assert git(mine, "status", "--porcelain").split() == ["??", "own.txt"]
    assert any("new.txt" in line for line in said)


def test_one_change_of_the_owners_own_keeps_all_of_them(world, tmp_path):
    upstream, mine, theirs = world
    (theirs / "new.txt").write_text("new\n", encoding="utf-8", newline="\n")
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "new.txt").write_text("new\n", encoding="utf-8", newline="\n")
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    stopped, _ = _pull(mine, tmp_path)
    assert stopped.blocked == ("owner.txt",)
    assert (mine / "new.txt").read_text(encoding="utf-8") == "new\n"


def test_a_change_staged_on_the_way_to_the_same_file_is_kept(world, tmp_path):
    upstream, mine, theirs = world
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "owner.txt").write_text("staged\n", encoding="utf-8", newline="\n")
    git(mine, "add", "owner.txt")
    (mine / "owner.txt").write_text("theirs\n", encoding="utf-8", newline="\n")
    stopped, _ = _pull(mine, tmp_path)
    assert stopped.blocked == ("owner.txt",) and git(mine, "show", ":owner.txt") == "staged\n"


def test_a_remote_out_of_reach_is_waited_for(world, tmp_path):
    upstream, mine, theirs = world
    git(mine, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
    stopped, _ = _pull(mine, tmp_path)
    assert stopped.waits
    _commit(mine, "mine.txt", "mine\n", "mine")
    stopped, _ = _push(mine, tmp_path, _never)
    assert stopped.waits and "origin" in stopped.why


def test_commits_nothing_has_overtaken_are_pushed_before_the_session(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "mine.txt", "mine\n", "mine")
    stopped, _ = _pull(mine, tmp_path)
    assert stopped is None and _head(mine) == _head(upstream, "main")


# Whose turn it is to push

def test_a_loop_that_lost_a_race_goes_first_the_next_time(coded, tmp_path):
    """Yesterday's loss: each check took minutes, and another loop pushed in every one."""
    upstream, mine, theirs = coded
    third = _clone(upstream, tmp_path / "third")
    _widened(mine)
    _called(theirs)
    waited, given = [], []

    def push_from(repo, name):
        # Another loop of this machine, as its own push goes.
        _commit(repo, name, "x\n", name)
        stopped = sync.push([repo], tmp_path / f"sync-{name}", _never, _never, Owner().aside(),
                            lambda text, colour=None: waited.append(text), lock=tmp_path / "state" / "commit.lock")
        waited.append(stopped)

    other = threading.Thread(target=push_from, args=(third, "late.txt"))

    def check(combined):
        given.append(combined.head)
        if len(given) == 1:
            _commit(theirs, "code.py", CODE + "more = count('b')\n# again\n", "again", send=True)
        elif len(given) == 2:
            other.start()
            time.sleep(1.5)
            # Kept out for as long as the check takes.
            assert not _has(upstream, "main:late.txt") and any("waiting" in str(line) for line in waited)
        return None

    stopped, said = _push(mine, tmp_path, _never, check)
    other.join(60)
    assert stopped is None and len(given) == 2, said
    assert waited[-1] is None and _has(upstream, "main:late.txt")
    # Mine first, and the other's on top of it.
    assert git(upstream, "log", "-2", "--format=%s", "main").splitlines() == ["late.txt", "widens count"]


def test_a_turn_that_is_never_given_up_is_not_waited_for_for_good(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    monkeypatch.setattr(sync, "TURN_WAIT", 0.0)
    held = sync.Turn(tmp_path / "state" / "turns", theirs, sync.upstream(theirs), print, lambda: False)
    held.take()
    try:
        _commit(mine, "mine.txt", "mine\n", "mine")
        stopped, said = _push(mine, tmp_path, _never)
    finally:
        held.end()
    assert stopped is None and _head(mine) == _head(upstream, "main") and any("without waiting" in line for line in said)


@pytest.mark.parametrize("said,raced,reason", [
    ("!\tHEAD:refs/heads/main\t[rejected] (fetch first)", True, ""),
    ("!\tHEAD:refs/heads/main\t[remote rejected] (cannot lock ref 'refs/heads/main': is at 1 but expected 2)", True, None),
    ("!\tHEAD:refs/heads/main\t[remote rejected] (failed to update ref)", True, None),
    ("!\tHEAD:refs/heads/main\t[remote rejected] (protected branch hook declined)", False, "protected branch hook declined"),
    ("", False, ""),
])
def test_what_a_remote_says_of_a_refused_push(said, raced, reason):
    done = subprocess.CompletedProcess([], 1, f"To somewhere\n{said}\nDone\n".encode(), b"")
    assert sync._refused(done) is raced
    assert reason is None or sync._reason(done) == reason


def test_a_push_the_remote_will_never_take_is_not_tried_again(world, tmp_path):
    upstream, mine, theirs = world
    hook = upstream / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    _commit(mine, "mine.txt", "mine\n", "mine")
    stopped, _ = _push(mine, tmp_path, _never)
    assert not stopped.waits and "pre-receive hook declined" in stopped.why


def test_commits_left_local_are_replayed_and_pushed_before_the_session(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "mine.txt", "mine\n", "mine")
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    owner = Owner()
    stopped, said = _pull(mine, tmp_path, owner)
    assert stopped is None and not owner.asked
    # The session starts from everyone's work, and the clone's own commit is upstream already.
    assert (mine / "theirs.txt").exists() and (mine / "mine.txt").exists()
    assert _head(mine) == _head(upstream, "main")
    assert git(mine, "log", "-1", "--format=%s").strip() == "mine"
    assert any("before the session" in line for line in said)
    assert not (tmp_path / "sync" / "mine").exists()


def test_a_conflict_is_resolved_then_pushed(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    given = []

    def resolve(conflict):
        given.append(conflict)
        assert conflict.repo == mine and conflict.files == ["README.md"] and "mine" in conflict.commit
        assert b"<<<<<<<" in (conflict.worktree / "README.md").read_bytes()
        (conflict.worktree / "README.md").write_text("one\ntheirs\nmine\nthree\n", encoding="utf-8", newline="\n")
        return None

    stopped, _ = _push(mine, tmp_path, resolve)
    assert stopped is None and len(given) == 1
    assert _head(mine) == _head(upstream, "main")
    assert _upstream_file(upstream, "README.md") == "one\ntheirs\nmine\nthree\n"
    assert (mine / "README.md").read_text(encoding="utf-8") == "one\ntheirs\nmine\nthree\n"
    # The owner's uncommitted work rides along untouched.
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"


def _branch(repo: Path, head: str) -> str:
    return f"agentloop/unpushed-{head[:10]}"


def _has(repo: Path, ref: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", ref], capture_output=True).returncode == 0


def test_an_unresolved_conflict_is_set_aside_with_why(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    was, there = _head(mine), _head(upstream, "main")
    owner = Owner()
    stopped, _ = _push(mine, tmp_path, lambda conflict: "not plain from the two sides", owner=owner)
    assert stopped is None
    [found] = owner.asked
    assert found.repo == mine and found.files == ("README.md",) and found.why == "not plain from the two sides"
    assert found.commits == ((was[:7], "mine"),) and found.behind == 1 and found.pushed and not found.checked
    assert _head(mine) == there == _head(upstream, "main")
    assert _head(mine, found.branch) == _head(upstream, found.branch) == was
    assert not (tmp_path / "sync" / "mine").exists()


def test_markers_left_in_a_resolution_are_set_aside(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    owner = Owner()
    stopped, _ = _push(mine, tmp_path, lambda conflict: None, owner=owner)
    assert stopped is None and "conflict markers" in owner.asked[0].why


def test_before_a_session_a_conflict_is_resolved_too(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)

    def resolve(conflict):
        assert conflict.onto == _head(upstream, "main")
        _write(conflict.worktree / "README.md", "one\ntheirs\nmine\nthree\n")

    owner = Owner()
    stopped, _ = _pull(mine, tmp_path, owner, resolve)
    assert stopped is None and not owner.asked
    assert _head(mine) == _head(upstream, "main") and _upstream_file(upstream, "README.md") == "one\ntheirs\nmine\nthree\n"


def test_before_a_session_an_unresolved_conflict_is_set_aside(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    was = _head(mine)
    owner = Owner()
    stopped, said = _pull(mine, tmp_path, owner, _unable)
    assert stopped is None
    [found] = owner.asked
    assert found.why == "not plain" and found.files == ("README.md",) and "mine" in found.commit
    assert found.branch == _branch(mine, was) and _head(upstream, found.branch) == was
    assert _head(mine) == _head(upstream, "main")
    assert (mine / "README.md").read_text(encoding="utf-8") == "one\ntheirs\nthree\n"
    # The owner's uncommitted work rides along untouched.
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"
    assert any("1 commit set aside" in line for line in said)


def test_changes_in_the_way_keep_the_commits_where_they_are(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    (mine / "README.md").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    was = _head(mine)
    owner = Owner()
    # Found before a session is spent on the conflict: the clone could not be moved to the result.
    for stopped in (_pull(mine, tmp_path, owner)[0], _push(mine, tmp_path, _never, owner=owner)[0]):
        assert stopped.blocked == ("README.md",)
    assert _head(mine) == was and not owner.asked and not _has(mine, _branch(mine, was))
    assert (mine / "README.md").read_text(encoding="utf-8") == "the owner's work\n"


def test_commits_the_loop_says_to_keep_are_kept(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    was = _head(mine)
    owner = Owner(keeps="another loop is working on x")
    stopped, said = _pull(mine, tmp_path, owner)
    assert stopped is None and any("another loop is working on x" in line for line in said)
    stopped, _ = _push(mine, tmp_path, lambda conflict: "not plain", owner=owner)
    assert isinstance(stopped, sync.Stopped)
    assert _head(mine) == was and not owner.asked and not _has(mine, _branch(mine, was))


def test_a_question_that_cannot_be_written_stops_with_the_clone_as_it_was(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    was = _head(mine)
    stopped, _ = _pull(mine, tmp_path, Owner(writes=False), _unable)
    assert isinstance(stopped, sync.Stopped) and "could not be written" in stopped.why
    assert _head(mine) == was
    # The next start finds the branch it made, and goes on from there.
    owner = Owner()
    stopped, _ = _pull(mine, tmp_path, owner, _unable)
    assert stopped is None and len(owner.asked) == 1 and _head(mine) == _head(upstream, "main")


def test_a_branch_that_cannot_be_pushed_is_kept_here_and_said_so(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    was = _head(mine)
    git(mine, "remote", "set-url", "--push", "origin", str(tmp_path / "nowhere.git"))
    owner = Owner()
    stopped, said = _pull(mine, tmp_path, owner, _unable)
    assert stopped is None and not owner.asked[0].pushed
    assert any("on this machine only" in line for line in said)
    assert _head(mine, _branch(mine, was)) == was and _head(mine) == _head(upstream, "main")


def test_a_commit_made_meanwhile_keeps_the_clone_where_it_is(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    owner = Owner()
    aside = sync.Aside(lambda found: _commit(mine, "meanwhile.txt", "x\n", "meanwhile"), owner.aside().ask)
    stopped = sync.push([mine], tmp_path / "sync", _unable, _never, aside, lambda text, colour=None: None, lock=tmp_path / "commit.lock")
    assert stopped.waits and not owner.asked
    assert git(mine, "log", "-1", "--format=%s").strip() == "meanwhile"


def test_the_next_clone_is_pulled_after_one_is_set_aside(world, tmp_path):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    other = _clone(upstream, tmp_path / "other")
    git(other, "reset", "-q", "--hard", "HEAD~1")
    owner = Owner()
    stopped, _ = _pull([mine, other], tmp_path, owner, _unable)
    assert stopped is None and len(owner.asked) == 1
    assert _head(mine) == _head(other) == _head(upstream, "main")


# The loop

ITEM = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}


def _loop_run(tmp_path, monkeypatch, mine, sessions):
    (tmp_path / "run").mkdir()
    run = bare_run(tmp_path / "run", monkeypatch, mine, sessions, {"item": dict(ITEM, stage="testing")}, push=True)
    run.worktrees = run.loop_dir / "sync"
    picks = [ITEM]
    run.read_next = lambda *args: dict(picks.pop(0)) if picks else {"signal": "Nothing to work."}
    return run


def _diverged(mine, theirs):
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)


# Item triage-before-dirty-tree-repair: what the loop asks about commits set aside, and where.

class Tracker:
    """tracker.py as the question reaches it: `items` by handle, changed as its commands would
    change them, and each command kept with its text."""

    def __init__(self, run, items, fails=()):
        self.items, self.fails, self.wrote = items, fails, []
        read = run.read_tracker
        run.read_tracker = lambda *args: self.show(args[1]) if args[0] == "show" else read(*args)
        run.tracker_for = self.write
        run.tags = lambda: {"core": {}, "ui": {}}

    def show(self, handle):
        return dict(self.items[handle]) if handle in self.items else None

    def write(self, item, command, handle, *args):
        text = Path(args[-1][1:]).read_text(encoding="utf-8")
        if command in self.fails:
            return subprocess.CompletedProcess(args, 1, b"", b"no server")
        self.wrote.append((command, handle, args[:-1], text))
        if command in ("ask-unpushed", "file"):
            shown = self.items.setdefault(handle, {"handle": handle})
            shown.update(stage="planning", flags="asked", comments=[{"body": text}])
        return subprocess.CompletedProcess(args, 0, b"", b"")


def _no(spec):
    """A session asked to settle a replay, which it cannot."""
    return done("UNMERGED: both rewrote the same line")


def _work(mine):
    def work(spec):
        (mine / "new.py").write_text("y = 1\n")
        return done()
    return work


def _ready(tmp_path, monkeypatch, mine, sessions, items=None, fails=()):
    run = _loop_run(tmp_path, monkeypatch, mine, sessions)
    return run, Tracker(run, {"item": dict(ITEM), **(items or {})}, fails)


def _of(mine, theirs, *subjects):
    """Commits of these subjects in mine, the last in conflict with one of theirs."""
    for n, subject in enumerate(subjects[:-1]):
        _commit(mine, f"{n}.txt", "x\n", subject)
    _commit(mine, "README.md", "one\nmine\nthree\n", subjects[-1])
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)


def test_commits_found_before_an_item_are_settled_by_a_session_of_their_own(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "other: did a thing [opus high]")

    def settle(spec):
        _write(tmp_path / "run" / "loop" / "sync" / "mine" / "README.md", "one\ntheirs\nmine\nthree\n")
        return done("MERGED: kept both")

    run, tracker = _ready(tmp_path, monkeypatch, mine, [settle, _work(mine)], {"other": {"handle": "other", "stage": "ready"}})
    assert run._loop() == 0
    first, second = run.specs
    assert not first.resume and "do not work on item" in first.prompt and "never pushed" in first.prompt and "MERGED:" in first.prompt
    assert _head(upstream, "main~1")[:12] in first.prompt or "git archive" in first.prompt
    assert not second.resume and second.session_id != first.session_id and "Build it as its plan says" in second.prompt
    assert not tracker.wrote and not run.kept
    assert _upstream_file(upstream, "README.md") == "one\ntheirs\nmine\nthree\n"
    assert "new.py" in git(upstream, "ls-tree", "--name-only", "main")


def test_commits_of_an_open_item_are_asked_about_on_it_and_the_work_begins(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "other: did a thing [opus high]")
    was = _head(mine)
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no, _work(mine)], {"other": {"handle": "other", "stage": "ready"}})
    assert run._loop() == 0
    [_, spec] = run.specs
    assert "Build it as its plan says" in spec.prompt
    [(command, handle, _, text)] = tracker.wrote
    assert (command, handle) == ("ask-unpushed", "other")
    assert _branch(mine, was) in text and "of this item" in text and "`README.md`" in text and "both rewrote the same line" in text
    assert was[:12] in text and "tracker.py ask" not in text
    assert "new.py" in git(upstream, "ls-tree", "--name-only", "main")
    assert _upstream_file(upstream, "README.md") == "one\ntheirs\nthree\n"


@pytest.mark.parametrize("subjects,items,says", [
    (["other: did it"], {"other": {"stage": "finished", "closed": True, "labels": "ui, retired"}}, ["of <#other>, closed"]),
    (["other: did it"], {"other": {"stage": "planning", "flags": "asked"}}, ["of <#other>, open at planning"]),
    (["other: did it"], {"other": {"stage": "testing", "flags": "review"}}, None),
    (["other: did it", "third: too"], {"other": {"stage": "ready"}, "third": {"stage": "filed"}},
     ["of <#other>, open at ready", "of <#third>, open at filed"]),
    (["by hand"], {}, ["names no item"]),
    (["far: did it"], {"side:far": {"stage": "ready"}}, ["of `side:far`, open at ready"]),
])
def test_other_commits_are_asked_about_on_an_item_of_their_own(world, tmp_path, monkeypatch, subjects, items, says):
    upstream, mine, theirs = world
    _of(mine, theirs, *subjects)
    was = _head(mine)
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no, _work(mine)], items)
    run.beside = lambda: ["side"]
    assert run._loop() == 0 and len(run.specs) == 2
    if says is None:
        # At testing it takes the loop's question, as an agent's would be refused.
        assert [w[:2] for w in tracker.wrote] == [("ask-unpushed", "other")]
        return
    (command, handle, args, text), (noted, on, _, note) = tracker.wrote
    assert (command, handle) == ("file", f"unpushed-{was[:10]}") and args[-1] == "--ask"
    assert ("--labels" in args) == ("labels" in items.get("other", {})) and "retired" not in " ".join(args)
    assert all(line in text for line in says)
    assert (noted, on) == ("note", "item") and f"<#{handle}>" in note and _branch(mine, was) in note


def test_an_item_whose_own_commits_are_asked_about_is_not_begun(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "item: planned it")
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no])
    assert run._loop() == 0
    assert len(run.specs) == 1 and not run.claimed
    assert [w[:2] for w in tracker.wrote] == [("ask-unpushed", "item")]
    assert "item waits for the answer, and is not begun" in "\n".join(run.lines)
    assert _head(mine) == _head(upstream, "main")


def test_commits_of_an_item_another_loop_is_at_are_left(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "far: did it")
    was = _head(mine)
    # Its loop has committed in this shared clone, and is about to push.
    run, tracker = _ready(tmp_path, monkeypatch, mine, [lambda spec: done()], {"side:far": {"stage": "testing", "working": "true"}})
    run.beside = lambda: ["side"]
    run.push = lambda *args: True
    assert run._loop() == 0
    assert len(run.specs) == 1 and not tracker.wrote and _head(mine) == was
    assert "another loop is working on side:far" in "\n".join(run.lines)


def test_a_question_asked_by_a_start_that_was_cut_off_is_not_asked_again(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "other: did it")
    was = _head(mine)
    asked = {"stage": "planning", "flags": "asked", "comments": [{"body": f"on {_branch(mine, was)}"}]}
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no, _work(mine)], {"other": asked})
    assert run._loop() == 0
    assert not tracker.wrote and len(run.specs) == 2 and _head(mine) == _head(upstream, "main")


def test_the_loop_stops_before_the_item_when_the_question_cannot_be_written(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _of(mine, theirs, "other: did it")
    was = _head(mine)
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no], {"other": {"stage": "ready"}}, fails=("ask-unpushed",))
    assert run._loop() == 1
    text = "\n".join(run.lines)
    assert "could not be written to the tracker" in text and "item is not begun" in text and "no server" in text
    assert "start the loop again" in text and _head(mine) == was and not run.claimed


def test_commits_a_session_cannot_push_are_asked_about_and_the_loop_goes_on(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world

    def work(spec):
        # Another loop pushes a change to the same line while this session works.
        _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
        (mine / "README.md").write_text("one\nmine\nthree\n", encoding="utf-8", newline="\n")
        tracker.items["item"]["stage"] = "testing"
        return done()

    run, tracker = _ready(tmp_path, monkeypatch, mine, [work, lambda spec: done("UNMERGED: both rewrote the same line")])
    seen = _watched(run, upstream, mine)
    assert run._loop() == 0
    [(command, handle, _, text)] = tracker.wrote
    assert (command, handle) == ("ask-unpushed", "item") and "both rewrote the same line" in text
    # Let go of, and held by the question rather than by the claim.
    assert not run.claimed and not run.kept and tracker.items["item"]["stage"] == "planning"
    assert ("finish", True) not in seen
    assert ("merge", "unmerged: both rewrote the same line") in [(a["kind"], a["to"]) for a in attempts(run)]
    assert _head(mine) == _head(upstream, "main")


def test_a_session_that_asked_itself_has_its_commits_asked_about_beside_it(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world

    def work(spec):
        _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
        (mine / "README.md").write_text("one\nmine\nthree\n", encoding="utf-8", newline="\n")
        tracker.items["item"].update(stage="planning", flags="asked", comments=[{"body": "Which?"}])
        return done()

    run, tracker = _ready(tmp_path, monkeypatch, mine, [work, lambda spec: done("UNMERGED: no")])
    assert run._loop() == 0
    # No comment on the item: its own question has to stay the last there for a click to answer it.
    assert [w[0] for w in tracker.wrote] == ["file"] and "After a session on <#item>" in tracker.wrote[0][3]


def test_a_finish_as_the_question_says_is_committed_by_the_loop(world, tmp_path, monkeypatch):
    """The commands the question gives the session that reads it, run as they are written, leave
    the work where the loop's commit takes it."""
    upstream, mine, theirs = world
    _commit(mine, "added.bin", "\0\1\n", "other: adds a file")
    _of(mine, theirs, "other: did it")
    run, tracker = _ready(tmp_path, monkeypatch, mine, [_no, _work(mine)], {"other": {"stage": "ready"}})
    assert run._loop() == 0
    git(theirs, "pull", "-q", "--ff-only")
    [(_, _, _, text)] = tracker.wrote
    before = commits.snapshot([theirs])
    finish = next(line for line in text.splitlines() if line.startswith("- **Finish:**"))
    for command in [c for c in re.findall(r"`(git [^`]+)`", finish) if not c.startswith("git add")]:
        words = command.replace("<your scratch folder>", "SCRATCH").split()
        subprocess.run([w.replace("SCRATCH", tmp_path.as_posix()) for w in words], cwd=theirs, capture_output=True)
    assert "<<<<<<<" in (theirs / "README.md").read_text(encoding="utf-8")
    assert not commits.commit_session(before, "other: again", [theirs]).ok
    _write(theirs / "README.md", "one\ntheirs\nmine\nthree\n")
    git(theirs, "add", "README.md")
    made = commits.commit_session(before, "other: again", [theirs])
    assert made.ok, made.said
    assert set(git(theirs, "show", "--name-only", "--format=", "HEAD").split()) == {"README.md", "added.bin"}
    assert not git(theirs, "status", "--porcelain")


def test_the_question_is_written_on_a_server_and_answered_by_a_click(world, tmp_path, monkeypatch, served):
    """The whole way with the real tracker.py: a session's commit at testing, a new item for a
    closed one's commit, and the click that hands each back to the loop."""
    upstream, mine, theirs = world
    _of(mine, theirs, "button: did it")
    was = _head(mine)
    run = _loop_run(tmp_path, monkeypatch, mine, [])
    run.tracker, run.tracker_env, run.scratch = DOC, dict(served.env), tmp_path
    for name in ("read_tracker", "_tracker", "tracker_for"):
        monkeypatch.setattr(run, name, getattr(loop.Run, name).__get__(run), raising=False)
    run.tags = loop.Run.tags.__get__(run)
    run._tags = None
    asked = Asked(run, {"handle": "alpha"})
    assert sync.pull([mine], tmp_path / "sync", _unable, _never, asked.aside(), run.say) is None, run.lines
    handle = f"unpushed-{was[:10]}"
    item = shown(served, handle)
    assert item["stage"] == "planning" and set(item["flags"].split(", ")) == {"auto", "asked"}
    assert "of <#button>, closed" in item["comments"][-1]["body"] and not asked.on_item
    assert f"<#{handle}>" in shown(served, "alpha")["comments"][-1]["body"]

    assert tool(served, "move", "alpha", "testing", "--note", "Built.").returncode == 0
    _commit(mine, "README.md", "one\nmine again\nthree\n", "alpha: did it")
    _commit(theirs, "README.md", "one\ntheirs again\nthree\n", "theirs again", send=True)
    after = Asked(run, {"handle": "alpha"}, session=True)
    assert sync.push([mine], tmp_path / "sync", lambda conflict: "not plain", _never, after.aside(), run.say) is None, run.lines
    item = shown(served, "alpha")
    assert item["stage"] == "planning" and item["flags"] == "asked" and after.on_item
    # Waiting on a click, then answered by one: the choice made and signed as the page signs it.
    assert json.loads(tool(served, "answered").stdout) == {"lifted": []}
    text = served.doc.read_text(encoding="utf-8")
    chosen = re.sub(r"- \( \) (Finish it.*?)(\\n)", r"- (x) \1 <@owner>\2", text)
    assert chosen.count("(x)") == 2
    served.doc.write_text(chosen, encoding="utf-8")
    time.sleep(0.3)
    assert set(json.loads(tool(served, "answered").stdout)["lifted"]) == {"alpha", handle}


# Item finish-after-push: the tracker shows the stage a session set at once, but its work reaches
# the other loops' clones only with the push. Until then the item stays claimed, so that no loop
# finishes it and the items after it wait.

def _watched(run, upstream, mine):
    """What happened to the item, in order: each release, with whether the session's new.py was
    upstream by then, and each finish asked of tracker.py, with whether the item was claimed."""
    seen = []
    release, tracker = run.release, run._tracker

    def released(handle):
        pushed = "new.py" in git(upstream, "ls-tree", "--name-only", "main")
        seen.append(("release", pushed))
        release(handle)

    def finishing(*args):
        if args[0] == "finish":
            seen.append(("finish", "item" in run.claimed))
        return tracker(*args)

    run.release, run._tracker = released, finishing
    return seen


def test_the_item_is_let_go_of_and_finished_only_once_its_work_is_pushed(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world

    def work(spec):
        (mine / "new.py").write_text("y = 1\n")
        return done()

    run = _loop_run(tmp_path, monkeypatch, mine, [work])
    seen = _watched(run, upstream, mine)
    assert run._loop() == 0
    assert "new.py" in git(mine, "show", "--name-only", "--format=", "HEAD")
    assert ("finish", True) not in seen
    let_go = seen.index(("release", True))
    assert ("finish", False) in seen[let_go:]


def test_an_item_whose_push_stops_the_loop_stays_claimed(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world

    def work(spec):
        _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
        (mine / "README.md").write_text("one\nmine\nthree\n", encoding="utf-8", newline="\n")
        return done()

    # The question cannot be written, so the commit can be neither pushed nor set aside.
    run, tracker = _ready(tmp_path, monkeypatch, mine, [work, lambda spec: done("UNMERGED: both rewrote the same line")],
                          fails=("ask-unpushed",))
    seen = _watched(run, upstream, mine)
    assert run._loop() == 1
    assert run.claimed == run.kept == {"item"}
    assert not [what for what, _ in seen if what == "release"]
    assert ("finish", True) not in seen
    text = "\n".join(run.lines)
    assert "item stays claimed until its commit is pushed" in text and "both rewrote the same line" in text


# Item clean-replay-unchecked: a replay git finishes can still be broken, when the two sides
# changed one file on lines far apart. It is checked before it is pushed.

CODE = "def count(piece):\n    return 1\n" + "\n\n# apart\n" * 8 + "\ntotal = count('a')\n" + "\n\n# apart\n" * 4
# Mine makes a second argument required, and updates the call it can see; theirs adds a call.
WIDENED = CODE.replace("count(piece)", "count(piece, gap)").replace("count('a')", "count('a', 0)")
BROKEN = WIDENED + "more = count('b')\n"
MENDED = WIDENED + "more = count('b', 0)\n"


@pytest.fixture
def coded(world):
    """The world with code.py in it, everywhere."""
    upstream, mine, theirs = world
    _commit(theirs, "code.py", CODE, "code", send=True)
    git(mine, "pull", "-q", "--ff-only")
    return upstream, mine, theirs


def _called(repo: Path, send: bool = True) -> None:
    _commit(repo, "code.py", CODE + "more = count('b')\n", "adds a call", send=send)


def _widened(repo: Path) -> None:
    _commit(repo, "code.py", WIDENED, "widens count")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def test_a_clean_replay_of_a_file_both_sides_changed_is_checked_and_repaired(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    given = []

    def check(combined):
        given.append(combined)
        assert combined.files == ["code.py"] and combined.repo == mine
        assert (combined.worktree / "code.py").read_text(encoding="utf-8") == BROKEN
        assert "count('b')" in git(combined.worktree, "diff", combined.base, combined.onto)
        assert "piece, gap" in git(combined.worktree, "diff", combined.onto, combined.head)
        _write(combined.worktree / "code.py", MENDED)
        (combined.worktree / "cache.bin").write_text("left by a test run\n")
        return None

    stopped, said = _push(mine, tmp_path, _never, check)
    assert stopped is None and len(given) == 1
    assert _head(mine) == _head(upstream, "main"), said
    assert _upstream_file(upstream, "code.py") == MENDED
    # A commit of its own, on top of the replayed one, without what the check left behind.
    subjects = git(mine, "log", "-3", "--format=%s").splitlines()
    assert subjects == ["Repaired after its replay onto origin/main: widens count", "widens count", "adds a call"]
    assert git(mine, "show", "--name-only", "--format=", "HEAD").split() == ["code.py"]
    assert not (tmp_path / "sync" / "mine").exists()


def test_a_check_that_repairs_nothing_adds_no_commit(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    stopped, _ = _push(mine, tmp_path, _never, lambda combined: None)
    assert stopped is None
    assert _head(mine) == _head(upstream, "main")
    assert git(mine, "log", "-1", "--format=%s").strip() == "widens count"


def test_a_failed_check_is_set_aside_with_why(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    was, there = _head(mine), _head(upstream, "main")
    owner = Owner()
    stopped, _ = _push(mine, tmp_path, _never, lambda combined: "the tests fail", owner)
    assert stopped is None
    [found] = owner.asked
    assert found.checked and found.files == ("code.py",) and found.why == "the tests fail"
    assert _head(mine) == _head(upstream, "main") == there and _head(upstream, found.branch) == was


def test_the_same_change_on_both_sides_is_not_checked(coded, tmp_path):
    upstream, mine, theirs = coded
    # Nothing is combined: the upstream has all that mine changed, and more besides.
    _called(mine, send=False)
    _called(theirs)
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    stopped, _ = _pull(mine, tmp_path)
    assert stopped is None and _head(mine) == _head(upstream, "main")


def test_no_check_is_run_when_the_owners_changes_keep_the_clone_where_it_is(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    _called(theirs)
    _write(mine / "owner.txt", "the owner's work\n")
    was = _head(mine)
    stopped, _ = _pull(mine, tmp_path)
    assert stopped.blocked == ("owner.txt",) and _head(mine) == was
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"


def test_a_commit_made_in_the_clone_during_a_check_is_kept(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    given = []

    def check(combined):
        given.append(combined)
        if len(given) == 1:
            _commit(mine, "meanwhile.txt", "another loop's\n", "meanwhile")
        _write(combined.worktree / "code.py", MENDED)
        return None

    stopped, said = _push(mine, tmp_path, _never, check)
    assert stopped is None and len(given) == 2
    assert any("replayed again" in line for line in said)
    assert _head(mine) == _head(upstream, "main")
    assert _upstream_file(upstream, "meanwhile.txt") == "another loop's\n"
    assert _upstream_file(upstream, "code.py") == MENDED


def test_only_the_files_not_resolved_as_conflicts_are_checked(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _called(theirs)
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
    given = []

    def resolve(conflict):
        _write(conflict.worktree / "README.md", "one\ntheirs\nmine\nthree\n")
        return None

    stopped, _ = _push(mine, tmp_path, resolve, lambda combined: given.append(combined.files))
    assert stopped is None and given == [["code.py"]]


def test_the_loop_has_the_session_check_its_own_commits_replay(coded, tmp_path, monkeypatch):
    upstream, mine, theirs = coded

    def work(spec):
        _called(theirs)
        _write(mine / "code.py", WIDENED)
        return done()

    def check(spec):
        _write(tmp_path / "run" / "loop" / "sync" / "mine" / "code.py", MENDED)
        return done("MERGED: gave the new call its gap")

    run = _loop_run(tmp_path, monkeypatch, mine, [work, check])
    assert run._loop() == 0
    first, second = run.specs
    assert second.resume and second.session_id == first.session_id
    assert "Your work on item has been committed" in second.prompt and "code.py" in second.prompt
    assert "no conflict" in second.prompt and "MERGED:" in second.prompt
    assert ("merge", "checked") in [(a["kind"], a["to"]) for a in attempts(run)]
    assert _upstream_file(upstream, "code.py") == MENDED and _head(mine) == _head(upstream, "main")


def test_before_an_item_a_file_both_sides_changed_is_checked(coded, tmp_path, monkeypatch):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)

    def check(spec):
        assert "do not work on item" in spec.prompt and "nobody has run the two together" in spec.prompt
        _write(tmp_path / "run" / "loop" / "sync" / "mine" / "code.py", MENDED)
        return done("MERGED: gave the new call its gap")

    run, tracker = _ready(tmp_path, monkeypatch, mine, [check, _work(mine)])
    assert run._loop() == 0 and len(run.specs) == 2 and not tracker.wrote
    assert _upstream_file(upstream, "code.py") == MENDED


# Item unpushed-finished: an item is done with only once its commit is upstream.

def test_a_push_that_cannot_be_made_is_made_again_before_anything_else(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    address = git(mine, "remote", "get-url", "origin").strip()

    def work(spec):
        (mine / "new.py").write_text("y = 1\n")
        git(mine, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
        return done()

    run = _loop_run(tmp_path, monkeypatch, mine, [work])
    seen = _watched(run, upstream, mine)
    waited = []

    def sleep(seconds):
        if run.status.get("pushProblem"):
            waited.append(run.status["pushProblem"])
            assert run.claimed == run.kept == {"item"} and not [what for what, _ in seen if what == "release"]
            assert json.loads(run.claims_file.read_text(encoding="utf-8"))["unsent"] == ["item"]
            if len(waited) == 40:
                git(mine, "remote", "set-url", "origin", address)

    run.clock = SimpleNamespace(now=lambda: 1_800_000_000.0, sleep=sleep)
    assert run._loop() == 0
    assert len(waited) >= 40 and "could not be fetched from" in waited[0]
    assert run.status["pushProblem"] is None and not run.kept and ("release", True) in seen
    assert "new.py" in git(upstream, "ls-tree", "--name-only", "main")


def test_a_stop_ends_the_wait_and_the_next_start_pushes_first(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    address = git(mine, "remote", "get-url", "origin").strip()

    def work(spec):
        (mine / "new.py").write_text("y = 1\n")
        git(mine, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
        return done()

    run = _loop_run(tmp_path, monkeypatch, mine, [work])
    run.clock = SimpleNamespace(now=lambda: 1_800_000_000.0,
                                sleep=lambda seconds: run.status.get("pushProblem") and run.stop_file.write_text(""))
    assert run._loop() == 0
    assert run.claimed == run.kept == {"item"} and run.ended_by == "stop"
    # What the next start reads: the item is not let go of, by it or by the runner.
    released = []
    monkeypatch.setattr(loop, "_run_tracker", lambda tracker, env, *args: released.append(args) or subprocess.CompletedProcess(args, 0, b"", b""))
    held = json.loads(run.claims_file.read_text(encoding="utf-8"))
    loop.write_json(run.claims_file, dict(held, handles=["item", "dead"]))
    assert loop.release_left(run.loop_dir) == ["dead"] and released == [("release", "dead")]
    assert loop.unsent_left(run.loop_dir) == {"item"}

    git(mine, "remote", "set-url", "origin", address)
    (tmp_path / "again").mkdir()
    # Claimed, by this very loop: no reason to leave its commit to another.
    again = bare_run(tmp_path / "again", monkeypatch, mine, [], {"item": dict(ITEM, stage="testing", working="true")}, push=True)
    again.worktrees = again.loop_dir / "sync"
    again.claimed, again.kept = {"item"}, {"item"}
    seen = _watched(again, upstream, mine)
    assert again._loop() == 0
    assert seen[0] == ("release", True) and seen[1] == ("finish", False) and not again.kept
    assert "new.py" in git(upstream, "ls-tree", "--name-only", "main")


def test_the_owners_changes_in_the_way_stop_the_loop_with_what_to_do(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    run = _loop_run(tmp_path, monkeypatch, mine, [])
    run.at_work_in = lambda repo: None
    assert run._loop() == 1 and not run.specs and not run.claimed
    text = "\n".join(run.lines)
    assert "owner.txt" in text and "item is not begun" in text and "git stash -u" in text


def test_another_projects_session_in_the_way_is_waited_for(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "owner.txt").write_text("another session's work\n", encoding="utf-8", newline="\n")
    run = _loop_run(tmp_path, monkeypatch, mine, [_work(mine)])
    run.at_work_in = lambda repo: "beside"
    # It is done meanwhile.
    run.clock = SimpleNamespace(now=lambda: 1_800_000_000.0, sleep=lambda seconds: git(mine, "checkout", "-q", "--", "owner.txt"))
    assert run._loop() == 0 and len(run.specs) == 1
    assert "beside is at work there" in "\n".join(run.lines)


def test_which_loop_is_at_work_in_a_repository(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    run = _loop_run(tmp_path, monkeypatch, mine, [])
    monkeypatch.setattr(config, "paths", lambda: SimpleNamespace(data=tmp_path / "data"))
    loops = [SimpleNamespace(name=name, project=project, repos={"r": str(repo)})
             for name, project, repo in (("proj", "proj", mine), ("far", "far", theirs), ("beside", "side", mine))]
    run.loop, run.machine = loops[0], SimpleNamespace(settings=SimpleNamespace(loops=loops))
    loop.write_json(loop.loop_dir("side", "beside") / "status.json", {"item": "x"})
    assert run.at_work_in(mine) is None
    with loop.file_lock(loop.lock_path("side", "beside")):
        assert run.at_work_in(mine) == "beside" and run.at_work_in(theirs) is None
        loop.write_json(loop.loop_dir("side", "beside") / "status.json", {"item": None})
        assert run.at_work_in(mine) is None


@pytest.mark.parametrize("fails,ends", [(2, 0), (9, 1)])
def test_a_claim_that_fails_is_asked_for_again(world, tmp_path, monkeypatch, fails, ends):
    upstream, mine, theirs = world
    run = _loop_run(tmp_path, monkeypatch, mine, [_work(mine)])
    claim, asked = run.claim, []
    run.tracker_said = "the server cannot be reached"
    run.claim = lambda *args: claim(*args) if len(asked) == fails else asked.append(args)
    assert run._loop() == ends
    assert len(run.specs) == (ends == 0) and "the server cannot be reached" in "\n".join(run.lines)
