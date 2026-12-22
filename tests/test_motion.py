"""motion.py on clips made here, frame by frame, so each one's motion is known exactly: a square
moving evenly, one that jumps once, one that holds two frames, one that judders (item
motion-capture-tool). The timeline must mark exactly those frames and none in the even clip; the
images must come out of the size they should. `record` is tried only as the command it would run on
each system, since recording needs a screen. Without ffmpeg on PATH the tests skip, except on
GitHub Actions, whose runners install it, where they fail so they cannot quietly stop running."""
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "src" / "agentloop" / "tools"


def _load_motion():
    spec = importlib.util.spec_from_file_location("motion_under_test", TOOLS / "motion.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


motion = _load_motion()

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") or os.environ.get("GITHUB_ACTIONS")), reason="ffmpeg is not on PATH"
)

WIDTH, HEIGHT, SIZE, FPS = 160, 60, 12, 30


def clip(folder: Path, positions: list[int]) -> Path:
    """A folder of frames: a still floor, and a white square at each x in turn."""
    folder.mkdir(parents=True, exist_ok=True)
    for index, x in enumerate(positions):
        image = motion.Image(WIDTH, HEIGHT, (20, 30, 40))
        image.fill(0, 50, WIDTH, 10, (80, 80, 80))
        image.fill(x, 20, SIZE, SIZE, (250, 250, 250))
        image.save(folder / f"frame{index:04d}.png")
    return folder


EVEN = [5 + 3 * i for i in range(40)]
JUMPED = [x + (30 if i >= 20 else 0) for i, x in enumerate(EVEN)]
HELD = [5 + 3 * min(i, 19) if i < 22 else 5 + 3 * (i - 2) for i in range(40)]
JUDDERED = [x + (2 if i % 2 else 0) for i, x in enumerate(EVEN)]


def run(capsys, *argv) -> str:
    code = motion.main([str(a) for a in argv])
    out, err = capsys.readouterr()
    assert code == 0, err
    return out


def timeline(capsys, folder: Path, *more) -> dict:
    return json.loads(run(capsys, "timeline", folder, "--fps", FPS, "--json", *more))


def flagged(result: dict, name: str) -> list[int]:
    return [f["frame"] for f in result["frames"] if name in f["flags"]]


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])


# -- without ffmpeg ------------------------------------------------------------------------------


def test_png_writer_writes_what_a_decoder_reads(tmp_path):
    out = tmp_path / "a.png"
    rgb = bytes((i * 7) % 256 for i in range(16 * 4 * 3))
    motion.write_png(out, 16, 4, rgb)
    data = out.read_bytes()
    assert png_size(out) == (16, 4)
    # The IDAT chunk inflates to each row behind a filter byte of 0.
    length = struct.unpack(">I", data[33:37])[0]
    raw = zlib.decompress(data[41:41 + length])
    assert raw == b"".join(b"\x00" + rgb[r * 48:(r + 1) * 48] for r in range(4))


def test_frames_are_chosen_evenly_or_by_time():
    times = [i / 10 for i in range(21)]
    assert motion.choose_frames(times, 3, None) == [0, 10, 20]
    assert motion.choose_frames(times, 100, None) == list(range(21))
    assert motion.choose_frames(times, None, 0.5) == [0, 5, 10, 15, 20]


def test_a_region_is_clipped_to_the_frame_and_refused_outside_it():
    assert motion.region_of("10,10,500,20", 100, 50) == (10, 10, 90, 20)
    assert motion.region_of(None, 100, 50) == (0, 0, 100, 50)
    with pytest.raises(motion.MotionError):
        motion.region_of("200,0,10,10", 100, 50)
    with pytest.raises(motion.MotionError):
        motion.region_of("1,2,3", 100, 50)


@pytest.fixture
def fake_ffmpeg(monkeypatch):
    monkeypatch.setattr(motion, "ffmpeg", lambda: "ffmpeg")


def test_record_uses_each_systems_own_capture(fake_ffmpeg, tmp_path):
    out = tmp_path / "rec.mkv"
    region = (10, 20, 300, 200)
    windows = motion.record_command("windows", out, 2, 30, region, {})
    assert windows[windows.index("-f") + 1] == "gdigrab"
    assert windows[windows.index("-i") + 1] == "desktop"
    at = windows.index("-offset_x")
    assert windows[at:at + 6] == ["-offset_x", "10", "-offset_y", "20", "-video_size", "300x200"]
    mac = motion.record_command("macos", out, 2, 30, region, {}, screen="3")
    assert mac[mac.index("-f") + 1] == "avfoundation"
    assert mac[mac.index("-i") + 1] == "3:none"
    assert mac[mac.index("-vf") + 1] == "crop=300:200:10:20"
    linux = motion.record_command("linux", out, 2, 30, region, {"DISPLAY": ":1"})
    assert linux[linux.index("-f") + 1] == "x11grab"
    assert linux[linux.index("-i") + 1] == ":1+10,20"
    for command in (windows, mac, linux):
        assert command[-7:] == ["-t", "2", "-c:v", "ffv1", "-pix_fmt", "yuv444p", str(out)]


def test_record_refuses_wayland_and_no_display(fake_ffmpeg, tmp_path):
    with pytest.raises(motion.MotionError, match="Wayland"):
        motion.record_command("linux", tmp_path / "r.mkv", 1, 30, None, {"WAYLAND_DISPLAY": "wayland-0"})
    with pytest.raises(motion.MotionError, match="DISPLAY"):
        motion.record_command("linux", tmp_path / "r.mkv", 1, 30, None, {})


def test_missing_ffmpeg_is_one_line_saying_how_to_install_it(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(motion.shutil, "which", lambda name: None)
    clip(tmp_path / "c", EVEN[:3])
    assert motion.main(["timeline", str(tmp_path / "c")]) == 1
    err = capsys.readouterr().err
    assert "Brewfile" in err and len(err.strip().splitlines()) == 1


# -- with ffmpeg ---------------------------------------------------------------------------------


@needs_ffmpeg
def test_even_motion_is_marked_nowhere(tmp_path, capsys):
    result = timeline(capsys, clip(tmp_path / "even", EVEN))
    summary = result["summary"]
    assert (summary["frames"], summary["fps"]) == (40, 30.0)
    assert all(not f["flags"] for f in result["frames"])
    assert {f["step"] for f in result["frames"][1:]} == {3.0}
    # The centroid is of the square, in the frame's own pixels.
    first = result["frames"][0]
    assert (first["x"], first["y"]) == (5 + SIZE / 2, 20 + SIZE / 2)


@needs_ffmpeg
def test_a_jump_is_marked_on_its_frame(tmp_path, capsys):
    result = timeline(capsys, clip(tmp_path / "jump", JUMPED))
    assert flagged(result, "JUMP") == [20]
    assert result["summary"]["jump"] == 1


@needs_ffmpeg
def test_held_frames_are_marked(tmp_path, capsys):
    result = timeline(capsys, clip(tmp_path / "hold", HELD))
    assert flagged(result, "HOLD") == [20, 21]
    assert not flagged(result, "JUMP")


@needs_ffmpeg
def test_uneven_steps_are_judder_not_jumps(tmp_path, capsys):
    result = timeline(capsys, clip(tmp_path / "judder", JUDDERED))
    assert len(flagged(result, "JUDDER")) >= 35
    assert not flagged(result, "JUMP")


@needs_ffmpeg
def test_from_and_to_choose_a_folders_frames(tmp_path, capsys):
    result = timeline(capsys, clip(tmp_path / "jump", JUMPED), "--from", 0.5, "--to", 0.8)
    times = [f["time"] for f in result["frames"]]
    # --to is where the clip ends, as ffmpeg's -t has it: a frame at that time is not in it.
    assert times[0] == pytest.approx(15 / FPS) and times[-1] == pytest.approx(23 / FPS)
    assert [f["frame"] for f in result["frames"] if "JUMP" in f["flags"]] == [5]


@needs_ffmpeg
def test_a_video_has_its_own_frame_times(tmp_path, capsys):
    frames = clip(tmp_path / "frames", JUMPED)
    video = tmp_path / "jump.mkv"
    subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", str(frames / "frame%04d.png"), "-c:v", "ffv1", "-pix_fmt", "yuv444p", str(video)],
                   check=True)
    result = timeline(capsys, video)
    assert result["summary"]["fps"] == pytest.approx(FPS, rel=0.01)
    assert flagged(result, "JUMP") == [20]
    text = run(capsys, "timeline", video)
    assert "JUMP 1, HOLD 0, JUDDER 0, GAP 0" in text.splitlines()[-1]


@needs_ffmpeg
def test_a_slice_has_a_line_a_frame_and_shows_the_square(tmp_path, capsys):
    folder = clip(tmp_path / "even", EVEN)
    out = tmp_path / "slice.png"
    assert run(capsys, "slice", folder, "--fps", FPS, "--row", 26, "--repeat", 2, "--out", out).strip() == str(out)
    assert png_size(out) == (WIDTH + 44, 40 * 2)
    across = tmp_path / "across.png"
    run(capsys, "slice", folder, "--fps", FPS, "--column", 30, "--across", "--repeat", 1, "--out", across)
    assert png_size(across) == (40, HEIGHT + 44)
    line = tmp_path / "line.png"
    run(capsys, "slice", folder, "--fps", FPS, "--line", "0,0,99,99", "--repeat", 1, "--out", line)
    assert png_size(line) == (60 + 44, 40)


def pixels(path: Path) -> tuple[int, bytes]:
    """A picture's width, and its pixels as RGB."""
    raw = subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-i", str(path),
                          "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
    return png_size(path)[0], raw


@needs_ffmpeg
def test_a_video_with_half_resolution_colour_is_cropped_to_the_pixel(tmp_path, capsys):
    # What Godot's --write-movie writes: MJPEG in 4:2:0, where ffmpeg's crop rounds to even numbers.
    frames = clip(tmp_path / "frames", EVEN)
    video = tmp_path / "movie.avi"
    subprocess.run([shutil.which("ffmpeg"), "-hide_banner", "-loglevel", "error", "-framerate", str(FPS),
                    "-i", str(frames / "frame%04d.png"), "-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj420p",
                    str(video)], check=True)
    out = tmp_path / "out.png"
    for row in (26, 27):
        run(capsys, "slice", video, "--row", row, "--repeat", 1, "--out", out)
        assert png_size(out) == (WIDTH + 44, 40)
        width, rgb = pixels(out)
        for index in (0, 20, 39):
            line = rgb[(index * width + 44) * 3:(index + 1) * width * 3]
            assert line[(EVEN[index] + SIZE // 2) * 3] > 200
            assert line[((EVEN[index] + WIDTH // 2) % WIDTH) * 3] < 80
    for column in (30, 31):
        run(capsys, "slice", video, "--column", column, "--across", "--repeat", 1, "--out", out)
        assert png_size(out) == (40, HEIGHT + 44)
        width, rgb = pixels(out)
        # The square is over the column while its left edge is within SIZE of it.
        over = next(i for i, x in enumerate(EVEN) if x + SIZE // 2 >= column)
        brightest = [max(rgb[(y * width + i) * 3] for y in range(44 + 20, 44 + 20 + SIZE)) for i in (over, 39)]
        assert brightest[0] > 200 and brightest[1] < 80
    result = timeline(capsys, video, "--region", f"0,27,{WIDTH},1")
    assert len(result["frames"]) == 40
    assert result["summary"]["median_speed"] == pytest.approx(3 * FPS, rel=0.2)
    run(capsys, "trail", video, "--region", "1,11,101,41", "--out", out)
    assert png_size(out) == (101, 41)


@needs_ffmpeg
def test_a_sheet_and_a_trail_are_written(tmp_path, capsys):
    folder = clip(tmp_path / "jump", JUMPED)
    sheet = tmp_path / "sheet.png"
    run(capsys, "sheet", folder, "--fps", FPS, "--frames", 6, "--tile", 80, "--columns", 3, "--out", sheet)
    tile_h = round(HEIGHT * 80 / WIDTH)
    assert png_size(sheet) == (3 * 84 + 4, 2 * (tile_h + 4) + 4)
    trail = tmp_path / "trail.png"
    run(capsys, "trail", folder, "--fps", FPS, "--region", "0,10,160,40", "--out", trail)
    assert png_size(trail) == (160, 40)


@needs_ffmpeg
def test_images_go_to_the_scratch_folder_by_default(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AGENT_SCRATCH", str(tmp_path / "scratch"))
    out = Path(run(capsys, "sheet", clip(tmp_path / "even", EVEN), "--fps", FPS, "--frames", 2).strip())
    assert out.parent == tmp_path / "scratch" and out.exists()


@needs_ffmpeg
def test_it_runs_as_a_script(tmp_path):
    folder = clip(tmp_path / "even", EVEN[:10])
    done = subprocess.run([sys.executable, str(TOOLS / "motion.py"), "timeline", str(folder), "--fps", "30"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1].startswith("10 frames")
