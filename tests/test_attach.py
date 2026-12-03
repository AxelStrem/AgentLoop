"""tracker.py attach (item attach-sound): a picture or a sound kept with the tracker, on a tracker
served by overseer-server on loopback as test_quick_add serves it. A sound comes back as a path the
page plays, a comment playing it is not taken for a voice message, and a file attach cannot keep is
refused before anything is sent. Skipped where no overseer-server is found."""
import json
import struct
import wave
import zlib

from test_quick_add import served, shown, tool  # noqa: F401 - served is the fixture

from test_tracker import tracker


def _wav(path, seconds=0.1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\0\0" * int(8000 * seconds))
    return path


def _png(path):
    chunk = lambda kind, data: (struct.pack(">I", len(data)) + kind + data
                                + struct.pack(">I", zlib.crc32(kind + data)))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"\0\0")) + chunk(b"IEND", b""))
    return path


def test_a_sound_is_kept_and_played_but_never_waits_for_a_transcript(served, tmp_path):
    done = tool(served, "attach", str(_wav(tmp_path / "patch.wav")))
    assert done.returncode == 0, done.stderr
    path = done.stdout.strip()
    assert path.startswith("sounds/proj/") and path.endswith(".wav") and tracker.is_sound(path)
    kept = served.root / "agent" / path
    assert kept.read_bytes() == (tmp_path / "patch.wav").read_bytes()
    note = tmp_path / "note.md"
    note.write_text(f"The patch, rendered:\n\n![the patch]({path})\n", encoding="utf-8")
    assert tool(served, "note", "alpha", f"@{note}").returncode == 0
    assert path in shown(served, "alpha")["comments"][-1]["body"]
    assert json.loads(tool(served, "sounds").stdout) == []


def test_a_picture_is_kept_as_before(served, tmp_path):
    done = tool(served, "attach", str(_png(tmp_path / "shot.png")))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip().startswith("images/proj/") and done.stdout.strip().endswith(".png")


def test_a_file_attach_cannot_keep_is_refused(served, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("not a picture", encoding="utf-8")
    done = tool(served, "attach", str(other))
    assert done.returncode != 0 and "no picture or sound" in done.stderr and ".wav" in done.stderr


def test_a_sound_over_the_limit_is_refused_before_it_is_sent(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tracker, "SOUND_MOST_BYTES", 100)

    class Nowhere:
        def bridge(self, *args):
            raise AssertionError("nothing is sent")

    t = type("T", (), {"name": "agent/proj.os", "server": Nowhere()})()
    try:
        tracker.attach(t, type("A", (), {"file": str(_wav(tmp_path / "long.wav"))})())
    except SystemExit as stop:
        assert "too large to keep" in str(stop) and "at most" in str(stop)
    else:
        raise AssertionError("a sound over the limit was kept")
