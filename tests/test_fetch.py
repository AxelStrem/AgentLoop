"""tracker.py fetch (item feedback-files): a plain file kept beside the tracker, saved for a session
to read, on a tracker served by overseer-server on loopback as test_quick_add serves it. Skipped
where no overseer-server is found, but for what is refused without asking one."""
import gzip
import io
import urllib.error
from pathlib import Path

import pytest

from test_quick_add import served, tool  # noqa: F401 - served is the fixture

from test_tracker import tracker

STATE = '{"at": [1, 2], "name": "Zoë"}\n'.encode("utf-8")


def _keep(served, path, data):
    """A file as the server keeps it: in tools/<document>/ beside the document (its API.md)."""
    file = served.root / "agent" / "tools" / "proj" / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    folder = tmp_path / "scratch"
    monkeypatch.setenv("AGENT_SCRATCH", str(folder))
    return folder


class Kept:
    """A tracker whose server gives `data` for any path, or fails the test when it is None."""
    name, project = "agent/proj.os", "proj"

    def __init__(self, data=None):
        self.data, self.server = data, self

    def kept_file(self, name, path):
        assert self.data is not None, "the server was asked"
        return self.data


def _refused(t, path):
    with pytest.raises(SystemExit) as stop:
        tracker.fetch(t, type("A", (), {"path": path})())
    return str(stop.value)


def test_a_file_is_saved_as_it_is_kept_and_again_when_replaced(served, scratch):
    for data in (STATE, b"\x00\xff\r\n"):
        _keep(served, "feedback/one/state.json", data)
        done = tool(served, "fetch", "feedback/one/state.json", scratch=scratch)
        assert done.returncode == 0, done.stderr
        here = Path(done.stdout.strip())
        assert here == (scratch / "tracker-files/proj/feedback/one/state.json").resolve()
        assert here.read_bytes() == data


def test_a_gz_file_is_unpacked(served, scratch):
    _keep(served, "feedback/one/tree.json.gz", gzip.compress(STATE))
    done = tool(served, "fetch", "feedback/one/tree.json.gz", scratch=scratch)
    assert done.returncode == 0, done.stderr
    here = Path(done.stdout.strip())
    assert here.name == "tree.json" and here.read_bytes() == STATE
    assert [f.name for f in here.parent.iterdir()] == ["tree.json"]


def test_a_missing_file_is_said_in_one_sentence(served, scratch):
    done = tool(served, "fetch", "feedback/none.json", scratch=scratch)
    assert done.returncode != 0
    assert done.stderr.strip() == "the server keeps no file feedback/none.json beside agent/proj.os"
    assert not scratch.exists()


@pytest.mark.parametrize("path", ["", "../proj.os", "a/../../b", "/etc/passwd", "C:/x", "a\\b", "a//b", "./a", "a/", "a\nb"])
def test_a_path_that_leads_elsewhere_is_refused_before_the_server_is_asked(path, scratch):
    assert "no path of a file" in _refused(Kept(), path)
    assert not scratch.exists()


def test_a_gz_file_that_is_broken_or_too_large_is_refused(scratch, monkeypatch):
    whole = gzip.compress(STATE * 50)
    for broken in (b"not gzip", whole[:-12], whole[:12] + b"\xff\xff\xff" + whole[15:]):
        assert "not whole gzip" in _refused(Kept(broken), "a.gz")
    monkeypatch.setattr(tracker, "UNPACKED_MOST_BYTES", 100)
    assert "too large to unpack" in _refused(Kept(whole), "a.gz")
    assert not scratch.exists()


def test_a_server_without_the_route_is_told_from_a_missing_file(tmp_path, monkeypatch):
    key = tmp_path / "key"
    key.write_text("k", encoding="utf-8")

    def bare(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, io.BytesIO(b""))
    monkeypatch.setattr(tracker.urllib.request, "urlopen", bare)
    with pytest.raises(SystemExit) as stop:
        tracker.Server("http://127.0.0.1:1", key).kept_file("agent/proj.os", "a.json")
    assert "too old" in str(stop.value)
