"""A loop's clones kept in step with their upstream (items git-sync, merge-conflicts, clean-replay-unchecked): the pull before
a session fast-forwards a clone that is only behind, leaves the owner's changes alone, and replays
and pushes the commits an earlier push left local - a conflict in that replay given to `resolve`,
and the loop stopped, the clone untouched, when it is not resolved. Driven in real git
repositories, an upstream and two clones of it, all on this machine; and on a bare Run, as
test_resume drives its, for the session the loop runs to resolve such a conflict."""
from pathlib import Path

import pytest

from agentloop import sync

from test_commits import git, make_repo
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


def _pull(mine: Path, tmp_path: Path, resolve, check=None):
    said = []
    stopped = sync.pull([mine], tmp_path / "sync", resolve, check or _never, lambda text, colour=None: said.append(text))
    return stopped, said


def _never(conflict):
    raise AssertionError("no conflict or check was expected")


def test_a_clone_only_behind_is_fast_forwarded(world, tmp_path):
    upstream, mine, theirs = world
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    stopped, said = _pull(mine, tmp_path, _never)
    assert stopped is None
    assert _head(mine) == _head(upstream, "main"), said
    assert any("pulled in mine" in line for line in said)


def test_the_owners_changes_in_a_file_the_pull_changes_are_left_alone(world, tmp_path):
    upstream, mine, theirs = world
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    (mine / "owner.txt").write_text("the owner's work\n", encoding="utf-8", newline="\n")
    was = _head(mine)
    stopped, said = _pull(mine, tmp_path, _never)
    assert stopped is None
    assert _head(mine) == was
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"
    assert any("not pulled" in line for line in said)


def test_commits_left_local_are_replayed_and_pushed_before_the_session(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "mine.txt", "mine\n", "mine")
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    stopped, said = _pull(mine, tmp_path, _never)
    assert stopped is None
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

    stopped, _ = _pull(mine, tmp_path, resolve)
    assert stopped is None and len(given) == 1
    assert _head(mine) == _head(upstream, "main")
    assert _upstream_file(upstream, "README.md") == "one\ntheirs\nmine\nthree\n"
    assert (mine / "README.md").read_text(encoding="utf-8") == "one\ntheirs\nmine\nthree\n"
    # The owner's uncommitted work rides along untouched.
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"


def test_an_unresolved_conflict_stops_and_leaves_the_clone_as_it_was(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
    was, there = _head(mine), _head(upstream, "main")
    stopped, _ = _pull(mine, tmp_path, lambda conflict: "not plain from the two sides")
    assert isinstance(stopped, sync.Stopped)
    assert stopped.repo == mine and stopped.files == ("README.md",) and stopped.why == "not plain from the two sides"
    assert _head(mine) == was and _head(upstream, "main") == there
    assert (mine / "README.md").read_text(encoding="utf-8") == "one\nmine\nthree\n"
    assert not (tmp_path / "sync" / "mine").exists()


def test_markers_left_in_a_resolution_stop_it(world, tmp_path):
    upstream, mine, theirs = world
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
    stopped, _ = _pull(mine, tmp_path, lambda conflict: None)
    assert isinstance(stopped, sync.Stopped) and "conflict markers" in stopped.why


# The loop

ITEM = {"handle": "item", "stage": "ready", "complexity": "low", "title": "T"}


def _loop_run(tmp_path, monkeypatch, mine, sessions):
    (tmp_path / "run").mkdir()
    run = bare_run(tmp_path / "run", monkeypatch, mine, sessions, {"item": dict(ITEM, stage="testing")}, push=True)
    run.worktrees = run.loop_dir / "sync"
    run.conflict = run.combined = None
    picks = [ITEM]
    run.read_next = lambda *args: dict(picks.pop(0)) if picks else {"signal": "Nothing to work."}
    return run


def _diverged(mine, theirs):
    _commit(mine, "README.md", "one\nmine\nthree\n", "mine")
    _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)


def test_the_loop_has_a_session_resolve_a_pulls_conflict_before_the_item(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    seen = {}

    def merge(spec):
        seen["claimed"] = set(run.claimed)
        worktree = tmp_path / "run" / "loop" / "sync" / "mine"
        (worktree / "README.md").write_text("one\ntheirs\nmine\nthree\n", encoding="utf-8", newline="\n")
        return done("MERGED: kept both lines")

    def work(spec):
        # The item's session starts from everyone's work, the conflict resolved.
        assert (mine / "README.md").read_text(encoding="utf-8") == "one\ntheirs\nmine\nthree\n"
        (mine / "new.py").write_text("y = 1\n")
        return done()

    run = _loop_run(tmp_path, monkeypatch, mine, [merge, work])
    assert run._loop() == 0
    first, second = run.specs
    assert "Before work on item begins" in first.prompt and "do not work on item itself" in first.prompt
    assert "README.md" in first.prompt and "MERGED:" in first.prompt and not first.resume
    assert second.session_id != first.session_id and "Before work on" not in second.prompt
    # Resolved before the item was claimed.
    assert seen["claimed"] == set()
    assert [(a["kind"], a["to"], a["session"]) for a in attempts(run)][0] == ("merge", "merged", first.session_id)
    # The session's own commit went up after it, on top of the resolved one.
    assert _head(mine) == _head(upstream, "main")
    assert "new.py" in git(mine, "show", "--name-only", "--format=", "HEAD")
    assert _upstream_file(upstream, "README.md") == "one\ntheirs\nmine\nthree\n"


def test_the_loop_stops_before_the_item_when_a_pulls_conflict_is_not_resolved(world, tmp_path, monkeypatch):
    upstream, mine, theirs = world
    _diverged(mine, theirs)
    was = _head(mine)
    run = _loop_run(tmp_path, monkeypatch, mine, [lambda spec: done("UNMERGED: both rewrote the same line")])
    assert run._loop() == 1
    assert len(run.specs) == 1 and not run.claimed
    assert _head(mine) == was
    text = "\n".join(run.lines)
    assert "could not be pushed" in text and "item is not begun" in text and "README.md" in text
    assert "both rewrote the same line" in text and run.specs[0].session_id in text
    assert [(a["kind"], a["to"]) for a in attempts(run)] == [("merge", "unmerged: both rewrote the same line")]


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
        # Another loop pushes a change to the same line while this session works.
        _commit(theirs, "README.md", "one\ntheirs\nthree\n", "theirs", send=True)
        (mine / "README.md").write_text("one\nmine\nthree\n", encoding="utf-8", newline="\n")
        return done()

    run = _loop_run(tmp_path, monkeypatch, mine, [work, lambda spec: done("UNMERGED: both rewrote the same line")])
    seen = _watched(run, upstream, mine)
    assert run._loop() == 1
    assert run.claimed == run.kept == {"item"}
    assert not [what for what, _ in seen if what == "release"]
    assert ("finish", True) not in seen
    assert "item stays claimed until this loop starts again" in "\n".join(run.lines)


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

    stopped, said = _pull(mine, tmp_path, _never, check)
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
    stopped, _ = _pull(mine, tmp_path, _never, lambda combined: None)
    assert stopped is None
    assert _head(mine) == _head(upstream, "main")
    assert git(mine, "log", "-1", "--format=%s").strip() == "widens count"


def test_a_failed_check_stops_and_leaves_the_clone_as_it_was(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    was, there = _head(mine), _head(upstream, "main")
    stopped, _ = _pull(mine, tmp_path, _never, lambda combined: "the tests fail")
    assert isinstance(stopped, sync.Stopped) and stopped.checked
    assert stopped.files == ("code.py",) and stopped.why == "the tests fail"
    assert _head(mine) == was and _head(upstream, "main") == there
    assert not (tmp_path / "sync" / "mine").exists()


def test_the_same_change_on_both_sides_is_not_checked(coded, tmp_path):
    upstream, mine, theirs = coded
    # Nothing is combined: the upstream has all that mine changed, and more besides.
    _called(mine, send=False)
    _called(theirs)
    _commit(theirs, "theirs.txt", "theirs\n", "theirs", send=True)
    stopped, _ = _pull(mine, tmp_path, _never)
    assert stopped is None and _head(mine) == _head(upstream, "main")


def test_no_check_is_run_when_the_owners_changes_keep_the_clone_where_it_is(coded, tmp_path):
    upstream, mine, theirs = coded
    _widened(mine)
    _commit(theirs, "owner.txt", "theirs\n", "theirs", send=True)
    _called(theirs)
    _write(mine / "owner.txt", "the owner's work\n")
    was = _head(mine)
    stopped, said = _pull(mine, tmp_path, _never)
    assert stopped is None and _head(mine) == was
    assert (mine / "owner.txt").read_text(encoding="utf-8") == "the owner's work\n"
    assert any("not pushed" in line for line in said)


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

    stopped, said = _pull(mine, tmp_path, _never, check)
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

    stopped, _ = _pull(mine, tmp_path, resolve, lambda combined: given.append(combined.files))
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


def test_the_loop_checks_a_pulls_replay_before_the_item_and_stops_if_it_fails(coded, tmp_path, monkeypatch):
    upstream, mine, theirs = coded
    _widened(mine)
    _called(theirs)
    was, there = _head(mine), _head(upstream, "main")
    claimed = []

    def check(spec):
        claimed.append(set(run.claimed))
        return done("UNMERGED: the call needs a gap nobody chose")

    run = _loop_run(tmp_path, monkeypatch, mine, [check])
    assert run._loop() == 1
    assert claimed == [set()] and not run.claimed and len(run.specs) == 1
    prompt = run.specs[0].prompt
    assert not run.specs[0].resume and "Before work on item begins" in prompt and "do not work on item itself" in prompt
    assert _head(mine) == was and _head(upstream, "main") == there
    text = "\n".join(run.lines)
    assert "did not pass its check: the call needs a gap nobody chose" in text and "item is not begun" in text
    assert "repair what the two sides broke together" in text and run.specs[0].session_id in text
    assert [(a["kind"], a["to"]) for a in attempts(run)] == [("merge", "unchecked: the call needs a gap nobody chose")]
