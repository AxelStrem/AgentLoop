"""A commit a repository's hook refuses is put to the session that made it, and tried again (item
commit-refused): on a bare Run, as test_resume drives its, in a real repository with a real hook."""
from pathlib import Path

import pytest

from agentloop import commits

from test_commits import LINT, committed, git, hook, make_repo
from test_resume import attempts, bare_run, done, record

ITEM = {"stage": "ready", "complexity": "medium", "points": 2}


def _run(tmp_path: Path, monkeypatch, sessions, script: str = LINT):
    repo = make_repo(tmp_path / "repo", {"code.py": "x\n", "owner.txt": "owner\n"})
    hook(repo, script)
    (repo / "owner.txt").write_text("the owner's\n", newline="\n")
    items = {"item": {"handle": "item", "title": "T", **ITEM}}
    folder = tmp_path / "run"
    folder.mkdir()
    run = bare_run(folder, monkeypatch, repo, [lambda spec, s=s: s(repo, items) for s in sessions], items)
    run.read_next = lambda *args: dict(items["item"]) if items["item"]["stage"] == "ready" else {"signal": "Nothing to work."}
    return run, repo


def _writes(text: str, answer: str = "COMMIT: item: did it"):
    def session(repo, items):
        (repo / "code.py").write_text(text, newline="\n")
        items["item"]["stage"] = "testing"
        return done(answer)
    return session


def test_the_session_puts_right_what_a_hook_refused_and_the_loop_goes_on(tmp_path, monkeypatch):
    run, repo = _run(tmp_path, monkeypatch, [_writes("BAD\n"), _writes("good\n", "Renamed it.")])
    assert run._loop() == 0, "\n".join(run.lines)
    first, fix = run.specs
    assert fix.resume and fix.session_id == first.session_id
    assert "BAD is not allowed" in fix.prompt and "code.py" in fix.prompt and "owner.txt" not in fix.prompt
    assert "hook" not in first.prompt
    # Committed under the message the session first gave, the owner's file left as it was.
    assert git(repo, "log", "-1", "--format=%s").startswith("item: did it") and committed(repo) == ["code.py"]
    assert (repo / "owner.txt").read_text() == "the owner's\n"
    assert [(a["kind"], a["to"]) for a in attempts(run)] == [("commit", "fixed"), ("build", "testing")]
    assert [c["repo"] for c in attempts(run)[1]["commits"]] == ["repo"]
    assert record(run) is None


def test_a_commit_refused_every_time_stops_the_loop_as_before(tmp_path, monkeypatch):
    run, repo = _run(tmp_path, monkeypatch, [_writes("BAD\n"), _writes("BAD 2\n"), _writes("BAD 3\n")])
    assert run._loop() == 1
    text = "\n".join(run.lines)
    assert len(run.specs) == 3 and "A commit failed. Stopping" in text and "BAD is not allowed" in text
    assert git(repo, "log", "--format=%s").split() == ["start"]
    # Kept for the next start to take up.
    assert record(run)["item"] == "item"


def test_a_session_that_cannot_put_it_right_is_not_asked_again(tmp_path, monkeypatch):
    run, repo = _run(tmp_path, monkeypatch, [_writes("BAD\n"), _writes("BAD\n", "UNFIXED: the hook is broken")])
    assert run._loop() == 1
    assert len(run.specs) == 2 and "the hook is broken" in "\n".join(run.lines)
    assert ("commit", "unfixed: the hook is broken") in [(a["kind"], a["to"]) for a in attempts(run)]


def test_a_kill_while_it_is_put_right_leaves_the_work_uncommitted(tmp_path, monkeypatch):
    def killed(repo, items):
        run.kill_file.write_text("")
        return _writes("good\n")(repo, items)

    run, repo = _run(tmp_path, monkeypatch, [_writes("BAD\n"), killed])
    run._loop()
    assert git(repo, "log", "--format=%s").split() == ["start"]
    assert "Stopped at once" in "\n".join(run.lines) and not run.kill_file.exists()


def test_a_loop_with_nobody_to_commit_as_stops_before_a_session(tmp_path, monkeypatch):
    run, repo = _run(tmp_path, monkeypatch, [])
    monkeypatch.setattr(commits, "nameless", lambda repos: list(repos))
    assert run._loop() == 1
    assert not run.specs and "user.email" in "\n".join(run.lines)
