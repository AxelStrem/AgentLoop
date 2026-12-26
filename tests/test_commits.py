import subprocess
from pathlib import Path

import pytest

from agentloop import commits


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def make_repo(path: Path, files: dict[str, str] | None = None) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.name", "Test")
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "core.autocrlf", "false")
    for name, text in (files or {"README.md": "readme\n"}).items():
        (path / name).parent.mkdir(parents=True, exist_ok=True)
        (path / name).write_text(text, encoding="utf-8", newline="\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "start")
    return path.resolve()


def committed(repo: Path) -> list[str]:
    return git(repo, "show", "--name-only", "--no-renames", "--format=", "HEAD").split()


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    return tmp_path / "state" / "commit.lock"


def test_only_the_sessions_own_files_are_committed(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"owner.txt": "owner\n", "mixed.txt": "mixed\n", "gone.txt": "gone\n", "old.txt": "old\n"})
    (repo / "owner.txt").write_text("owner's\n")
    (repo / "mixed.txt").write_text("owner's\n")
    (repo / "staged.txt").write_text("staged by the owner\n")
    git(repo, "add", "staged.txt")
    before = commits.snapshot([repo], lock=lock)
    assert set(before[repo]) == {"owner.txt", "mixed.txt", "staged.txt"}

    (repo / "mixed.txt").write_text("owner's and the agent's\n")
    (repo / "new.txt").write_text("the agent's\n")
    (repo / "gone.txt").unlink()
    (repo / "old.txt").rename(repo / "renamed.txt")
    result = commits.commit_session(before, "item: what changed", [repo], lock=lock)

    assert result.ok
    assert sorted(committed(repo)) == ["gone.txt", "new.txt", "old.txt", "renamed.txt"]
    assert git(repo, "log", "-1", "--format=%s").strip() == "item: what changed"
    # The owner's work is where it was: changed, the staged file still staged.
    status = git(repo, "status", "--porcelain")
    assert " M owner.txt" in status and " M mixed.txt" in status and "A  staged.txt" in status
    # The file changed both before and during the session is left, and said to be.
    assert "mixed.txt" in result.said[0]
    assert [c["repo"] for c in result.commits] == ["repo"]


def test_files_taken_away_with_git_rm_and_git_mv_are_committed_with_the_new_ones(tmp_path, lock):
    # A session that removes and moves files through git leaves the old names in neither the
    # folder nor the index: adding them was refused, and the new files beside them went with it.
    repo = make_repo(tmp_path / "repo", {"bg/old.gd": "old\n", "bg/tiles/tile.gd": "tile\n", "keep.txt": "keep\n"})
    (repo / "staged.txt").write_text("staged by the owner\n")
    git(repo, "add", "staged.txt")
    before = commits.snapshot([repo], lock=lock)

    git(repo, "rm", "-q", "bg/old.gd")
    (repo / "bg" / "themes").mkdir()
    git(repo, "mv", "bg/tiles/tile.gd", "bg/themes/tile.gd")
    (repo / "bg" / "director.gd").write_text("new\n")
    result = commits.commit_session(before, "item: what changed", [repo], lock=lock)

    assert result.ok, result.said
    assert sorted(committed(repo)) == ["bg/director.gd", "bg/old.gd", "bg/themes/tile.gd", "bg/tiles/tile.gd"]
    assert git(repo, "status", "--porcelain") == "A  staged.txt\n"


def test_a_file_changed_before_and_left_as_it_was_says_nothing(tmp_path, lock):
    repo = make_repo(tmp_path / "repo")
    (repo / "README.md").write_text("owner's\n")
    before = commits.snapshot([repo], lock=lock)
    result = commits.commit_session(before, "m", [repo], lock=lock)
    assert result.ok and result.commits == [] and result.said == []


def test_each_repository_is_committed_on_its_own(tmp_path, lock):
    code = make_repo(tmp_path / "code")
    docs = make_repo(tmp_path / "docs", {"notes.md": "notes\n"})
    before = commits.snapshot([code, docs], lock=lock)
    (code / "a.py").write_text("x = 1\n")
    (docs / "notes.md").write_text("notes\nmore\n")
    result = commits.commit_session(before, "m", [code, docs], lock=lock)
    # No repository holds a tracker: each record says so, as the script's says of a code repository.
    assert [(c["repo"], c["tracker"]) for c in result.commits] == [("code", False), ("docs", False)]
    assert committed(code) == ["a.py"] and committed(docs) == ["notes.md"]




def test_a_session_whose_paths_overflow_a_command_line_is_committed(tmp_path, lock):
    # Windows refuses a command line over 32,767 characters (WinError 206): a session that wrote
    # a model's weights, a thousand files, crashed the loop in its commit.
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    folder = repo / ("weights_of_a_mesh_with_a_long_name_" * 3)
    folder.mkdir()
    names = [f"layer_{n:04}_of_the_network.bin" for n in range(500)]
    for name in names:
        (folder / name).write_text(name)
    assert sum(len(folder.name) + len(name) + 1 for name in names) > 32767

    result = commits.commit_session(before, "item: weights", [repo], lock=lock)

    assert result.ok, result.said
    assert len(committed(repo)) == 500
    assert git(repo, "status", "--porcelain") == ""


def hook(repo: Path, script: str, name: str = "pre-commit") -> None:
    path = repo / ".git" / "hooks" / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("#!/bin/sh\n" + script, encoding="utf-8", newline="\n")
    path.chmod(0o755)


# Refuses a commit that holds the word, saying where, as a linter does.
LINT = 'git diff --cached | grep -q "^+.*BAD" && { echo "code.py: BAD is not allowed"; exit 1; }\nexit 0\n'


def test_a_commit_a_hook_refuses_gives_its_output_and_can_be_tried_again(tmp_path, lock):
    first, second = make_repo(tmp_path / "first"), make_repo(tmp_path / "second")
    hook(second, LINT)
    before = commits.snapshot([first, second], lock=lock)
    (first / "a.txt").write_text("a\n", newline="\n")
    (second / "code.py").write_text("BAD\n", newline="\n")
    result = commits.commit_session(before, "item: it", [first, second], lock=lock)
    assert not result.ok and result.refused.repo == second and result.refused.files == ("code.py",)
    assert "BAD is not allowed" in result.refused.output and "BAD is not allowed" in result.said[-1]
    (second / "code.py").write_text("good\n", newline="\n")
    again = commits.commit_session(before, "item: it", [first, second], lock=lock).after(result)
    assert again.ok and again.refused is None
    # What the first go had committed already is in the record of both.
    assert [c["repo"] for c in again.commits] == ["first", "second"]
    assert committed(second) == ["code.py"]


def test_what_a_hook_reformatted_is_committed_without_asking(tmp_path, lock):
    repo = make_repo(tmp_path / "repo", {"owner.txt": "owner\n", "code.py": "x\n"})
    hook(repo, 'grep -q "  $" code.py || exit 0\nsed -i "s/ *$//" code.py\necho reformatted\nexit 1\n')
    (repo / "owner.txt").write_text("owner's\n", newline="\n")
    before = commits.snapshot([repo], lock=lock)
    (repo / "code.py").write_text("y   \n", newline="\n")
    result = commits.commit_session(before, "item: it", [repo], lock=lock)
    assert result.ok and result.refused is None, result.said
    assert git(repo, "show", "HEAD:code.py") == "y\n" and committed(repo) == ["code.py"]


def test_a_hook_that_never_settles_is_run_again_only_once(tmp_path, lock):
    repo = make_repo(tmp_path / "repo")
    hook(repo, "echo x >> new.txt\necho x >> .git/runs\nexit 1\n")
    before = commits.snapshot([repo], lock=lock)
    (repo / "new.txt").write_text("a\n", newline="\n")
    result = commits.commit_session(before, "item: it", [repo], lock=lock)
    assert not result.ok and result.refused
    assert (repo / ".git" / "runs").read_text().split() == ["x", "x"]


def test_an_index_held_for_a_moment_is_waited_for(tmp_path, lock, monkeypatch):
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    (repo / "new.txt").write_text("a\n", newline="\n")
    held = repo / ".git" / "index.lock"
    held.write_text("")
    waits = []
    monkeypatch.setattr(commits.time, "sleep", lambda s: waits.append(s) or (len(waits) == 2 and held.unlink()))
    assert commits.commit_session(before, "item: it", [repo], lock=lock).ok
    assert len(waits) == 2


def test_an_index_held_for_good_is_said_and_left(tmp_path, lock, monkeypatch):
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    (repo / "new.txt").write_text("a\n", newline="\n")
    held = repo / ".git" / "index.lock"
    held.write_text("")
    monkeypatch.setattr(commits, "INDEX_WAIT", 0)
    result = commits.commit_session(before, "item: it", [repo], lock=lock)
    assert not result.ok and result.refused is None and "index.lock" in result.said[-1]
    assert held.exists()


def test_the_reason_said_is_not_a_warning_about_line_endings(tmp_path, lock, monkeypatch):
    repo = make_repo(tmp_path / "repo")
    git(repo, "config", "core.autocrlf", "true")
    hook(repo, "echo 'line 3 is too long' >&2\nexit 1\n")
    before = commits.snapshot([repo], lock=lock)
    (repo / "new.txt").write_text("a\n", newline="\n")
    result = commits.commit_session(before, "item: it", [repo], lock=lock)
    assert result.said[-1].endswith("line 3 is too long")


def test_a_file_changed_in_line_endings_only_stops_nothing(tmp_path, lock):
    first, second = make_repo(tmp_path / "first"), make_repo(tmp_path / "second")
    git(first, "config", "core.autocrlf", "true")
    before = commits.snapshot([first, second], lock=lock)
    (first / "README.md").write_bytes(b"readme\r\n")
    (second / "new.txt").write_text("a\n", newline="\n")
    result = commits.commit_session(before, "item: it", [first, second], lock=lock)
    assert result.ok, result.said
    assert committed(second) == ["new.txt"]


def test_a_repository_with_nobody_to_commit_as_is_found_and_said(tmp_path, lock, monkeypatch):
    repo = make_repo(tmp_path / "repo")
    before = commits.snapshot([repo], lock=lock)
    assert commits.nameless([repo, tmp_path / "none"]) == []
    git(repo, "config", "--unset", "user.name")
    git(repo, "config", "--unset", "user.email")
    git(repo, "config", "user.useConfigOnly", "true")
    empty = tmp_path / "gitconfig"
    empty.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(empty))
    for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL"):
        monkeypatch.delenv(name, raising=False)
    assert commits.nameless([repo]) == [repo]
    (repo / "new.txt").write_text("a\n", newline="\n")
    result = commits.commit_session(before, "item: it", [repo], lock=lock)
    assert not result.ok and result.refused is None and "user.name" in result.said[-1]
