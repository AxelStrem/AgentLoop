"""One session: its environment, the system prompt it is given, running it to its end, and what it
leaves behind. What is the agent program's own - its command line, its variables, how its stream is
read, its transcripts - is its engine's (engine.py), which a session's spec names.

The script's side is `Invoke-Session` in run-agent-loop.ps1, with `Clear-Session`, the
`$SessionEnv` it runs with, the system file it writes once a run, and the COMMIT, NEXT and
STOP_LOOP lines `Complete-Session` reads from the result. Waiting out a usage limit is item
usage's, ending a session item runner's, and the prompts and what a phase cost over several runs
item loop's: this runs one session to its end and says what it saw.

Differences from the script, each deliberate:
- running.json also names claude's own process (`child`), so a kill need not look for it.
- The session's log is written with \\n line ends on every OS; the script's StreamWriter writes
  \\r\\n on Windows. Either is JSON lines.
- system.md says where the session is - the OS, its shell, the Python, the tools, the project's tools and
  each repository's and place's folder - and fills those in where AUTOTASK.md and the brief write
  `{name}`; AUTOTASK.md's Windows part goes in only on Windows (item neutral). The script's
  AUTOTASK.md and briefs name this PC's paths outright.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from agentloop import brew, cliupdate, config, disk, jobs, tools

if TYPE_CHECKING:
    # engine.py imports this module: an engine is given to what needs one here.
    from agentloop.engine import Engine


class SessionError(Exception):
    """A session that cannot be started: no program to run it, say."""


# What a session is given

# A name AUTOTASK.md or a brief writes for a folder of this machine's: `{docs}`, `{tools}`.
PLACEHOLDER = re.compile(r"\{([a-z0-9_-]+)\}")


def fill(text: str, values: dict[str, str]) -> str:
    """The text with each `{name}` it holds replaced by this machine's value for it. A `{word}`
    that names nothing here is left as it is, so code in a brief comes through whole."""
    return PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)


def read_text(path: Path) -> str:
    """A text the system prompt is made of, its lines ended with \\n whatever the checkout wrote:
    git's autocrlf on Windows writes AUTOTASK.md or a brief with \\r\\n. The script's ReadAllText
    keeps what is on disk; here the prompt is the same on every OS and checkout."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def autotask(engine: Engine) -> str:
    """AUTOTASK.md, and after it what the engine's sessions are told of this OS: the Windows part
    on Windows, for the tools a session on macOS or Linux does not have."""
    text = read_text(tools.path("AUTOTASK.md"))
    for name in engine.guide_files():
        text = text.rstrip("\n") + "\n\n" + read_text(tools.path(name))
    return text


def python_command() -> str:
    """The Python the app runs on, as a command: quoted when its path holds a space, as it would
    otherwise be cut there."""
    python = _slashes(sys.executable)
    return f'"{python}"' if " " in python else python


def placeholders(files: Path | None, folders: dict[str, Path], places: dict[str, Path]) -> dict[str, str]:
    """What each `{name}` stands for on this machine, with forward slashes, which every program and
    shell reads. `files` is the folder the project's tools were fetched into - `{bundle}`, as a
    project's own folder was named once - or None when it lists none for this system."""
    values = {name: _slashes(folder.resolve()) for name, folder in {**folders, **places}.items()}
    values.update(tools=_slashes(tools.path("tracker.py").parent), python=python_command())
    if files is not None:
        values["bundle"] = _slashes(files.resolve())
    return values


def where_you_are(engine: Engine, files: Path | None, folders: dict[str, Path], places: dict[str, Path],
                  about: dict[str, str] | None = None, project_env: Path | None = None,
                  brewfile: Path | None = None) -> str:
    """The section of system.md that tells a session the machine it is on, the same for every
    session of a run. Which shell it has is the engine's to say. `about` is what the project says
    each repository and place is, beside its folder where it says it. `files` is the folder the project had its tools fetched into from its
    tracker (item tools-fetch), when it has any. `project_env` is the folder the project's
    setup script installed its tools in (item project-setup), when it ran. `brewfile` is the
    project's Brewfile, on a machine that has Homebrew on for its sessions (item brew-tools)."""
    values = placeholders(files, folders, places)
    about = about or {}
    here = config.this_system()
    system = {"windows": "Windows", "macos": "macOS", "linux": "Linux"}[here]

    def folder(name: str) -> str:
        return f"  - `{name}`: `{values[name]}`" + (f" - {about[name]}" if about.get(name) else "")

    lines = [
        "# Where you are",
        "",
        "This machine, as AUTOTASK.md and the brief name its folders: where they write `{name}`, it",
        "is this machine's folder of that name, and it is filled in already.",
        "",
        f"- **System:** {system}; {engine.shell()}.",
        f"- **Python:** `{values['python']}` - run the tools with it.",
        f"- **The app's tools** (`tools`): `{values['tools']}`, where `tracker.py` is.",
        *([f"- **The project's tools** (`bundle`): `{values['bundle']}`, its tools in `tools/`, fetched from its tracker."]
          if files is not None else []),
        *([f"- **The project's own tools,** installed by its setup script: `{_slashes(project_env)}`. What it put in "
            f"front of PATH, and the variables it set, are in this session's environment already; `{_slashes(project_env)}/"
            "session-env.txt` lists them."] if project_env is not None else []),
        *([f"- **Installing a tool:** only through Homebrew and the project's Brewfile, `{_slashes(brewfile)}`, which "
           "the loop installs before each session and commits with your work. To add one, add its line there "
           f"(`brew \"jq\"`) and run `{' '.join(brew.install_command(brewfile))}`, then go on. "
           "Never `brew install` directly - the guard refuses it - and there is no root: apt and sudo do not work."]
          if brewfile is not None else []),
        "- **Repositories:**",
        *(folder(name) for name in folders),
    ]
    if places:
        lines += ["- **Other folders,** not repositories, never committed:", *(folder(name) for name in places)]
    return "\n".join(lines) + "\n"


def builds_on(uses: list[dict], folders: dict[str, Path], places: dict[str, Path]) -> str:
    """The section of system.md naming the projects this one uses (item uses): what each says of
    itself, with its repositories - this machine's folder where this project places one of the same
    name, else where it is cloned from - and how to file work there. Empty when it uses none."""
    if not uses:
        return ""
    here = {name: _slashes(folder.resolve()) for name, folder in {**folders, **places}.items()}
    lines = [
        "# Projects this one builds on",
        "",
        "This project uses the projects below. Their documents describe them more fully; read what a",
        "task needs from them. Work that belongs to one of them - a bug in it, something it lacks - is",
        "filed into its tracker, `tracker.py file --into <project> ...`, as AUTOTASK.md says under",
        "Other projects, and not done in its code from here.",
    ]
    for use in uses:
        lines += ["", f"## {use['name']}", ""]
        if use.get("problem"):
            lines.append(f"(What it says of itself is missing: {use['problem']}.)")
        elif use.get("summary"):
            lines.append(use["summary"].replace("\r\n", "\n").strip())
        else:
            lines.append("(Its definition says nothing of itself for other projects yet.)")
        if use.get("note"):
            lines += ["", f"For this project: {use['note'].strip()}"]
        repos = []
        for repo in use.get("repos") or []:
            if repo["name"] in here:
                repos.append(f"  - `{repo['name']}`: `{here[repo['name']]}` on this machine")
            elif repo.get("url"):
                repos.append(f"  - `{repo['name']}`: {repo['url']}")
        if repos:
            lines += ["", "Its repositories:", *repos]
    return "\n".join(lines) + "\n"


def write_system_file(dest: Path, autotask: str, described: str, *, where: str = "",
                      values: dict[str, str] | None = None, uses: str = "") -> Path:
    """AUTOTASK.md, then what the project is, with where the session is after AUTOTASK.md, and this
    machine's folders filled in where AUTOTASK.md and the project's text name them. Given to every
    session as part of its system prompt, so sessions of a project share that start in the prompt
    cache; written once a run, so the whole run works to one version of it.

    `described` is the definition's one description, under `# What the project is` - not the
    script's, which joins its tracker's description and a brief.md: it has no definitions (item
    doc-read)."""
    values = values or {}
    text = fill(autotask, values) + "\n\n---\n\n"
    if where:
        text += where + "\n---\n\n"
    dest.parent.mkdir(parents=True, exist_ok=True)
    # UTF-8 without a BOM.
    text += fill(f"# What the project is\n\n{described.strip()}\n", values)
    if uses:
        # Not filled in: another project's text names its own folders, not this one's.
        text += "\n---\n\n" + uses
    dest.write_bytes(text.encode("utf-8"))
    return dest


def session_variables(
    *,
    author: str,
    scratch: Path,
    tracker: str,
    item: str,
    engine: Engine | None = None,
    account: str | None = None,
    overseer: dict | None = None,
    sign_in: dict | None = None,
    environ: dict[str, str] | None = None,
    project_env: Any = None,
    loop_overseer: dict | None = None,
) -> dict[str, str | None]:
    """The variables a session runs with, as the script's `$SessionEnv`; None removes one.

    `tracker` is what OVERSEER_TRACKER names - the tracker's document name on the server - and
    `item` is `<project>:<handle>`. `overseer` is the worker's: the server, and its key file.
    `loop_overseer` is what the loop itself reaches the tracker with: where its key file is another,
    the guard is told of it too, to keep it from the session as it does the worker's (item rww3).
    `engine`, `account` and `sign_in` are the worker's too: what its program reads is the engine's
    to say (`Engine.session_variables`), the sign-in read from `environ`, the app's own. With no
    engine there are none of those, for what is run beside a session (`agentloop tracker`).
    The template a tracker inherits comes from that server too, so nothing of the machine's
    Overseer is passed on.

    `project_env` is what the project's setup left for its sessions (`setup.SessionEnv`, item
    project-setup): its folders in front of PATH, its variables set. The hooks the program runs,
    the guard among them, and every command of the session inherit them."""
    env: dict[str, str | None] = {
        # tracker.py flags what a session files auto: filed by an agent of its own accord.
        "AGENTIC_LOOP": "1",
        # What signs the comments the session adds to the tracker.
        "AGENT_AUTHOR": author,
        "AGENT_SCRATCH": _slashes(scratch),
        # The agent's own tracker.py commands then reach this project's tracker without naming it.
        "OVERSEER_TRACKER": tracker,
        # And where an item it files into another project came from.
        "OVERSEER_ITEM": item,
        # Where a project's own script finds tracker.py and the Python to run it with, to keep its
        # results in a list of the tracker's own (`tracker.py append`, item bench-record) without
        # ever handling the key: the OVERSEER_* above reach the server for it.
        "AGENTLOOP_TRACKER": _TRACKER_PY,
        "AGENTLOOP_PYTHON": _slashes(sys.executable),
    }
    if overseer:
        env["OVERSEER_URL"] = str(overseer["server"]).rstrip("/")
        env["OVERSEER_KEY_FILE"] = str(config.expand(overseer["keyFile"]).resolve())
        loops = str(config.expand(loop_overseer["keyFile"]).resolve()) if loop_overseer else None
        # None takes away one the app itself was started with, by a session of a loop's.
        env["AGENTLOOP_LOOP_KEY_FILE"] = loops if loops != env["OVERSEER_KEY_FILE"] else None
        # Where tracker.py keeps its copy of each tracker it reads, for the server to send the text
        # again only once it changed: the machine's, shared by every loop on it.
        env["OVERSEER_CACHE"] = _slashes(config.paths().data / "trackers")
    if engine is not None:
        env.update(engine.session_variables(account, sign_in, environ))
    if project_env is not None:
        project_env.apply(env, environ)
    return env


def build_env(variables: dict[str, str | None], base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment the session's process gets: the app's own with the session's variables set
    on a copy, so the app's process, and the next loop's session, never carry this one's."""
    env = dict(os.environ if base is None else base)
    for name, value in variables.items():
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    return env


@dataclass
class Route:
    model: str
    effort: str | None = None


# What the stream says, for whoever watches

@dataclass
class Event:
    """One thing a session did, for the terminal in `agentloop run` and the page's pane.

    kind is `init` (text: the model, data: the event), `session` (text: the id the program gave the
    session, from an engine whose program names its own), `text` (the agent's words), `tool` (text:
    the line describing the call), `tool_error` (text: the first line of the error), `rate`, `result`
    (data: the result event) or `raw` (a line that is not JSON). indent is "  ", or "      " for a
    subagent's own work."""

    kind: str
    text: str = ""
    indent: str = "  "
    data: dict = field(default_factory=dict)


def format_event(event: Event) -> list[str]:
    """The lines the script writes for an event, for a terminal; nothing for those it keeps quiet."""
    if event.kind == "init":
        return [f"  model {event.data.get('model')}, session {event.data.get('session_id')}"]
    if event.kind == "text":
        return [""] + [event.indent + line.rstrip() for line in event.text.strip().split("\n")]
    if event.kind == "tool":
        return [event.indent + "> " + event.text]
    if event.kind == "tool_error":
        return [event.indent + "! " + event.text]
    if event.kind == "raw":
        return [event.text]
    return []


def event_colour(event: Event) -> str | None:
    """The colour the script writes an event's lines in: tool calls and the session's start dark
    grey, a tool's error dark red, the agent's own words in the console's own."""
    return {"init": "DarkGray", "tool": "DarkGray", "tool_error": "DarkRed"}.get(event.kind)


# Running it

@dataclass
class Spent:
    cost: float = 0.0
    input: int = 0
    read: int = 0
    write: int = 0
    output: int = 0
    # The tokens of these that `cost` leaves out, for a program that says no cost and a model the
    # worker gives no price of (item codex-usage).
    unpriced: int = 0


@dataclass
class SessionResult:
    """What `Invoke-Session` returns: the result event (None if the session ended without one),
    the last rate-limit report, what the whole session has used so far, this run's turns and
    time, the model the name it was started with stood for, and its context at its last call."""

    final: dict | None = None
    rate: dict | None = None
    spent: Spent = field(default_factory=Spent)
    turns: int = 0
    ms: int = 0
    model: str | None = None
    context: int = 0
    exit_code: int | None = None
    # A call went through without the guard, and the session was ended for it (item codex-engine).
    unguarded: bool = False
    # Why its account has to be signed in to again, the session having been ended for it (item
    # signed-out).
    signed_out: str | None = None


@dataclass
class SessionSpec:
    """Everything one session needs, made by its caller (item loop): this reads no tracker and no
    settings."""

    # The engine it runs on, and the engine's program, as `Engine.find_program` found it.
    engine: Engine
    program: str
    # The id it is begun or resumed with. A program that names its sessions itself says the name
    # as it begins, and `run_session` puts it here.
    session_id: str
    resume: bool
    prompt: str
    route: Route
    workdir: Path
    system_file: Path | None
    settings: Path | None
    log: Path
    variables: dict[str, str | None]
    # For a kill: running.json, and the item it names.
    state_file: Path | None = None
    item: str | None = None
    # A call that only answers, with no tools (`Engine.command_line`).
    one_turn: bool = False
    # The loop's own folder, for an engine that writes something before each session
    # (`Engine.prepare`).
    loop_dir: Path | None = None
    # The worker's prices, for a program that says what it used and not what that cost.
    prices: dict[str, dict] | None = None


def _popen_options() -> dict:
    # A process group of its own, so that item runner can end the program and everything it started
    # as the OS ends a tree: the group on macOS and Linux, CTRL_BREAK or taskkill /T on Windows.
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


# What differs from one saying of an error to the next: when, and the request's names.
_WHEN = re.compile(r"^\d{4}-\d\d-\d\dT\S+\s+")
_REQUEST = re.compile(r",? *(cf-ray|request id): [^,]*")


class Aside:
    """What a program says on stderr, passed on to where the app's own goes, a line it says again and
    again only once (item signed-out): how many times is said at the end. `heard` is given each."""

    def __init__(self, stream: Any, heard: Callable[[str], None]):
        self._stream, self._heard = stream, heard
        self._times: dict[str, int] = {}
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        with self._stream:
            for raw in self._stream:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                said = _REQUEST.sub("", _WHEN.sub("", line))
                self._times[said] = self._times.get(said, 0) + 1
                if self._times[said] == 1 or not said.strip():
                    self._out(line)
                self._heard(line)

    @staticmethod
    def _out(line: str) -> None:
        # A drive with no room for it, or an app with no stderr, is no reason to end the session.
        try:
            print(line.encode("ascii", errors="backslashreplace").decode("ascii") if sys.stderr.encoding is None
                  else line.encode(sys.stderr.encoding, errors="replace").decode(sys.stderr.encoding), file=sys.stderr, flush=True)
        except (OSError, ValueError, AttributeError):
            pass

    def end(self) -> None:
        """Once the program has ended. What it started may hold its stderr open: not waited for."""
        self._thread.join(5)
        for said, times in list(self._times.items()):
            if times > 1 and said.strip():
                self._out(f"  (said {times} times: {said[:160]})")


def run_session(spec: SessionSpec, on_event: Callable[[Event], None] | None = None, on_start: Callable[[subprocess.Popen], None] | None = None) -> SessionResult:
    """Runs one session to its end, passing what it does to on_event as it goes, and keeping
    every line of its stream in spec.log (`Invoke-Session`). on_start is given the process once
    it runs, for whoever may have to end it. When the program names the session itself, the spec
    and running.json have the name before on_event is told of it. A session whose reader finds a
    call the guard did not see is ended there, with everything it started. No update touches the
    program while it runs (`cliupdate.in_use`)."""
    with cliupdate.in_use(spec.engine.program):
        return _run_session(spec, on_event, on_start)


def _run_session(spec: SessionSpec, on_event: Callable[[Event], None] | None, on_start: Callable[[subprocess.Popen], None] | None) -> SessionResult:
    def heard(event: Event) -> None:
        if event.kind == "session" and event.text and event.text != spec.session_id:
            spec.session_id = event.text
            if spec.state_file:
                write_state(spec.state_file, process.pid, spec)
        if on_event:
            on_event(event)

    spec.engine.prepare(spec)
    reader = spec.engine.reader(heard, spec)
    env = build_env(spec.variables)
    argv = spec.engine.command_line(spec)
    spec.log.parent.mkdir(parents=True, exist_ok=True)
    # stderr is left alone, and goes where the app's own goes, but for an engine that reads it.
    # A one-turn call has no tools to leave anything running with, and nothing ends its job after it.
    process = jobs.start(argv, None if spec.one_turn else spec.variables.get("AGENT_SCRATCH"), cwd=spec.workdir, env=env,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE if spec.engine.reads_stderr else None, **_popen_options())

    def aside(line: str) -> None:
        why = reader.aside(line)
        if why and not reader.result.signed_out:
            reader.result.signed_out = why
            if process.poll() is None:
                from agentloop import runner

                runner.end_tree(process.pid)

    said = Aside(process.stderr, aside) if spec.engine.reads_stderr else None
    try:
        if spec.state_file:
            write_state(spec.state_file, process.pid, spec)
        if on_start:
            on_start(process)
        try:
            process.stdin.write(spec.prompt.encode("utf-8"))
            process.stdin.close()
        except (BrokenPipeError, OSError):
            # A program that ended before reading its prompt says why on its stream, or nowhere.
            pass
        with disk.Log(spec.log) as log:
            for raw in process.stdout:
                line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                log.line(line)
                was = reader.result.unguarded
                reader.line(line)
                if reader.result.unguarded and not was:
                    # runner imports the loop, which imports this.
                    from agentloop import runner

                    runner.end_tree(process.pid)
        reader.result.exit_code = process.wait()
        if said:
            said.end()
        reader.finish()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        process.stdout.close()
        # The session is over, and its program's pid may soon be another program's: a kill between
        # sessions must find no child to end, but still the session to carry on.
        if spec.state_file:
            write_state(spec.state_file, None, spec)
    return reader.result


# Records, and what a session leaves behind

def write_state(path: Path, child: int | None, spec: SessionSpec) -> None:
    """running.json, for a kill: whose program to end - a child of this process - and how to carry
    its session on by hand afterwards. `child` is None once the session has ended."""
    state = {
        "pid": os.getpid(),
        "child": child,
        "session": spec.session_id,
        "item": spec.item,
        "resume": spec.engine.resume_command(spec.session_id, spec.workdir, spec.variables.get(spec.engine.home_variable)),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_bytes(json.dumps(state, separators=(",", ":")).encode("utf-8"))
    except OSError as error:
        # With no room for it a kill ends the loop itself, whose child the session is.
        if not disk.is_full(error):
            raise


def clear_session(engine: Engine, session_id: str, scratch: Path, account: str | None = None) -> None:
    """What a session leaves behind once its item's work is committed: its transcript and its
    scratch folder (`Clear-Session`). Both are kept when it fails, for whoever looks into why, so
    this is called only on success."""
    engine.remove_transcript(session_id, account)
    if scratch.exists():
        shutil.rmtree(scratch, ignore_errors=True)


# The final answer's lines

@dataclass
class FinalLines:
    commit: str | None
    next: str | None
    stop: str | None
    # A merge phase's word on the conflict it was given (item git-sync); the script has neither.
    merged: str | None = None
    unmerged: str | None = None
    # A session's word that it could not put right a commit a hook refused (item commit-refused).
    unfixed: str | None = None


def parse_final(text: str | None) -> FinalLines:
    """The COMMIT, NEXT and STOP_LOOP lines of a session's final answer, matched as
    `Complete-Session` matches them, a merge phase's MERGED or UNMERGED, and a refused commit's UNFIXED. Whether a STOP_LOOP
    counts - only in a result that is not an error - is the caller's to judge."""
    text = text or ""
    commit = re.search(r"(?m)^\s*COMMIT:\s*(.+?)\s*$", text)
    nxt = re.search(r"(?m)^\s*NEXT:\s*`?([A-Za-z0-9][A-Za-z0-9_-]*)", text)
    stop = re.search(r"(?m)^\s*STOP_LOOP:\s*(.+?)\s*$", text)
    merged = re.search(r"(?m)^\s*MERGED:\s*(.+?)\s*$", text)
    unmerged = re.search(r"(?m)^\s*UNMERGED:\s*(.+?)\s*$", text)
    unfixed = re.search(r"(?m)^\s*UNFIXED:\s*(.+?)\s*$", text)
    return FinalLines(commit and commit.group(1), nxt and nxt.group(1), stop and stop.group(1),
                      merged and merged.group(1), unmerged and unmerged.group(1), unfixed and unfixed.group(1))


def _slashes(path: Any) -> str:
    return str(path).replace("\\", "/")


# tracker.py, as a project's script is told where it is: found once, as the app starts.
_TRACKER_PY = _slashes(tools.path("tracker.py"))
