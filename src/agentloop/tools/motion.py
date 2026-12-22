"""Judge motion on screen from a recording: turn a video, or a folder of frames, into still images
and a short table an agent can read (item motion-capture-tool).

    python motion.py timeline <source> [--region x,y,w,h] [--json]
                                    frame by frame: how much changed since the frame before, where
                                    (the centroid of what changed), how far that moved and how
                                    fast; lines marked JUMP, HOLD, JUDDER and GAP, and a summary
    python motion.py slice <source> (--row y | --column x | --line x1,y1,x2,y2) [--across]
                                    a time-slice (slit-scan): one line of pixels from every frame,
                                    time running down the page (across it, with --across) - smooth
                                    motion draws a smooth curve, a jump a break, a stutter steps
    python motion.py sheet <source> [--frames n | --every s] [--region ...]
                                    a contact sheet: frames in a grid, each labelled with its time
    python motion.py trail <source> [--frames n | --every s] [--region ...]
                                    an onion skin: frames over one picture of the still scene,
                                    later ones more solid, so a path shows its spacing
    python motion.py record <out.mkv> --seconds s [--fps n] [--region x,y,w,h]
                                    record the screen with ffmpeg: gdigrab on Windows, avfoundation
                                    on macOS, x11grab on Linux (X11 only - not under Wayland)

A source is a video file, or a folder of numbered frames (png, jpg, bmp, webp) read in name order
at --fps. Every command takes --from and --to, in seconds. Images are written as PNG to --out, or
else to the session's scratch folder (AGENT_SCRATCH), and their paths printed.

Where frames come from matters more than anything here. A screen recording can drop or repeat
frames of its own; the most faithful frames are the app's own:
- Godot: `godot --path <project> --write-movie <folder>/frame.png --fixed-fps 60 --quit-after <n>`
  writes every rendered frame at a fixed timestep, on every OS, without any recorder.
- A web page: headless Chrome screenshots at set times, or the page's own canvas captures.
- Anything else: `record`, which needs a desktop session to record.

The only thing it needs is ffmpeg on PATH: no Python package. A project whose sessions use it lists
`brew "ffmpeg"` in its Brewfile; on Windows, ffmpeg is installed with winget (`Gyan.FFmpeg`). The
pixels are decoded, cropped and scaled by ffmpeg, which writes them raw to a pipe; the frame times
come from its showinfo filter, so a recording whose frames are not evenly spaced is seen as such.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}


class MotionError(Exception):
    """Something the person or agent can act on; its message is printed as one line."""


# -- ffmpeg --------------------------------------------------------------------------------------


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if not found:
        raise MotionError(
            "ffmpeg is not on PATH: add brew \"ffmpeg\" to the project's Brewfile and run brew bundle "
            "install, or on Windows install it (winget install Gyan.FFmpeg)"
        )
    return found


class Source:
    """A video file or a folder of frames, as the input arguments ffmpeg needs to read it."""

    def __init__(self, path: Path, fps: float, start: float | None, end: float | None, workdir: Path):
        if not path.exists():
            raise MotionError(f"no such file or folder: {path.name}")
        if start is not None and start < 0 or end is not None and end <= (start or 0):
            raise MotionError("--to must come after --from, and both be 0 or more")
        self.start = start or 0.0
        # A folder's frames are evenly spaced by definition: their times are worked out here, not
        # read back from ffmpeg, which rounds an image sequence's timestamps to its own time base.
        self.times: list[float] | None = None
        if path.is_dir():
            if fps <= 0:
                raise MotionError("--fps must be more than 0")
            frames = sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES)
            first = math.ceil(self.start * fps - 1e-9)
            last = len(frames) if end is None else min(len(frames), math.floor(end * fps - 1e-9) + 1)
            frames = frames[first:last]
            if not frames:
                raise MotionError(f"no image files in the folder {path.name} in that time")
            self.times = [(first + i) / fps for i in range(len(frames))]
            # The concat demuxer reads a list of images, on every OS - where image2's glob pattern
            # does not work on Windows, and its %d pattern needs one way of naming the files.
            listing = workdir / "frames.txt"
            lines = ["ffconcat version 1.0"]
            for frame in frames:
                quoted = frame.resolve().as_posix().replace("'", "'\\''")
                lines += [f"file '{quoted}'", f"duration {1 / fps:.9f}"]
            listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.input = ["-f", "concat", "-safe", "0", "-i", str(listing)]
        else:
            seek: list[str] = []
            if start:
                seek += ["-ss", f"{start:.6f}"]
            if end is not None:
                seek += ["-t", f"{end - self.start:.6f}"]
            self.input = seek + ["-i", str(path)]


SHOWINFO = re.compile(r"n:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:(\S+).*?\bs:(\d+)x(\d+)")


def probe(source: Source) -> tuple[list[float], int, int]:
    """Every frame's time, in seconds from the start of the source, and the frames' size."""
    command = [ffmpeg(), "-hide_banner", "-nostats", "-loglevel", "info", *source.input,
               "-vf", "showinfo", "-fps_mode", "passthrough", "-f", "null", "-"]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True)
    text = done.stderr.decode("utf-8", "replace")
    times, size = [], (0, 0)
    for match in SHOWINFO.finditer(text):
        times.append(source.start + float(match.group(3)))
        size = (int(match.group(4)), int(match.group(5)))
    if done.returncode != 0 or not times:
        raise MotionError("ffmpeg could not read the source: " + last_line(text))
    if source.times is not None:
        times = source.times[:len(times)]
    return times, size[0], size[1]


def last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def decode(source: Source, filters: list[str], pix_fmt: str, frame_size: int, graph: list[str] | None = None):
    """The source's frames after `filters`, raw, one bytes object at a time. `graph`, if given, is
    the extra inputs and the -filter_complex that take the place of the filters."""
    if graph is None:
        graph = ["-vf", ",".join(filters + [f"format={pix_fmt}"])]
    command = [ffmpeg(), "-hide_banner", "-nostats", "-loglevel", "error", *source.input, *graph,
               "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", pix_fmt, "-"]
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
        try:
            while True:
                frame = read_exactly(process.stdout, frame_size)
                if frame is None:
                    break
                yield frame
        finally:
            process.stdout.close()
            if process.poll() is None:
                process.kill()
            code = process.wait()
            errors.seek(0)
            text = errors.read().decode("utf-8", "replace")
        if code != 0:
            raise MotionError("ffmpeg failed: " + last_line(text))


def read_exactly(stream, size: int) -> bytes | None:
    chunks, left = [], size
    while left:
        chunk = stream.read(left)
        if not chunk:
            return None
        chunks.append(chunk)
        left -= len(chunk)
    return b"".join(chunks)


# -- regions and sizes ---------------------------------------------------------------------------


def numbers(text: str, count: int, name: str) -> list[int]:
    try:
        values = [int(round(float(part))) for part in text.split(",")]
    except ValueError:
        values = []
    if len(values) != count:
        raise MotionError(f"{name} takes {count} numbers separated by commas")
    return values


def region_of(text: str | None, width: int, height: int) -> tuple[int, int, int, int]:
    """The region asked for, clipped to the frame; the whole frame if none was."""
    if not text:
        return 0, 0, width, height
    x, y, w, h = numbers(text, 4, "--region")
    x, y = max(0, x), max(0, y)
    w, h = min(w, width - x), min(h, height - y)
    if w <= 0 or h <= 0:
        raise MotionError(f"--region {text} is outside the {width}x{height} frame")
    return x, y, w, h


def fit(w: int, h: int, max_width: int) -> tuple[int, int]:
    """The size a region is scaled to: no wider than max_width, its shape kept."""
    if max_width <= 0 or w <= max_width:
        return w, h
    return max_width, max(1, round(h * max_width / w))


def crop_and_scale(region: tuple[int, int, int, int], size: tuple[int, int], pix_fmt: str) -> list[str]:
    """The filters that cut `region` out of a frame at `size`, in the pixel format to be decoded."""
    x, y, w, h = region
    # The format comes first: most videos keep colour at half resolution, and ffmpeg's crop rounds
    # sizes and offsets on those down to even numbers, so that a line one pixel high has no height.
    # Nearest-neighbour keeps edges hard, so a moving edge is not smeared into its neighbours.
    return [f"format={pix_fmt}", f"crop={w}:{h}:{x}:{y}", f"scale={size[0]}:{size[1]}:flags=neighbor"]


# -- images --------------------------------------------------------------------------------------


class Image:
    """An RGB image in a bytearray, enough to draw sheets, slices and labels into."""

    def __init__(self, width: int, height: int, colour: tuple[int, int, int] = (0, 0, 0)):
        self.width, self.height = width, height
        self.pixels = bytearray(bytes(colour) * (width * height))

    def paste(self, x: int, y: int, rgb: bytes, w: int, h: int) -> None:
        for row in range(h):
            if 0 <= y + row < self.height:
                start = ((y + row) * self.width + x) * 3
                self.pixels[start:start + w * 3] = rgb[row * w * 3:(row + 1) * w * 3]

    def fill(self, x: int, y: int, w: int, h: int, colour: tuple[int, int, int]) -> None:
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.width, x + w), min(self.height, y + h)
        if x1 <= x0:
            return
        line = bytes(colour) * (x1 - x0)
        for row in range(y0, y1):
            start = (row * self.width + x0) * 3
            self.pixels[start:start + len(line)] = line

    def text(self, x: int, y: int, label: str, scale: int = 2, colour=(255, 255, 255), box=(0, 0, 0)) -> None:
        """A label in the built-in font, on a box so it reads over any picture."""
        width = len(label) * 4 * scale + scale
        self.fill(x, y, width, 7 * scale, box)
        for index, char in enumerate(label):
            glyph = FONT.get(char, FONT["?"])
            for gy, row in enumerate(glyph):
                for gx, bit in enumerate(row):
                    if bit == "#":
                        self.fill(x + scale + (index * 4 + gx) * scale, y + scale + gy * scale, scale, scale, colour)

    def save(self, path: Path) -> None:
        write_png(path, self.width, self.height, bytes(self.pixels))


def write_png(path: Path, width: int, height: int, rgb: bytes) -> None:
    """An 8-bit RGB PNG, with no filter on its rows: the standard library is enough for that."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    stride = width * 3
    raw = b"".join(b"\x00" + rgb[row * stride:(row + 1) * stride] for row in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6))
                     + chunk(b"IEND", b""))


# A 3x5 font for times and frame numbers: the labels are the only text the images carry, and
# ffmpeg's drawtext would need a font file, found differently on every OS.
FONT = {
    "0": ("###", "#.#", "#.#", "#.#", "###"), "1": (".#.", "##.", ".#.", ".#.", "###"),
    "2": ("###", "..#", "###", "#..", "###"), "3": ("###", "..#", "###", "..#", "###"),
    "4": ("#.#", "#.#", "###", "..#", "..#"), "5": ("###", "#..", "###", "..#", "###"),
    "6": ("###", "#..", "###", "#.#", "###"), "7": ("###", "..#", "..#", "..#", "..#"),
    "8": ("###", "#.#", "###", "#.#", "###"), "9": ("###", "#.#", "###", "..#", "###"),
    ".": ("...", "...", "...", "...", ".#."), "s": ("...", ".##", "#..", "..#", "##."),
    "#": ("#.#", "###", "#.#", "###", "#.#"), "-": ("...", "...", "###", "...", "..."),
    " ": ("...", "...", "...", "...", "..."), "?": ("###", "..#", ".##", "...", ".#."),
}


def output_path(given: str | None, command: str) -> Path:
    if given:
        return Path(given)
    folder = Path(os.environ.get("AGENT_SCRATCH") or Path.cwd())
    return folder / f"motion-{command}-{time.strftime('%Y%m%d-%H%M%S')}.png"


def choose_frames(times: list[float], count: int | None, every: float | None) -> list[int]:
    """Which frames a sheet or a trail shows: `count` spread evenly, or one each `every` seconds."""
    if every:
        chosen, next_time = [], times[0]
        for index, moment in enumerate(times):
            if moment >= next_time - 1e-9:
                chosen.append(index)
                next_time = times[0] + every * (math.floor((moment - times[0]) / every + 1e-9) + 1)
        return chosen
    count = max(1, min(count or 12, len(times)))
    if count == 1:
        return [0]
    return sorted({round(i * (len(times) - 1) / (count - 1)) for i in range(count)})


def seconds_label(moment: float) -> str:
    return f"{moment:.2f}s"


# -- timeline ------------------------------------------------------------------------------------


def timeline(source: Source, region_text: str | None, threshold: int, width: int, workdir: Path) -> dict:
    """Where the moving thing is in each frame, how much changed, and the frames that look wrong.

    The still scene is the per-pixel median of up to 15 frames spread over the clip: what most of
    them agree on. Each frame's difference from it is made by ffmpeg (blend, difference), so Python
    only counts: bytes.translate thresholds a frame, and sum() and an integer's bit count add it up,
    all at C speed. What differs from the scene is the foreground, and its centroid the position -
    the centroid of what changed between two frames would average a frame with the one before it,
    and hide the very unevenness this is for.
    """
    times, full_w, full_h = probe(source)
    region = region_of(region_text, full_w, full_h)
    w, h = fit(region[2], region[3], width)
    area = w * h
    scale_x, scale_y = region[2] / w, region[3] / h
    sample = set(choose_frames(times, 15, None))
    grey = [frame for index, frame in enumerate(decode(source, crop_and_scale(region, (w, h), "gray"), "gray", area))
            if index in sample]
    middle = len(grey) // 2
    scene = bytes(sorted(values)[middle] for values in zip(*grey))
    scene_file = workdir / "scene.png"
    write_png(scene_file, w, h, bytes(v for v in scene for _ in range(3)))
    chain = ",".join(crop_and_scale(region, (w, h), "gray"))
    graph = ["-loop", "1", "-i", str(scene_file), "-filter_complex",
             f"[0:v]{chain}[a];[1:v]format=gray[b];[a][b]blend=all_mode=difference:shortest=1"]
    mask = bytes(1 if value >= threshold else 0 for value in range(256))
    frames, previous = [], None
    for index, diff in enumerate(decode(source, [], "gray", area, graph)):
        if index >= len(times):
            break
        bits = diff.translate(mask)
        count = sum(bits)
        flat = int.from_bytes(bits, "little")
        changed = 0 if previous is None else (flat ^ previous).bit_count()
        previous = flat
        entry = {"frame": index, "time": round(times[index], 6), "changed": round(100 * changed / area, 3),
                 "foreground": round(100 * count / area, 3), "x": None, "y": None}
        if count:
            rows = [sum(bits[r * w:(r + 1) * w]) for r in range(h)]
            columns = [sum(bits[c::w]) for c in range(w)]
            cx = sum(c * n for c, n in enumerate(columns)) / count
            cy = sum(r * n for r, n in enumerate(rows)) / count
            entry["x"] = round(region[0] + (cx + 0.5) * scale_x, 1)
            entry["y"] = round(region[1] + (cy + 0.5) * scale_y, 1)
        frames.append(entry)
    if not frames:
        raise MotionError("the source has no frames in that time")
    flag(frames)
    return {"frames": frames, "summary": summarise(frames, region, (full_w, full_h))}


def flag(frames: list[dict]) -> None:
    """Mark each frame's step, speed and flags in place.

    A step is how far the foreground's centroid moved since the frame before. Each test compares a
    frame with its neighbours, not with a fixed number, so it holds for slow and fast motion alike:
    JUMP     a step far above its neighbours' median;
    HOLD     nothing changed, inside a stretch where things were moving - a repeated or dropped frame;
    JUDDER   steps alternating long and short, where even motion would give even steps;
    GAP      a time from the frame before over 1.5 times the usual one.
    """
    deltas = [b["time"] - a["time"] for a, b in zip(frames, frames[1:])]
    usual = statistics.median(deltas) if deltas else 0
    moving = [f["changed"] > 0 for f in frames]
    for index, frame in enumerate(frames):
        frame["dt"] = round(frame["time"] - frames[index - 1]["time"], 4) if index else None
        frame["step"] = frame["speed"] = None
        frame["flags"] = []
        before = frames[index - 1] if index else None
        if before and frame["x"] is not None and before["x"] is not None:
            frame["step"] = round(math.hypot(frame["x"] - before["x"], frame["y"] - before["y"]), 2)
            if frame["dt"]:
                frame["speed"] = round(frame["step"] / frame["dt"], 1)
    steps = [f["step"] for f in frames]
    for index in range(len(frames)):
        window = steps[index:index + 5]
        if len(window) < 5 or None in window:
            continue
        signs = [b - a for a, b in zip(window, window[1:])]
        typical = statistics.median(window)
        alternating = all(a * b < 0 for a, b in zip(signs, signs[1:]))
        if alternating and max(window) - min(window) > max(0.5 * typical, 1.5):
            for frame in frames[index:index + 5]:
                if "JUDDER" not in frame["flags"]:
                    frame["flags"].append("JUDDER")
    for index, frame in enumerate(frames):
        if index and usual and frame["dt"] > 1.5 * usual:
            frame["flags"].append("GAP")
        if index and not moving[index] and any(moving[max(1, index - 3):index]) and any(moving[index + 1:index + 4]):
            frame["flags"].append("HOLD")
        near = [s for s in steps[max(0, index - 5):index] + steps[index + 1:index + 6] if s is not None]
        if frame["step"] is not None and len(near) >= 2 and "JUDDER" not in frame["flags"]:
            typical = statistics.median(near)
            if frame["step"] > 2.5 * typical and frame["step"] - typical > 2:
                frame["flags"].append("JUMP")

def summarise(frames: list[dict], region, size) -> dict:
    deltas = [f["dt"] for f in frames if f["dt"]]
    counts = {name: sum(name in f["flags"] for f in frames) for name in ("JUMP", "HOLD", "JUDDER", "GAP")}
    speeds = [f["speed"] for f in frames if f["speed"] is not None]
    return {
        "frames": len(frames),
        "seconds": round(frames[-1]["time"] - frames[0]["time"], 4),
        "fps": round((len(frames) - 1) / (frames[-1]["time"] - frames[0]["time"]), 2) if deltas else None,
        "size": f"{size[0]}x{size[1]}",
        "region": ",".join(str(v) for v in region),
        "moving_frames": sum(f["changed"] > 0 for f in frames),
        "median_speed": round(statistics.median(speeds), 1) if speeds else None,
        **{name.lower(): count for name, count in counts.items()},
    }


def print_timeline(result: dict) -> None:
    print(f"{'frame':>5} {'time':>8} {'dt ms':>6} {'chg %':>7} {'fg %':>6} {'x':>7} {'y':>7} {'step':>6} {'px/s':>7}  flags")
    for f in result["frames"]:
        def show(value, digits=1):
            return "-" if value is None else f"{value:.{digits}f}"
        print(f"{f['frame']:>5} {f['time']:>8.3f} {show(f['dt'] and f['dt'] * 1000):>6} {f['changed']:>7.2f} {f['foreground']:>6.2f} "
              f"{show(f['x']):>7} {show(f['y']):>7} {show(f['step']):>6} {show(f['speed'], 0):>7}  {' '.join(f['flags'])}")
    s = result["summary"]
    print(f"{s['frames']} frames over {s['seconds']}s at {s['fps']} fps, region {s['region']} of {s['size']}; "
          f"{s['moving_frames']} with change, median speed {s['median_speed']} px/s; "
          f"JUMP {s['jump']}, HOLD {s['hold']}, JUDDER {s['judder']}, GAP {s['gap']}")


# -- slice ---------------------------------------------------------------------------------------


def line_points(x1: int, y1: int, x2: int, y2: int) -> list[tuple[int, int]]:
    steps = max(abs(x2 - x1), abs(y2 - y1))
    if steps == 0:
        return [(x1, y1)]
    return [(round(x1 + (x2 - x1) * i / steps), round(y1 + (y2 - y1) * i / steps)) for i in range(steps + 1)]


def time_slice(source: Source, args) -> Path:
    times, full_w, full_h = probe(source)
    if args.row is not None:
        if not 0 <= args.row < full_h:
            raise MotionError(f"--row {args.row} is outside the frame's {full_h} rows")
        points = [(x, args.row) for x in range(full_w)]
    elif args.column is not None:
        if not 0 <= args.column < full_w:
            raise MotionError(f"--column {args.column} is outside the frame's {full_w} columns")
        points = [(args.column, y) for y in range(full_h)]
    else:
        x1, y1, x2, y2 = numbers(args.line, 4, "--line")
        points = [(x, y) for x, y in line_points(x1, y1, x2, y2) if 0 <= x < full_w and 0 <= y < full_h]
        if not points:
            raise MotionError(f"--line {args.line} is outside the {full_w}x{full_h} frame")
    # Only the box around the line is decoded, so a long clip of a large window stays cheap.
    left, top = min(x for x, _ in points), min(y for _, y in points)
    box_w = max(x for x, _ in points) - left + 1
    box_h = max(y for _, y in points) - top + 1
    offsets = [((y - top) * box_w + (x - left)) * 3 for x, y in points]
    lines = []
    for frame in decode(source, crop_and_scale((left, top, box_w, box_h), (box_w, box_h), "rgb24"),
                        "rgb24", box_w * box_h * 3):
        lines.append(b"".join(frame[o:o + 3] for o in offsets))
    lines = lines[:len(times)]
    if not lines:
        raise MotionError("the source has no frames in that time")
    repeat = args.repeat or max(1, math.ceil(240 / len(lines)))
    length, margin = len(points), 44
    if args.across:
        image = Image(len(lines) * repeat, length + margin, (24, 24, 24))
        for index, pixels in enumerate(lines):
            for r in range(repeat):
                column = index * repeat + r
                for i in range(length):
                    start = ((margin + i) * image.width + column) * 3
                    image.pixels[start:start + 3] = pixels[i * 3:i * 3 + 3]
    else:
        image = Image(length + margin, len(lines) * repeat, (24, 24, 24))
        for index, pixels in enumerate(lines):
            for r in range(repeat):
                image.paste(margin, index * repeat + r, pixels, length, 1)
    mark_seconds(image, times[:len(lines)], repeat, margin, args.across)
    out = output_path(args.out, "slice")
    image.save(out)
    return out


def mark_seconds(image: Image, times: list[float], repeat: int, margin: int, across: bool) -> None:
    """Ticks in the margin where each whole second starts, labelled, and a thin one each frame."""
    last_second = None
    for index, moment in enumerate(times):
        at = index * repeat
        second = math.floor(moment + 1e-9)
        if across:
            image.fill(at, margin - 4, 1, 4, (90, 90, 90))
        else:
            image.fill(margin - 4, at, 4, 1, (90, 90, 90))
        if second != last_second:
            last_second = second
            if across:
                image.fill(at, 0, 1, margin, (255, 200, 0))
                image.text(at + 2, 2, f"{second}s")
            else:
                image.fill(0, at, margin, 1, (255, 200, 0))
                image.text(1, at + 2, f"{second}s")


# -- sheet and trail -----------------------------------------------------------------------------


def chosen_frames(source: Source, args, max_width: int):
    times, full_w, full_h = probe(source)
    region = region_of(args.region, full_w, full_h)
    size = fit(region[2], region[3], max_width)
    chosen = choose_frames(times, args.frames, args.every)
    wanted, frames = set(chosen), {}
    for index, frame in enumerate(decode(source, crop_and_scale(region, size, "rgb24"), "rgb24",
                                          size[0] * size[1] * 3)):
        if index in wanted:
            frames[index] = frame
        if index >= chosen[-1]:
            break
    picked = [i for i in chosen if i in frames]
    return [(i, times[i], frames[i]) for i in picked], size


def sheet(source: Source, args) -> Path:
    frames, (w, h) = chosen_frames(source, args, args.tile)
    columns = args.columns or max(1, math.ceil(math.sqrt(len(frames))))
    rows = math.ceil(len(frames) / columns)
    gap = 4
    image = Image(columns * (w + gap) + gap, rows * (h + gap) + gap, (60, 60, 60))
    for n, (index, moment, rgb) in enumerate(frames):
        x, y = gap + (n % columns) * (w + gap), gap + (n // columns) * (h + gap)
        image.paste(x, y, rgb, w, h)
        image.text(x, y, f"#{index} {seconds_label(moment)}")
    out = output_path(args.out, "sheet")
    image.save(out)
    return out


def trail(source: Source, args) -> Path:
    if args.frames is None and args.every is None:
        args.frames = 8
    frames, (w, h) = chosen_frames(source, args, args.max_width)
    images = [rgb for _, _, rgb in frames]
    # The still scene is the per-pixel median of the frames: what most of them agree on. Each
    # frame's own pixels are laid over it where they differ from it, the later the more solid.
    middle = len(images) // 2
    background = bytes(sorted(values)[middle] for values in zip(*images))
    out_pixels = bytearray(background)
    count = len(images)
    for n, rgb in enumerate(images):
        alpha = 0.35 + 0.65 * (n / (count - 1) if count > 1 else 1)
        for p in range(0, len(rgb), 3):
            if (abs(rgb[p] - background[p]) + abs(rgb[p + 1] - background[p + 1])
                    + abs(rgb[p + 2] - background[p + 2])) > args.threshold * 3:
                for c in range(3):
                    out_pixels[p + c] = round(out_pixels[p + c] * (1 - alpha) + rgb[p + c] * alpha)
    image = Image(w, h)
    image.pixels = out_pixels
    first, last = frames[0], frames[-1]
    image.text(0, 0, f"#{first[0]}-{last[0]} {seconds_label(first[1])}-{seconds_label(last[1])}")
    out = output_path(args.out, "trail")
    image.save(out)
    return out


# -- record --------------------------------------------------------------------------------------


def record_command(system: str, out: Path, seconds: float, fps: int, region: tuple[int, int, int, int] | None,
                   environ: dict[str, str], screen: str | None = None) -> list[str]:
    """The ffmpeg command that records the screen on this system; refused where it cannot."""
    exe = ffmpeg()
    head = [exe, "-hide_banner", "-loglevel", "error", "-y"]
    # FFV1 is lossless and built into every ffmpeg, so what is analysed later is what was on screen,
    # not compression noise that would read as motion.
    tail = ["-t", f"{seconds:g}", "-c:v", "ffv1", "-pix_fmt", "yuv444p", str(out)]
    if system == "windows":
        grab = ["-f", "gdigrab", "-framerate", str(fps)]
        if region:
            x, y, w, h = region
            grab += ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}"]
        return head + grab + ["-i", "desktop"] + tail
    if system == "macos":
        # avfoundation records a whole screen; a region is cropped from it. It needs the Screen
        # Recording permission for the terminal that runs this, granted in System Settings.
        crop = ["-vf", "crop={2}:{3}:{0}:{1}".format(*region)] if region else []
        return head + ["-f", "avfoundation", "-capture_cursor", "1", "-framerate", str(fps),
                       "-i", f"{screen or '1'}:none"] + crop + tail
    display = environ.get("DISPLAY")
    if not display:
        if environ.get("WAYLAND_DISPLAY"):
            raise MotionError("the screen cannot be recorded under Wayland with ffmpeg: use the app's "
                              "own frames (Godot's --write-movie, the page's screenshots) or wf-recorder")
        raise MotionError("no display to record: DISPLAY is not set")
    grab = ["-f", "x11grab", "-framerate", str(fps)]
    if region:
        x, y, w, h = region
        grab += ["-video_size", f"{w}x{h}", "-i", f"{display}+{x},{y}"]
    else:
        grab += ["-i", display]
    return head + grab + tail


def this_system() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def mac_screen() -> str | None:
    """The avfoundation index of the first screen, from ffmpeg's device list."""
    done = subprocess.run([ffmpeg(), "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
                          stdin=subprocess.DEVNULL, capture_output=True)
    match = re.search(r"\[(\d+)\] Capture screen", done.stderr.decode("utf-8", "replace"))
    return match.group(1) if match else None


def record(args) -> Path:
    if args.seconds <= 0 or args.fps <= 0:
        raise MotionError("--seconds and --fps must be more than 0")
    region = tuple(numbers(args.region, 4, "--region")) if args.region else None
    system = this_system()
    screen = args.screen or (mac_screen() if system == "macos" else None)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    command = record_command(system, out, args.seconds, args.fps, region, dict(os.environ), screen)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _, errors = process.communicate(timeout=args.seconds + 30)
    except subprocess.TimeoutExpired:
        # ffmpeg ends a recording cleanly on a q from its input; only if that is not heard is it
        # ended as the OS ends a process, which may leave the file unfinished.
        try:
            process.stdin.write(b"q")
            process.stdin.flush()
            _, errors = process.communicate(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
            _, errors = process.communicate()
    if process.returncode != 0 or not out.exists():
        raise MotionError("ffmpeg could not record: " + last_line(errors.decode("utf-8", "replace")))
    return out


# -- command line --------------------------------------------------------------------------------


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="motion.py", description=__doc__.split("\n\n")[0],
                                  formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    commands = top.add_subparsers(dest="command", required=True)

    def source_command(name: str, help_text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=help_text, description=help_text)
        command.add_argument("source", help="a video file, or a folder of numbered frames")
        command.add_argument("--fps", type=float, default=60, help="a folder's frame rate (default 60)")
        command.add_argument("--from", dest="start", type=float, help="start, in seconds")
        command.add_argument("--to", dest="end", type=float, help="end, in seconds")
        return command

    line = source_command("timeline", "a table of what changed each frame, with suspect frames marked")
    line.add_argument("--region", help="x,y,w,h of the part of the frame to watch (default: all of it)")
    line.add_argument("--threshold", type=int, default=24, help="grey levels a pixel must change by (default 24)")
    line.add_argument("--width", type=int, default=480, help="the width the region is analysed at (default 480)")
    line.add_argument("--json", action="store_true", help="print the frames and summary as JSON")

    cut = source_command("slice", "a time-slice image: one line of pixels from every frame")
    where = cut.add_mutually_exclusive_group(required=True)
    where.add_argument("--row", type=int, help="the row of pixels, y")
    where.add_argument("--column", type=int, help="the column of pixels, x")
    where.add_argument("--line", help="x1,y1,x2,y2 of any straight line")
    cut.add_argument("--across", action="store_true", help="time runs left to right, not down the page")
    cut.add_argument("--repeat", type=int, help="pixels per frame along time (default: enough for 240)")
    cut.add_argument("--out", help="the PNG to write")

    for name, help_text in (("sheet", "a contact sheet of frames, each labelled with its time"),
                            ("trail", "an onion skin: frames laid over the still scene")):
        command = source_command(name, help_text)
        command.add_argument("--region", help="x,y,w,h to crop each frame to")
        pick = command.add_mutually_exclusive_group()
        pick.add_argument("--frames", type=int, help="how many frames, spread evenly (sheet 12, trail 8)")
        pick.add_argument("--every", type=float, help="one frame each this many seconds")
        command.add_argument("--out", help="the PNG to write")
        if name == "sheet":
            command.add_argument("--tile", type=int, default=320, help="each frame's width (default 320)")
            command.add_argument("--columns", type=int, help="frames a row (default: a square grid)")
        else:
            command.add_argument("--max-width", type=int, default=640, help="the image's width at most (640)")
            command.add_argument("--threshold", type=int, default=24, help="how far a pixel must differ (24)")

    rec = commands.add_parser("record", help="record the screen with ffmpeg", description="record the screen "
                              "with ffmpeg, lossless: gdigrab on Windows, avfoundation on macOS, x11grab on Linux")
    rec.add_argument("out", help="the video to write, .mkv")
    rec.add_argument("--seconds", type=float, required=True, help="how long to record")
    rec.add_argument("--fps", type=int, default=60, help="frames a second (default 60)")
    rec.add_argument("--region", help="x,y,w,h of the screen to record (default: all of it)")
    rec.add_argument("--screen", help="macOS: the avfoundation index of the screen (default: the first)")
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "record":
            print(record(args))
            return 0
        with tempfile.TemporaryDirectory(prefix="motion-") as work:
            source = Source(Path(args.source), args.fps, args.start, args.end, Path(work))
            if args.command == "timeline":
                result = timeline(source, args.region, args.threshold, args.width, Path(work))
                if args.json:
                    print(json.dumps(result, indent=1))
                else:
                    print_timeline(result)
            elif args.command == "slice":
                print(time_slice(source, args))
            elif args.command == "sheet":
                print(sheet(source, args))
            else:
                print(trail(source, args))
        return 0
    except MotionError as error:
        print(f"motion.py: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
