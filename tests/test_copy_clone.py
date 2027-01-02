"""A copy of a loop gets clones of its own from the page (item copied-loop-waits-needs-clone): what
the page is told of where each repository is cloned from, a repository cloned for a loop there is
already, and what a loop kept from starting by another in its repository is told to do."""

import subprocess
import threading

import pytest

from agentloop import config, definition, loop, runner, server
from fake_accounts import own_workers
from test_read_definition import TRACKER, call, folder_of, serve_definition

def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


SERVER = "http://127.0.0.1:1"


@pytest.fixture
def made(tmp_path, monkeypatch):
    """A loop `game` in a clone of a bare repository, and `game-2`, a copy of it that places
    nothing itself, on a worker with no server of its own."""
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AGENTLOOP_CODE", str(tmp_path / "code"))
    seed = tmp_path / "seed"
    seed.mkdir()
    git(seed, "init", "-q", "-b", "main")
    (seed / "README.md").write_text("start\n", encoding="utf-8")
    git(seed, "add", "README.md")
    git(seed, "commit", "-q", "-m", "start")
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(seed), str(origin))
    first = tmp_path / "code" / "game"
    git(tmp_path, "clone", "-q", str(origin), str(first))
    key = tmp_path / "key.txt"
    key.write_text("k" * 20, encoding="utf-8")
    settings = config.empty_settings()
    settings["accounts"] += [{"name": "me", "claude": None}, {"name": "other", "claude": str(tmp_path / "other")}]
    settings["workers"] += own_workers("me", "other")
    settings["loops"] += [
        {"name": "game", "tracker": TRACKER, "worker": "me", "repos": {"game": str(first), "notes": str(first)},
         "overseer": {"server": SERVER, "keyFile": str(key)}},
        {"name": "game-2", "like": "game", "worker": "other"}]
    config.save_settings(settings, config.paths().settings)
    raw = {"description": "A game.", "repos": [{"name": "game", "url": str(origin)}, {"name": "notes"}],
           "places": [], "systems": None, "settings": {}}
    serve_definition(monkeypatch, {"raw": raw})
    page = server.Server(0, token="t" * 24)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    yield {"page": page, "raw": raw, "code": tmp_path / "code", "key": key}
    page.close()


@pytest.mark.parametrize("name", ["game", "game-2"])
def test_a_repository_is_cloned_for_a_loop_there_is(made, name):
    folder = made["code"] / "game-own"
    ask = {"repo": "game", "folder": str(folder)}
    assert call(made["page"], "POST", f"/api/loops/{name}/clone", ask) == (200, {"folder": str(folder), "cloned": True})
    assert (folder / "README.md").is_file()
    # Asked again, the clone that is there is used as it is.
    assert call(made["page"], "POST", f"/api/loops/{name}/clone", ask) == (200, {"folder": str(folder), "cloned": False})


def test_what_cannot_be_cloned_is_refused_on_its_field(made):
    full = made["code"] / "full"
    full.mkdir()
    (full / "mine.txt").write_text("mine", encoding="utf-8")

    def refused(name="game-2", repo="game", folder=str(made["code"] / "new")):
        status, said = call(made["page"], "POST", f"/api/loops/{name}/clone", {"repo": repo, "folder": folder})
        return status, said.get("field")

    assert refused(folder=str(full)) == (400, "repos.game")
    assert [p.name for p in full.iterdir()] == ["mine.txt"]
    assert refused(repo="notes") == (400, "repos.notes")
    assert refused(repo="nothing") == (400, "repos.nothing")
    assert refused(folder=" ") == (400, "repos.game")
    assert refused(folder="beside") == (400, "repos.game")
    assert refused(name="nobody")[0] == 404
    assert call(made["page"], "POST", "/api/loops/game/clone", {"repo": "game"})[1]["field"] == "folder"
    made["key"].unlink()
    assert refused() == (400, "worker")
    assert not (made["code"] / "new").exists()


def test_the_page_is_told_where_each_is_cloned_from_and_no_credentials(made):
    found = config.load_settings().loop("game-2")
    raw = dict(made["raw"], repos=[{"name": "game", "url": "https://user:secret@host.invalid/a/game.git", "branch": "dev"},
                                   {"name": "notes"}])
    definition.keep(folder_of(found), TRACKER, raw)
    status, said = call(made["page"], "GET", "/api/loops/game-2")
    assert status == 200
    assert said["definition"] == {"repos": ["game", "notes"], "places": [], "clones": made["code"].as_posix(),
                                  "addresses": {"game": {"url": "https://host.invalid/a/game.git", "branch": "dev"}}}
    assert "secret" not in str(said)


def test_a_loop_kept_out_by_another_in_its_repository_is_told_what_to_do(made, monkeypatch):
    found = config.load_settings().loop("game-2")
    definition.keep(folder_of(found), TRACKER, made["raw"])
    monkeypatch.setattr(loop, "alive_loops", lambda project, but=None: ["game"])
    assert runner.busy(found) == ("game is running in a repository it shares with this one: "
                                  "give this one a clone of its own, in Edit")
