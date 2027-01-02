"""The Godot plugin that files a report from inside a running game (item godot-overlay,
godot/addons/agentloop_feedback): Godot runs a small project of its own, fixtures/godot, with
--headless, whose script presses the overlay's keys and buttons, and the report goes to
overseer-server on loopback, as test_quick_add serves it. Skipped where no Godot is found:
AGENTLOOP_GODOT names it, else PATH. CI has a job that runs these on the official builds."""
import array
import http.server
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_quick_add import RECORDED, TYPED, served, tool  # noqa: F401 - served is the fixture

HERE = Path(__file__).resolve().parent
ADDON = HERE.parent / "godot" / "addons" / "agentloop_feedback"


@pytest.fixture
def game(tmp_path):
    """The project with the plugin in it, and what runs a scenario of its main.gd."""
    named = os.environ.get("AGENTLOOP_GODOT")
    if named and not Path(named).is_file():
        pytest.fail("AGENTLOOP_GODOT names no file")
    program = named or shutil.which("godot")
    if not program:
        pytest.skip("no Godot: set AGENTLOOP_GODOT")
    project = tmp_path / "game"
    shutil.copytree(HERE / "fixtures" / "godot", project)
    shutil.copytree(ADDON, project / "addons" / "agentloop_feedback")
    home = tmp_path / "home"
    home.mkdir()
    # Godot's settings and user folders, on each system.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OVERSEER_", "AGENT", "GAME_"))}
    env.update({k: str(home) for k in ("HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "APPDATA", "LOCALAPPDATA")})

    def run(*args, engine=(), **more):
        done = subprocess.run([program, "--headless", *engine, "--path", str(project), *(["--", *args] if args else [])],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", env={**env, **more},
                              stdin=subprocess.DEVNULL, timeout=90)
        said = done.stdout + done.stderr
        results = [json.loads(line[7:]) for line in done.stdout.splitlines() if line.startswith("RESULT ")]
        assert results, said
        return SimpleNamespace(results=results, result=results[0], said=said)

    return SimpleNamespace(run=run, project=project, home=home)


def _clean(run, cut_off=False):
    """What the scenario found, once the engine has complained of nothing. `cut_off`: the game ends while a coroutine of
    a contributor awaits another. Godot before 4.7 never frees such a pair, and says at exit that their scripts are
    still in use. That does no harm, and the plugin could only prevent it by waking them in a game that is ending. It
    can go once 4.7 is the oldest Godot supported."""
    said = run.said
    version = re.search(r"^Godot Engine v(\d+)\.(\d+)", said, re.M)
    assert version, said
    if cut_off and (int(version[1]), int(version[2])) < (4, 7):
        said = re.sub(r"^ERROR: \d+ resources still in use at exit", "", said, flags=re.M)
    assert "SCRIPT ERROR" not in said and "ERROR:" not in said, run.said
    return run.result


def _filed(served):
    """The requests a loop would file, but for those the tracker had already."""
    done = tool(served, "inbox")
    assert done.returncode == 0, done.stderr
    return [r for r in json.loads(done.stdout)["requests"] if r["text"] and r["added"] not in (TYPED, RECORDED)]


def _server(served):
    """The test server's address, and the file of the key the fixture made up for it."""
    return served.env["OVERSEER_URL"], str(served.tmp / "agent.key")


def test_a_report_is_filed_with_words_pictures_and_facts(served, game):
    run = game.run("report", *_server(served), "draw", GAME_REVISION="abc123 + local changes")
    result = _clean(run)
    assert result["paused"] and result["asked_settings"]
    # Typing goes to the overlay and not to the game.
    assert result["typed"].lower() == "x" and result["keys_seen"] == 0
    assert result["lines"] == 4 and result["after_undo"] == 3
    # A key pasted where its file belongs is refused, and kept nowhere.
    assert "not the key itself" in result["pasted"]
    assert result["said"] == "" and not result["open"]
    assert not result["paused_after"]

    [request] = _filed(served)
    assert request["owner"] == "agent"
    text = request["text"]
    # The words are first, and as they were typed: only a part's own text has places for files.
    assert text.startswith('The sun is "too big".\nMake it smaller {{screenshot.webp}}\n\n![the game, with')
    pictures = re.findall(r"!\[[^\]]*\]\((images/proj/[^)]+\.webp)\)", text)
    assert len(pictures) == 2
    marked, clean = ((served.root / "agent" / p).read_bytes() for p in pictures)
    assert marked != clean and all(p[:4] == b"RIFF" and p[8:12] == b"WEBP" for p in (marked, clean))
    assert "- scene: `res://main.tscn`" in text and "- commit: abc123 + local changes" in text
    assert "- engine: Godot 4." in text

    key = Path(_server(served)[1]).read_text(encoding="utf-8")
    kept = [f.read_text(encoding="utf-8", errors="replace") for f in game.home.rglob("settings.cfg")]
    assert len(kept) == 1 and "agent.key" in kept[0]
    assert key not in kept[0] and "osk_" not in kept[0] and key not in run.said and key not in text


def test_a_report_with_nothing_drawn_has_the_clean_picture_only(served, game):
    assert _clean(game.run("report", *_server(served)))["said"] == ""
    [request] = _filed(served)
    assert request["text"].count("](images/proj/") == 1


def test_a_part_adds_a_section_and_a_file_that_fetch_reads(served, game):
    assert _clean(game.run("contributor", *_server(served)))["said"] == ""
    [request] = _filed(served)
    path = re.search(r"The state: `tracker.py fetch (feedback/[\w-]+/state\.txt\.gz)`", request["text"]).group(1)
    assert request["text"].index("The state:") < request["text"].index("Sent from inside the game:")
    done = tool(served, "fetch", path)
    assert done.returncode == 0, done.stderr
    assert Path(done.stdout.strip()).read_text(encoding="utf-8") == "as it was"


def _fetched(served, text, name):
    """A file of the report's, as an agent reads it by the command in the text."""
    path = re.search(rf"`tracker.py fetch (feedback/[\w-]+/{re.escape(name)})`", text).group(1)
    done = tool(served, "fetch", path)
    assert done.returncode == 0, done.stderr
    return Path(done.stdout.strip()).read_text(encoding="utf-8")


def test_nodes_pointed_at_and_the_engines_errors_are_in_the_report(served, game):
    run = game.run("pick", *_server(served))
    result = run.result
    assert "said" in result, run.said
    assert result["said"] == "" and result["hint"] and result["asked"] and result["lines_drawn"] == 0
    # What is in front comes first; the room, whose box holds the camera, after the wall; and what draws
    # nothing itself last. Nothing hidden, faded, clipped or of the plugin's own is there.
    behind = ["Wall", "Room", "Whole"]
    assert result["crate"] == ["Crate", *behind, "Inside"]  # the last is still listed, as it was chosen
    assert result["bar"] == ["Bar", "Crate", *behind, "Inside"]
    assert result["sprite"] == ["Sprite", *behind]
    assert result["beside_sprite"] == behind  # in the sprite's upright rectangle, but it is turned
    assert result["view"] == ["Ball", "Second", *behind]
    assert result["sign"] == ["Sign", "Second", *behind]
    assert result["dialog"] == ["Inside", *behind]
    # The crate's front is 5 away, 2 wide, and the picture 720 high at 75 degrees.
    assert result["outline"] == pytest.approx([546.2, 266.2, 733.8, 453.8], abs=0.5) and result["left"]

    [request] = _filed(served)
    text = request["text"]
    assert "- `/root/Main/Crate` (MeshInstance3D), from `res://main.tscn`, script `res://crate.gd`, in the groups `things`" in text
    assert "`health = 3.5`" in text and "/Interface/Whole/Bar` (ColorRect)" in text and "Inside" not in text
    # A backtick in a value would end the code it is in.
    assert "a 'crate'" in text and "x" * 100 not in text
    bar, crate = json.loads(_fetched(served, text, "picked.json.gz"))
    assert bar["path"] == "/root/Main/Interface/Whole/Bar" and bar["variables"] == {}
    assert crate["variables"]["health"] == 3.5 and crate["variables"]["never"] == "inf"
    assert len(crate["variables"]["many"]) == 51 and crate["variables"]["label"].endswith("of 1010 characters")
    assert crate["variables"]["rounds"] == [[[["[... 1 items]"]]]]

    # The script's error is the latest, and what came after the hotkey is not of that moment.
    errors = text[text.index("The engine's last errors"):]
    assert errors.index("res://crate.gd:") < errors.index("From a thread") < errors.index("The 'lamp' is broken` 3 times")
    assert "`res://main.gd:" in errors and "with 1 warning:" in errors
    log = _fetched(served, text, "log.txt.gz")
    assert "3 times] ERROR: The `lamp` is broken" in log and "WARNING: It gets dark" in log
    assert "SCRIPT ERROR: " in log and re.search(r"\[1\] pick \(res://main\.gd:\d+\)", log)
    assert "After it was opened" not in log + text


def _setting(game, *lines):
    """More of the plugin's settings in the project."""
    file = game.project / "project.godot"
    text = file.read_text(encoding="utf-8")
    tracker = 'tracker="agent/proj.os"\n'
    assert tracker in text
    file.write_text(text.replace(tracker, tracker + "".join(f"{line}\n" for line in lines)), encoding="utf-8")


def test_the_scene_tree_and_the_games_own_state_are_sent(served, game):
    _setting(game, 'state_function="res://moment.gd:state_of"', 'restore_command="tools/replay.sh <state> `date`"')
    assert _clean(game.run("snapshot", *_server(served))) == {"said": "", "open": False}
    [request] = _filed(served)
    text = request["text"]
    # Every digit is there, and the game was not paused yet.
    assert json.loads(_fetched(served, text, "state.json.gz")) == {
        "scene": "res://main.tscn", "at": 0.1 + 0.2, "more": {}, "paused": False}
    assert "\n```\ntools/replay.sh <state> `date`\n```\n" in text

    tree = json.loads(_fetched(served, text, "tree.json.gz"))
    nodes = {node["path"]: node for node in tree["nodes"]}
    assert tree["current_scene"] == "/root/Main" and not tree["paused"]
    assert len(nodes) == len(tree["nodes"]) == tree["nodes_written"] and tree["nodes_cut"] == 0
    assert f"{len(nodes)} nodes" in text
    assert nodes["/root/Main"]["scene_file"] == "res://main.tscn" and nodes["/root/Main"]["script"] == "res://main.gd"
    assert not any("AgentLoopFeedback" in path for path in nodes)
    crate = nodes["/root/Main/Crate"]
    assert crate["class"] == "MeshInstance3D" and crate["groups"] == ["things"] and crate["visible"]
    assert crate["transform"]["position"] == "(0.0, 0.0, -6.0)"
    # Of the moment of the hotkey. Objects, in a circle here, are named; lists are cut, and say so.
    assert crate["variables"]["health"] == 3.5 and crate["variables"]["friend"] == "<Node2D /root/Main>"
    assert nodes["/root/Main"]["changed"]["metadata/crate"] == "<MeshInstance3D /root/Main/Crate>"
    assert crate["variables"]["many"][-1] == "... cut, of 100 items"
    assert crate["variables"]["rounds"] == [[[["[... 1 items]"]]]]
    assert crate["changed"]["mesh"] == "<BoxMesh>" and "visible" not in crate["changed"]
    hidden = nodes["/root/Main/Hidden"]
    assert not hidden["visible"] and hidden["changed"]["visible"] is False and "variables" not in hidden
    assert "/root/Main/Second/View/Ball" in nodes or "/root/Main/Interface/Second/View/Ball" in nodes
    assert nodes["/root/Main/Crate/Flat"]["transform"]["scale"] == "(0.0, 0.0, 0.0)"


def test_a_scene_with_a_state_of_its_own_needs_no_setting(served, game):
    assert _clean(game.run("snapshot", *_server(served), "stateful"))["said"] == ""
    [request] = _filed(served)
    assert json.loads(_fetched(served, request["text"], "state.json.gz")) == {"level": 7}
    assert "opens it again" not in request["text"]


def test_a_state_given_as_text_is_sent_as_it_is(served, game):
    _setting(game, 'state_function="res://moment.gd:text_of"')
    assert _clean(game.run("snapshot", *_server(served)))["said"] == ""
    [request] = _filed(served)
    assert _fetched(served, request["text"], "state.json.gz") == "the state of Main"


@pytest.mark.parametrize("function, said, sent", [
    ("res://moment.gd:broken", r"gave nothing\. An error came while it was taken: `.+`, `res://moment\.gd:\d+` in `broken`", False),
    ("res://moment.gd:half", r"may be incomplete\. An error came while it was taken: .+ in `broken`", True),
    ("res://moment.gd:an_object", r"gave a Node2D, which is neither", False),
    ("res://moment.gd:for_a_number", r"gave nothing\. An error came while it was taken: ", False),
    ("res://moment.gd:not_static", r"`res://moment\.gd` has no static function `not_static`", False),
    ("res://nowhere.gd:state", r"`res://nowhere\.gd` is no script that loads", False),
    ("moment.gd", r"agentloop_feedback/state_function is not `res://<script>\.gd:<function>`", False),
])
def test_a_state_that_fails_is_said_and_the_report_goes(served, game, function, said, sent):
    _setting(game, f'state_function="{function}"', 'restore_command="open <state>"')
    result = game.run("snapshot", *_server(served)).result
    assert result == {"said": "", "open": False}
    [request] = _filed(served)
    text = request["text"]
    assert re.search("The game's own state .*" + said, text), text
    assert ("state.json.gz" in text) == ("open <state>" in text) == sent
    # It is the plugin that made it fail, so it is none of the engine's errors before the hotkey.
    assert "The engine's last errors" not in text
    assert json.loads(_fetched(served, text, "tree.json.gz"))["nodes"]


KEYS = ("screenshot", "drawing", "log", "tree", "state", "system")
OFF = dict.fromkeys(KEYS, False)
ON = dict.fromkeys(KEYS, True)


@pytest.fixture
def attach(served, game):
    """Runs the game anew with a state of its own, does the steps in its overlay and sends: what the scenario found,
    and the request's text."""
    _setting(game, 'state_function="res://moment.gd:state_of"', 'restore_command="tools/replay.sh <state>"')

    def sent(*steps):
        before = {r["added"] for r in _filed(served)}
        run = game.run("attach", *_server(served), *steps)
        assert "SCRIPT ERROR" not in run.said and run.result["said"] == "", run.said
        [request] = [r for r in _filed(served) if r["added"] not in before]
        return run.result, request["text"]

    return sent


def _has(text):
    return {"screenshot": "![the game](" in text, "drawing": "what I drew on it](" in text,
            "log": "The lamp is broken" in text and "log.txt.gz" in text,
            "tree": "tree.json.gz" in text, "state": "state.json.gz" in text and "tools/replay.sh" in text,
            "system": "Sent from inside the game:" in text and "- commit:" in text}


def test_with_nothing_ticked_or_drawn_a_report_is_the_words_alone(attach):
    result, text = attach()
    assert result["boxes"] == OFF and text == "Only this"
    # Without a picture there are no boxes for one, and nothing is said of it.
    result, text = attach("blind", "system=off")
    assert result["boxes"] == {k: False for k in ("log", "tree", "state", "system")} and text == "Only this"


def test_what_is_ticked_is_sent_and_stays_ticked(attach):
    # The first choice is made before there is a settings file, and setting the server afterwards keeps it.
    result, text = attach("screenshot=on", "state=on", "system=on")
    chosen = {**OFF, "screenshot": True, "state": True, "system": True}
    assert result["boxes"] == OFF and _has(text) == chosen
    assert text.count("](images/proj/") == 1 and "Without the drawing" not in text

    # Each run is the game started anew. System is unticked again.
    result, text = attach("screenshot=off", "system=off", "log=on", "tree=on")
    left = {**OFF, "log": True, "state": True, "tree": True}
    assert result["boxes"] == chosen and _has(text) == left
    result, text = attach("screenshot=on", "system=on", "dot")
    assert result["boxes"] == left and _has(text) == ON


def test_the_first_stroke_ticks_drawing_and_the_next_report_starts_without(attach):
    result, text = attach("screenshot=on", "log=on", "dot")
    assert result["drawing"] == [[False, True], [False, True], [True, False]]
    assert _has(text) == {**OFF, "screenshot": True, "drawing": True, "log": True}
    assert "Without the drawing" in text and text.count("](images/proj/") == 2
    # Within a game as in the next one: the other boxes are as they were left, and Drawing is off.
    remembered = {**OFF, "screenshot": True, "log": True}
    assert result["next"] == remembered and result["next_disabled"]
    result, text = attach("screenshot=off", "log=off")
    assert result["boxes"] == remembered and text == "Only this"

    # A dot alone sends the marked picture alone.
    result, text = attach("dot")
    assert _has(text) == {**OFF, "drawing": True}
    assert text.count("](images/proj/") == 1 and "Without the drawing" not in text


def test_undoing_all_unticks_drawing_and_unticking_it_holds(attach):
    result, text = attach("stroke", "stroke", "undo", "undo")
    assert result["drawing"] == [[True, False], [True, False], [True, False], [False, True]]
    assert text == "Only this"
    # An arrow or a circle is taken back and drawn anew at each move, which is not a new first stroke.
    result, text = attach("stroke", "drawing=off", "stroke", "arrow", "undo")
    assert result["drawing"] == [[True, False], *[[False, False]] * 4]
    assert text == "Only this"


def test_what_an_earlier_version_kept_is_not_read(attach):
    result, text = attach("old")
    assert result["boxes"] == OFF and text == "Only this"


def test_the_attach_boxes_share_a_line_in_smaller_text(game):
    _setting(game, 'state_function="res://moment.gd:state_of"')
    assert _clean(game.run("layout")) == {"boxes": 6, "lines": 1, "told": True, "text": 14, "box_text": 12, "engine": 16}


def test_the_trouble_of_a_state_goes_with_its_box(served, game):
    _setting(game, 'state_function="res://moment.gd:no_such_function"')
    run = game.run("attach", *_server(served), "tree=on")
    assert run.result["boxes"]["state"] is False and run.result["said"] == "", run.said
    [request] = _filed(served)
    assert "own state" not in request["text"] and "tree.json.gz" in request["text"]
    run = game.run("attach", *_server(served), "state=on")
    assert run.result["said"] == "", run.said
    assert "own state" in _filed(served)[-1]["text"]


def test_a_dump_that_grows_too_long_is_cut_and_says_so(game):
    result = _clean(game.run("crowd"))
    assert result["written"] == result["said"] and result["cut"] > 0 and result["last"]
    assert result["written"] + result["cut"] == result["all"]
    assert 4_000_000 <= result["length"] < 4_100_000 and f"({result['cut']:.0f} more were cut)" in result["text"]


def test_the_nearest_instance_of_a_multimesh_is_found(game):
    assert _clean(game.run("instances")) == {"post": [1, 3], "between": [], "over": [], "not_shown": []}


def _spoken(served):
    """The sound of the one report filed: its path in the tracker and its bytes."""
    [request] = _filed(served)
    [path] = re.findall(r"!\[transcribe\]\((sounds/proj/[^)]+)\)", request["text"])
    # First, so that what was said leads the item; and tracker.py names it for the loop to transcribe.
    assert request["text"].startswith("![transcribe](")
    assert [s["path"] if isinstance(s, dict) else s for s in request["sounds"]] == [path]
    return path, (served.root / "agent" / path).read_bytes()


def _recorded(result):
    assert result["wrong"] == "" and result["said"] == ""
    # The game stays paused, its own buses untouched, and nothing recorded is left on the disk.
    assert result["paused"] and result["muted"] and result["buses_added"] == 0 and result["files"] == []
    assert result["level"] > 0.5 and result["discarded"] and result["asked"] and result["listening"]
    assert 0.3 < result["short"] < 1.5 and 1.7 < result["length"] < 4
    assert result["time"] == f"0:0{int(result['length'])}"


def _wav(raw):
    with wave.open(io.BytesIO(raw)) as sound:
        assert (sound.getnchannels(), sound.getsampwidth(), sound.getframerate()) == (1, 2, 16000)
        samples = array.array("h", sound.readframes(sound.getnframes()))
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


def _is_the_tone(samples, rate):
    """500 Hz, at half of the left channel's loudness, as the right one is silent."""
    middle = samples[rate // 2:rate * 3 // 2]
    crossings = sum((a < 0) != (b < 0) for a, b in zip(middle, middle[1:]))
    assert abs(crossings - 1000) < 60 and 6500 < max(middle) < 9500


def test_a_voice_message_without_ffmpeg_is_a_small_wav(served, game):
    result = _clean(game.run("voice", *_server(served), PATH=""))
    if "WEBM" in result["note"]:
        pytest.skip("ffmpeg is in a folder where the plugin looks beside the PATH")
    _recorded(result)
    assert result["note"].startswith("WAV, ") and "With ffmpeg installed" in result["note"]
    path, raw = _spoken(served)
    samples = _wav(raw)
    assert path.endswith(".wav") and abs(len(samples) / 16000 - result["length"]) < 0.01
    _is_the_tone(samples, 16000)


def test_a_voice_message_with_ffmpeg_is_opus_in_webm(served, game, tmp_path):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("no ffmpeg")
    result = _clean(game.run("voice", *_server(served)))
    _recorded(result)
    assert result["note"].startswith("WEBM, ")
    path, raw = _spoken(served)
    assert path.endswith(".webm") and raw[:4] == b"\x1aE\xdf\xa3" and b"OpusHead" in raw
    # 32 kbit/s is what Opus aims at, not a cap: on a pure tone, as this is, it spends up to about 7000 bytes a second.
    # At the rate it takes when given none, the file would be over this.
    assert len(raw) < 7500 * result["length"]
    said = subprocess.run([ffmpeg, "-hide_banner", "-i", str(served.root / "agent" / path)],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL).stderr
    assert re.search(r"Audio: opus.*mono", said), said
    plain = tmp_path / "plain.wav"
    subprocess.run([ffmpeg, "-loglevel", "error", "-i", str(served.root / "agent" / path), "-ar", "16000", str(plain)],
                   check=True, stdin=subprocess.DEVNULL)
    samples = _wav(plain.read_bytes())
    assert abs(len(samples) / 16000 - result["length"]) < 0.1
    _is_the_tone(samples, 16000)


@pytest.mark.skipif(os.name == "nt", reason="its ffmpeg is a shell script")
def test_an_ffmpeg_that_fails_leaves_a_wav(served, game, tmp_path):
    broken = tmp_path / "ffmpeg"
    broken.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    broken.chmod(0o755)
    result = _clean(game.run("voice", *_server(served), str(broken)))
    _recorded(result)
    assert "ffmpeg could not compress it" in result["note"]
    path, raw = _spoken(served)
    assert path.endswith(".wav")
    _is_the_tone(_wav(raw), 16000)


def test_sending_ends_a_recording_and_closing_leaves_nothing_of_one(served, game):
    result = _clean(game.run("voice_at_once", *_server(served)))
    assert result == {"said": "", "encoding": True, "left": False, "files": [], "bus": -1}
    _spoken(served)


def test_a_microphone_that_gives_nothing_is_said(served, game):
    result = game.run("voice_silent", *_server(served)).result
    assert not result["off"] and result["at_first"] == ""
    assert "No sound comes from the microphone" in result["while"]
    # Nor is an empty recording sent for a report.
    assert "No sound comes from the microphone" in result["said"]
    assert result["again"] == "Say what it is about first."
    assert _filed(served) == []


def test_a_project_without_the_microphone_says_how_to_turn_it_on(served, game):
    file = game.project / "project.godot"
    file.write_text(file.read_text(encoding="utf-8").replace("driver/enable_input.editor=true", ""), encoding="utf-8")
    result = _clean(game.run("voice_silent", *_server(served)))
    assert result["off"] and "Turn On Voice Messages" in result["at_first"]


@pytest.fixture
def losing(served):
    """A way to the server that passes everything on, but drops its answer to the first append
    while `loses` is set. `asked` holds the route of each request, and `delay` is how many seconds it waits before each."""
    asked = []
    slow = SimpleNamespace(asked=asked, delay=0, loses=True)

    class Handler(http.server.BaseHTTPRequestHandler):
        def pass_on(self):
            asked.append(self.path.partition("?")[0])
            time.sleep(slow.delay)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or None
            request = urllib.request.Request(served.env["OVERSEER_URL"] + self.path, data=body, method=self.command, headers={
                k: v for k, v in self.headers.items() if k.lower() in ("authorization", "content-type")})
            try:
                with urllib.request.urlopen(request, timeout=10) as answer:
                    code, raw = answer.status, answer.read()
            except urllib.error.HTTPError as error:
                code, raw = error.code, error.read()
            if slow.loses and self.path.startswith("/v1/append") and asked.count("/v1/append") == 1:
                self.close_connection = True
                return
            self.send_response(code)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PUT = pass_on

        def log_message(self, *args):
            pass

    proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    slow.url = f"http://127.0.0.1:{proxy.server_port}"
    yield slow
    proxy.shutdown()
    proxy.server_close()


def test_trying_again_sends_nothing_twice(served, game, losing):
    result = _clean(game.run("retry", losing.url, _server(served)[1]))
    assert "could not be reached" in result["first"] and result["shown"] == result["first"]
    assert result["words"] == "Once only" and result["paused"]
    assert result["second"] == "" and not result["open"]
    assert losing.asked.count("/api/save_overseer_image") == 1 and losing.asked.count("/v1/append") == 1
    [request] = _filed(served)
    assert request["text"].startswith("Once only")


def test_reports_go_in_order_behind_the_game(served, game, losing):
    losing.delay = 0.3
    result = _clean(game.run("queue", losing.url, _server(served)[1]))
    # In the very frame of Send, though the server has answered nothing yet.
    assert result["one"] == {"open": False, "paused": False, "waiting": 1, "status": ""}
    assert result["two"] == {"open": False, "paused": False, "waiting": 2, "status": ""}
    # The first is not overtaken. It waits for a decision, and then for the next Send.
    assert "could not be reached" in result["failure"] and result["heading"].endswith(": One")
    assert result["held"] == [0, 1, True] and result["stays"] and result["later"] == [True, False, 2]
    assert result["three"].pop("status").startswith("An earlier report was not sent.")
    assert result["three"] == {"open": False, "paused": False, "waiting": 3}
    assert result["end"] == "" and result["arrived"] == 3 and result["files"] == []

    texts = [r["text"] for r in _filed(served)]
    assert [t.split("\n")[0] for t in texts] == ["One", "Two", "Three"]
    # Each has its own pictures and its own sound, none of them sent twice.
    marked, sounds = [], []
    for text in texts:
        [picture, _clean_one] = re.findall(r"\]\((images/proj/[^)]+)\)", text)
        [sound] = re.findall(r"!\[transcribe\]\((sounds/proj/[^)]+)\)", text)
        marked.append((served.root / "agent" / picture).read_bytes())
        sounds.append((served.root / "agent" / sound).stat().st_size)
    assert len(set(marked)) == 3
    assert sounds[0] < sounds[2] < sounds[1]
    assert losing.asked.count("/api/save_overseer_audio") == 3 and losing.asked.count("/v1/append") == 3


@pytest.fixture
def wrong_key(tmp_path):
    wrong = tmp_path / "wrong.key"
    wrong.write_text("osk_not_a_key_of_theirs", encoding="utf-8")
    return str(wrong)


def test_a_failure_does_not_come_up_over_the_next_report(served, game, losing, wrong_key):
    losing.delay, losing.loses = 0.5, False
    result = _clean(game.run("interrupted", losing.url, _server(served)[1], wrong_key))
    assert "does not accept the key" in result["failure"] and result["failure"] in result["status"]
    assert result["untouched"] and result["asked_anew"] and result["shown_after"]
    assert result["failure"] in result["told"] and result["again"] == result["failure"]
    # Thrown away at the second press, it lets the next one go.
    assert result["asks"] and result["end"] == "" and result["closed"]
    assert [r["text"].split("\n")[0] for r in _filed(served)] == ["Right"]


def test_a_key_is_corrected_where_the_failure_is_said(served, game, wrong_key):
    result = _clean(game.run("corrected", *_server(served), wrong_key))
    assert "does not accept the key" in result["first"] and "not the key itself" in result["pasted"]
    assert result["second"] == ""
    [request] = _filed(served)
    assert request["text"].startswith("With the right key")


def test_a_part_that_fails_late_or_never_answers_can_be_left_out(served, game):
    result = _clean(game.run("parts", *_server(served)), cut_off=True)
    assert result["refused"] == "Not like this." and result["open"]
    assert result["late"].startswith("The part broke.") and "not ready in time" in result["never"]
    assert result["late_again"] == result["never_again"] == ""
    late, never = (r["text"] for r in _filed(served))
    assert late.startswith("Without the part") and "\n\nThe part broke.\n\nSent from inside" in late
    assert never.startswith("Never whole") and "not ready in time.\n\nSent from inside" in never


def test_a_game_that_ends_while_it_sends_leaves_no_recording(served, game):
    assert _clean(game.run("ended", *_server(served)), cut_off=True) == {"at_work": 1}
    assert [f for f in game.home.rglob("*") if f.suffix in (".wav", ".webm")] == []


@pytest.fixture
def silent():
    """The address of a server that takes connections and never answers."""
    with socket.socket() as listening:
        listening.bind(("127.0.0.1", 0))
        listening.listen(20)
        yield f"http://127.0.0.1:{listening.getsockname()[1]}"


def _outbox(game):
    [folder] = [d for d in game.home.rglob("outbox") if d.is_dir()]
    return folder


def _kinds(files):
    return sorted(f.rpartition(".")[2] for f in files)


def _both_arrived(served):
    """The two reports of main.gd's unsent(), whole and in their order."""
    first, second = (r["text"] for r in _filed(served))
    assert first.split("\n")[0] == "The first" and second.split("\n")[0] == "The second"
    pictures = re.findall(r"!\[[^\]]*\]\((images/proj/[^)]+\.webp)\)", first)
    [sound] = re.findall(r"!\[transcribe\]\((sounds/proj/[^)]+)\)", first)
    assert len(pictures) == 2 and all((served.root / "agent" / p).read_bytes()[:4] == b"RIFF" for p in pictures)
    assert (served.root / "agent" / sound).stat().st_size > 1000
    assert json.loads(_fetched(served, first, "tree.json.gz"))["nodes"]


def test_what_was_not_sent_when_the_game_ended_is_sent_by_the_next(served, game, silent):
    key = Path(_server(served)[1])
    left = _clean(game.run("unsent", silent, str(key), "quit"))
    assert _kinds(left["files"]) == ["alive", "report", "report"] and _filed(served) == []
    # A game that quits says so, and the next need not wait to see that it is silent.
    assert _kinds(f.name for f in _outbox(game).iterdir()) == ["report", "report"]
    everything = {f: f.read_bytes() for f in game.home.rglob("*") if f.is_file()}
    assert not [f for f, raw in everything.items() if key.read_bytes() in raw]
    assert not [f for f, raw in everything.items() if f.parent == _outbox(game) and silent.encode() in raw]

    # Damaged ones, one of them cut short, are put aside and stop nothing, though they are the oldest.
    whole = next(_outbox(game).glob("*.report")).read_bytes()
    (_outbox(game) / "1-1_0000000000000001-aaaaaaaa.report").write_bytes(whole[:-10])
    (_outbox(game) / "1-1_0000000000000002-aaaaaaaa.report").write_bytes(b"")
    run = game.run("resumed", *_server(served), "40", "20")
    assert _clean(run) == {"failure": "", "arrived": 2, "others": False, "files": run.result["files"]}
    assert _kinds(run.result["files"]) == ["damaged", "damaged"] and "could not be read" in run.said
    _both_arrived(served)
    assert _clean(game.run("resumed", *_server(served), "2", "20"))["arrived"] == 0
    assert len(_filed(served)) == 2


def test_a_server_that_stops_reading_holds_up_no_frame(game, silent):
    result = _clean(game.run("stalled", silent))
    assert result["problem"] == "it took too long" and 2000 <= result["took"] < 5000
    assert result["longest_frame"] < 1000


def test_a_killed_games_reports_are_taken_over_once_it_is_silent(served, game, silent):
    left = game.run("unsent", silent, _server(served)[1], "kill").result
    assert _kinds(left["files"]) == ["alive", "report", "report"]
    [alive] = _outbox(game).glob("*.alive")
    before = sorted(f.name for f in _outbox(game).iterdir())
    os.utime(alive)
    held = _clean(game.run("resumed", *_server(served), "1.5", "20"))
    assert held == {"failure": "", "arrived": 0, "others": True, "files": held["files"]}
    assert sorted(held["files"]) == before and _filed(served) == []
    # It falls silent while the next game runs already, which looks again.
    os.utime(alive)
    assert _clean(game.run("resumed", *_server(served), "40", "3")) == {
        "failure": "", "arrived": 2, "others": False, "files": []}
    _both_arrived(served)


def test_a_report_whose_answer_was_lost_is_not_filed_again_by_the_next_game(served, game, losing):
    left = _clean(game.run("unsent", losing.url, _server(served)[1], "settle"))
    assert "could not be reached" in left["failure"] and _kinds(left["files"]) == ["alive", "report", "sent"]
    asked = list(losing.asked)
    assert asked.count("/v1/append") == 1
    assert _clean(game.run("resumed", losing.url, _server(served)[1], "40", "20")) == {
        "failure": "", "arrived": 1, "others": False, "files": []}
    # Nothing but the questions who it is, and whether the tracker has it.
    assert losing.asked[len(asked):] == ["/account/me", "/v1/node"]
    [request] = _filed(served)
    assert request["text"].startswith("The first")


def test_a_report_that_another_game_took_over_is_left_to_it(served, game):
    result = _clean(game.run("taken", *_server(served)))
    assert result["failed"] and result["end"] == "" and result["waiting"] == 0
    assert _kinds(result["files"]) == ["report"] and _filed(served) == []


def test_what_was_left_out_stays_out_in_the_next_game(served, game):
    result = _clean(game.run("left_out", *_server(served)))
    assert result["first"].startswith("The part broke.") and "could not be reached" in result["second"]
    assert _clean(game.run("resumed", *_server(served), "40", "20"))["arrived"] == 1
    [request] = _filed(served)
    assert request["text"].startswith("Decided") and "The part broke." in request["text"]


def test_a_wrong_key_is_said_and_the_report_stays(served, game, tmp_path):
    wrong = tmp_path / "wrong.key"
    wrong.write_text("osk_not_a_key_of_theirs", encoding="utf-8")
    run = game.run("report", _server(served)[0], str(wrong))
    assert run.result["failed"] and run.result["paused_after"] and not run.result["open"]
    assert "does not accept the key" in run.result["said"]
    assert "osk_not_a_key_of_theirs" not in run.said and _filed(served) == []


def test_closing_puts_the_game_back_and_asks_before_losing_words(game):
    assert _clean(game.run("cancel")) == {
        "opened": True, "empty_closed": True, "still_paused": True, "nothing_said": "Say what it is about first.",
        "asked": True, "closed": True, "paused": False}


def test_the_editor_turns_it_on_and_off(game):
    file = game.project / "project.godot"
    text = file.read_text(encoding="utf-8")
    text = text.replace("driver/enable_input.editor=true", "")
    text = re.sub(r"\[autoload\]\n\n.*\n", '[editor_plugins]\n\nenabled=PackedStringArray("res://addons/tester/plugin.cfg")\n', text)
    file.write_text(text, encoding="utf-8")
    run = game.run(engine=("--editor",))
    assert "SCRIPT ERROR" not in run.said, run.said
    on, off = run.results
    assert on["autoload"].endswith("addons/agentloop_feedback/feedback.gd") and on["hotkey"] == "F9"
    # Turning it on offers the microphone, which the tester accepts: for games run from the editor alone.
    assert on["offered"] and on["microphone"]
    assert "driver/enable_input.editor=true" in file.read_text(encoding="utf-8")
    assert off["autoload"] == ""


@pytest.mark.parametrize("hotkey", ["F9", "B"])
def test_the_hotkey_works_over_the_games_own_dialogs(game, hotkey):
    settings = game.project / "project.godot"
    text = settings.read_text(encoding="utf-8")
    tracker = 'tracker="agent/proj.os"\n'
    assert tracker in text
    settings.write_text(text.replace(tracker, f'{tracker}\nhotkey="{hotkey}"\n'), encoding="utf-8")
    found = _clean(game.run("dialogs"))
    assert found.pop("unfocused") == {"focused": False, "opened": True}
    assert found["field"].pop("field").lower() == "y"
    assert set(found) == {"window", "dialog", "exclusive", "popup", "menu", "field", "nested"}
    for kind, one in found.items():
        # The hotkey itself is typed nowhere, and the dialog has the keyboard again afterwards.
        assert one.pop("typed").lower() == "x", kind
        assert one == {"focused": True, "opened": True, "stray": "", "closed": True, "back": True, "again": True}, kind
