"""A Blender with no window for this session alone, kept open between calls.

    python blender.py start [<file.blend>]  start it, with an empty scene or the file, on a free port
    python blender.py run <script.py>       run Python in it, or `-` for a script on stdin. The scene
                                            stays from one run to the next. Prints what the script
                                            printed, and its variable `result` if it sets one, a dict; an
                                            error prints its traceback and exits 1
    python blender.py status                whether it is up, and on which port
    python blender.py stop                  end it; what was not saved is gone

Each session has its own, kept track of in the folder AGENT_SCRATCH names, so any number work at
once and none reaches a Blender somebody opened by hand. One left running ends by itself after an
hour with nothing run in it.

It is driven through the MCP add-on of Blender Lab (https://www.blender.org/lab/mcp-server/), which
must be installed and enabled in Blender 5.1 or newer; the MCP server itself is not needed. BLENDER
names the program where it is not the newest in its usual place. The add-on refuses a few calls, such
as resetting the preferences, and says what to use instead. There is no window, so nothing that
takes a screenshot works: render to a file."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

START_WITHIN = 90.0
RUN_WITHIN = 1800.0
IDLE = 3600.0

# Run in Blender as it starts: a thread that ends it once the file that keeps track of it is gone or
# names another, or nothing was run for the idle time. A session that is killed never says stop, and
# this Blender is no child of its to be ended with it. `run` touches the file as it begins and ends.
WATCH = """
import json, os, threading, time
def _watch(path={path!r}, idle={idle!r}):
    time.sleep({grace!r})
    while True:
        try:
            with open(path, encoding='utf-8') as f:
                mine = json.load(f).get('pid') == os.getpid()
            if not mine or time.time() - os.stat(path).st_mtime > idle:
                os._exit(0)
        except FileNotFoundError:
            os._exit(0)
        except (OSError, ValueError):
            pass
        time.sleep(2)
threading.Thread(target=_watch, daemon=True).start()
"""


def folder() -> Path:
    named = os.environ.get("AGENT_SCRATCH")
    if not named:
        sys.exit("AGENT_SCRATCH is not set: it names the folder this session's Blender is kept track of in")
    path = Path(named)
    path.mkdir(parents=True, exist_ok=True)
    return path


def program() -> str:
    """BLENDER, else the newest in its usual place, else the one on PATH."""
    named = os.environ.get("BLENDER")
    if named:
        return named
    if os.name == "nt":
        places = Path(os.environ.get("ProgramFiles", "C:/Program Files"), "Blender Foundation").glob("Blender */blender.exe")
        found = sorted(places, key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.name)])
        if found:
            return str(found[-1])
    mac = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac.exists():
        return str(mac)
    return shutil.which("blender") or sys.exit("no Blender found: name the program in BLENDER")


def ask(port: int, code: str, timeout: float) -> dict | None:
    """The answer to Python sent to the add-on: JSON ended with a null byte, both ways. None when
    Blender ended without one."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.settimeout(timeout)
        s.sendall(json.dumps({"type": "execute", "code": code, "strict_json": False}).encode("utf-8") + b"\0")
        got = bytearray()
        while b"\0" not in got:
            try:
                more = s.recv(65536)
            except ConnectionError:
                more = b""
            if not more:
                return None
            got += more
    return json.loads(got.partition(b"\0")[0].decode("utf-8"))


def running(state: Path) -> tuple[int | None, bool]:
    """The port of this session's Blender, None when it is not up, and whether it is busy with a
    run. A port another program has since taken is not it: the process answering must be the one
    that was started."""
    try:
        said = json.loads(state.read_text(encoding="utf-8"))
        port, pid = int(said["port"]), int(said["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None, False
    try:
        answer = ask(port, "import os\nresult = {'pid': os.getpid()}", 5)
    except TimeoutError:
        return port, True
    except (OSError, ValueError):
        return None, False
    found = (answer or {}).get("result")
    return (port if isinstance(found, dict) and found.get("pid") == pid else None), False


def start(files: list[str]) -> None:
    here = folder()
    state, log = here / "blender.json", here / "blender.log"
    if running(state)[0]:
        sys.exit("this session's Blender is up already: use it, or stop it first")
    for name in files:
        if not Path(name).is_file():
            sys.exit(f"no file {name}")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    idle = float(os.environ.get("BLENDER_IDLE") or IDLE)
    watch = WATCH.format(path=str(state.resolve()), idle=idle, grace=2.0)
    empty = "" if files else "import bpy\nbpy.ops.wm.read_homefile(use_empty=True, use_factory_startup=True)\n"
    # Out of the session's console and process group, so that it outlives the call that starts it.
    apart = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    with open(log, "w", encoding="utf-8") as out:
        process = subprocess.Popen(
            [program(), "--online-mode", "--background", *files, "--python-expr", watch,
             "--command", "blender_mcp", "--host", "127.0.0.1", "--port", str(port)],
            stdin=subprocess.DEVNULL, stdout=out, stderr=out, **apart)
    state.write_text(json.dumps({"pid": process.pid, "port": port}), encoding="utf-8")
    until = time.monotonic() + START_WITHIN
    while time.monotonic() < until and process.poll() is None:
        if running(state)[0]:
            answer = ask(port, empty, 60) if empty else {"status": "ok"}
            if (answer or {}).get("status") == "ok":
                print(f"Blender is up on port {port}, {'with ' + files[0] if files else 'its scene empty'}")
                return
            break
        time.sleep(0.3)
    if process.poll() is None:
        process.kill()
    state.unlink(missing_ok=True)
    said = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-8:]
    sys.exit("Blender did not start. Is the MCP add-on installed and enabled in it? It said:\n" + "\n".join(said))


def run(script: str) -> None:
    code = sys.stdin.read() if script == "-" else Path(script).read_text(encoding="utf-8-sig")
    state = folder() / "blender.json"
    port, busy = running(state)
    if busy:
        sys.exit("this session's Blender is still at work on an earlier run")
    if not port:
        sys.exit("this session's Blender is not up: start it first")
    os.utime(state)
    try:
        answer = ask(port, code, RUN_WITHIN)
    except TimeoutError:
        sys.exit(f"no answer within {RUN_WITHIN / 60:.0f} minutes; it is still at work")
    if answer is None:
        state.unlink(missing_ok=True)
        sys.exit("Blender ended during the run, and what was not saved is gone: see blender.log in AGENT_SCRATCH")
    if state.exists():
        os.utime(state)
    print(answer.get("stdout") or "", end="")
    print(answer.get("stderr") or "", end="", file=sys.stderr)
    if answer.get("result"):
        print(json.dumps(answer["result"], indent=1, ensure_ascii=False))
    if answer.get("status") != "ok":
        sys.exit(str(answer.get("message") or "it failed without saying why"))


def stop() -> None:
    state = folder() / "blender.json"
    port, busy = running(state)
    if port and not busy:
        try:
            ask(port, "import os\nos._exit(0)", 5)
        except OSError:
            pass
    # One that is busy ends itself once it finds its file gone.
    state.unlink(missing_ok=True)
    print("stopped" if port else "it was not up")


def main(argv: list[str]) -> None:
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    match argv:
        case ["start"] | ["start", _]:
            start(argv[1:])
        case ["run", script]:
            run(script)
        case ["status"]:
            port, busy = running(folder() / "blender.json")
            print(f"up on port {port}{', busy' if busy else ''}" if port else "not up")
        case ["stop"]:
            stop()
        case ["-h"] | ["--help"]:
            print(__doc__)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
