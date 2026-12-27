"""A session's unfinished work put on a branch, out of the working tree, and brought back into a
clone (item held-items): the git part, in real repositories. When a loop does it is in
test_held_items.py."""
import subprocess
import sys
from pathlib import Path

import pytest

from agentloop import commits

from test_commits import git, lock, make_repo  # noqa: F401 - lock is a fixture

BRANCH = "agentloop/unfinished/item"


def shown(repo: Path, rev: str, path: str) -> str:
    return git(repo, "show", f"{rev}:{path}")


def test_the_sessions_changes_go_to_a_branch_and_the_owners_stay(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"owner.txt": "o\n", "mixed.txt": "m\n", "code.py": "x = 1\n", "gone.txt": "g\n"})
    (repo / "owner.txt").write_text("owner's\n")
    (repo / "mixed.txt").write_text("owner's\n")
    (repo / "staged.txt").write_text("staged by the owner\n")
    git(repo, "add", "staged.txt")
    before = commits.snapshot([repo], lock=lock)
    (repo / "code.py").write_text("x = 2\n")
    (repo / "gone.txt").unlink()
    (repo / "mixed.txt").write_text("owner's and the session's\n")
    (repo / "deep" / "er").mkdir(parents=True)
    (repo / "deep" / "er" / "new [1].bin").write_bytes(b"\0\1\2")
    git(repo, "add", "code.py")
    head = git(repo, "rev-parse", "HEAD").strip()

    [aside] = commits.set_aside(before, [repo], BRANCH, "item: unfinished", lock=lock)

    assert aside.branch == BRANCH and aside.base == head and not aside.stuck
    assert sorted(aside.files) == ["code.py", "deep/er/new [1].bin", "gone.txt"] and aside.mixed == ("mixed.txt",)
    assert git(repo, "status", "--porcelain").splitlines() == [" M mixed.txt", " M owner.txt", "A  staged.txt"]
    assert (repo / "code.py").read_text() == "x = 1\n" and (repo / "gone.txt").exists() and not (repo / "deep").exists()
    assert (repo / "mixed.txt").read_text() == "owner's and the session's\n"
    assert git(repo, "rev-parse", "HEAD").strip() == head
    assert shown(repo, aside.commit, "code.py") == "x = 2\n" and shown(repo, aside.commit, "mixed.txt") == "m\n"
    assert shown(repo, BRANCH, "mixed.txt") == "owner's and the session's\n"
    assert "gone.txt" not in git(repo, "ls-tree", "-r", "--name-only", BRANCH).split()


def test_a_clone_the_session_did_not_change_gets_no_branch(tmp_path, lock):
    one, two = make_repo(tmp_path / "one"), make_repo(tmp_path / "two")
    before = commits.snapshot([one, two], lock=lock)
    (two / "new.txt").write_text("n\n")
    asides = commits.set_aside(before, [one, two], BRANCH, "m", lock=lock)
    assert [aside.repo for aside in asides] == [two]
    assert not git(one, "branch", "--list", BRANCH)


def test_a_second_branch_of_an_item_has_a_number(tmp_path, lock):
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    names = []
    for text in ("one\n", "two\n"):
        (repo / "new.txt").write_text(text)
        names += [aside.branch for aside in commits.set_aside(before, [repo], BRANCH, "m", lock=lock)]
    assert names == [BRANCH, f"{BRANCH}-2"]


def test_a_merge_the_session_had_begun_is_kept_and_put_away(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"code.py": "x = 1\n", "other.py": "o\n"})
    git(repo, "checkout", "-q", "-b", "theirs")
    (repo / "code.py").write_text("x = 3\n")
    (repo / "theirs.py").write_text("t\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "theirs")
    git(repo, "checkout", "-q", "main")
    (repo / "code.py").write_text("x = 2\n")
    git(repo, "commit", "-qam", "ours")
    before = commits.snapshot([repo], lock=lock)
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "theirs"], capture_output=True)
    assert "UU code.py" in git(repo, "status", "--porcelain")
    [aside] = commits.set_aside(before, [repo], BRANCH, "m", lock=lock)
    assert git(repo, "status", "--porcelain") == ""
    assert not (repo / ".git" / "MERGE_HEAD").exists()
    assert "<<<<<<<" in shown(repo, BRANCH, "code.py") and shown(repo, BRANCH, "theirs.py") == "t\n"
    assert len(git(repo, "log", "-1", "--format=%P", aside.commit).split()) == 2


def test_a_file_taken_out_of_git_and_left_on_disk_keeps_what_it_holds(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"local.cfg": "theirs\n", "same.cfg": "same\n"})
    before = commits.snapshot([repo], lock=lock)
    git(repo, "rm", "-q", "--cached", "local.cfg", "same.cfg")
    (repo / ".gitignore").write_text("*.cfg\n")
    (repo / "local.cfg").write_text("mine\n")
    commits.set_aside(before, [repo], BRANCH, "m", lock=lock)
    assert shown(repo, BRANCH, "local.cfg") == "mine\n"
    assert "same.cfg" not in git(repo, "ls-tree", "-r", "--name-only", BRANCH).split()
    assert git(repo, "status", "--porcelain") == "" and (repo / "local.cfg").read_text() == "theirs\n"


def test_nothing_is_taken_out_when_the_branch_cannot_be_made(tmp_path, lock, monkeypatch):
    one, two = make_repo(tmp_path / "one"), make_repo(tmp_path / "two")
    before = commits.snapshot([one, two], lock=lock)
    for repo in (one, two):
        (repo / "new.txt").write_text("n\n")
    real = commits._git

    def failing(repo, *args, **more):
        if repo == two and args[0] == "commit-tree":
            return subprocess.CompletedProcess(["git", "-C", str(repo), *args], 128, b"", b"fatal: No space left on device\n")
        return real(repo, *args, **more)

    monkeypatch.setattr(commits, "_git", failing)
    with pytest.raises(commits.NotSetAside, match="No space left"):
        commits.set_aside(before, [one, two], BRANCH, "m", lock=lock)
    assert (one / "new.txt").exists() and (two / "new.txt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file from being deleted")
def test_a_file_held_open_is_named(tmp_path, lock, monkeypatch):
    monkeypatch.setattr(commits, "TAKE_OUT_TRIES", 2)
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    (repo / "held.txt").write_text("h\n")
    (repo / "free.txt").write_text("f\n")
    with open(repo / "held.txt"):
        [aside] = commits.set_aside(before, [repo], BRANCH, "m", lock=lock)
    assert aside.stuck == ("held.txt",) and not (repo / "free.txt").exists()
    assert shown(repo, BRANCH, "held.txt") == "h\n"


@pytest.mark.parametrize("crlf", ["false", "true"])
def test_it_is_brought_back_in_another_clone_that_moved_on(tmp_path, lock, crlf):
    first = make_repo(tmp_path / "repo", {"code.py": "a\nb\nc\nd\ne\nf\ng\nh\n", "gone.txt": "g\n", "other.txt": "o\n"})
    second = tmp_path / "second"
    git(tmp_path, "clone", "-q", "-c", f"core.autocrlf={crlf}", str(first), str(second))
    git(second, "config", "user.name", "T")
    git(second, "config", "user.email", "t@example.com")
    before = commits.snapshot([first], lock=lock)
    (first / "code.py").write_bytes(b"a\nb\nc\nd\ne\nf\ng\nH\n")
    (first / "gone.txt").unlink()
    (first / "new.bin").write_bytes(bytes(range(256)))
    [aside] = commits.set_aside(before, [first], BRANCH, "m", lock=lock)
    (second / "other.txt").write_text("moved on\n")
    git(second, "commit", "-qam", "moved on")

    assert commits.bring_back(second, first, aside.base, aside.commit, lock=lock) is None
    end = b"\r\n" if crlf == "true" else b"\n"
    assert (second / "code.py").read_bytes() == b"a\nb\nc\nd\ne\nf\ng\nH\n".replace(b"\n", end)
    assert (second / "new.bin").read_bytes() == bytes(range(256)) and not (second / "gone.txt").exists()
    assert git(second, "status", "--porcelain").splitlines() == [" M code.py", " D gone.txt", "?? new.bin"]


def test_none_of_it_is_when_a_part_does_not_apply(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"code.py": "x = 1\n"})
    before = commits.snapshot([repo], lock=lock)
    (repo / "code.py").write_text("x = 2\n")
    (repo / "new.py").write_text("n\n")
    [aside] = commits.set_aside(before, [repo], BRANCH, "m", lock=lock)
    (repo / "code.py").write_text("x = 5\n")
    git(repo, "commit", "-qam", "moved on")
    why = commits.bring_back(repo, repo, aside.base, aside.commit, lock=lock)
    assert why and "code.py" in why
    assert git(repo, "status", "--porcelain") == ""
