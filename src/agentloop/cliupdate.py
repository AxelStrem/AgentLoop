"""The programs sessions run on - claude and codex - kept up to date (item brew-cli-updates).

Homebrew updates nothing by itself, and Claude Code's documentation does not say that a `claude -p`
does, which is all a loop runs. So the app looks for a newer version:

- as `agentloop serve` starts, before it starts the loops nobody ended: a deploy is when no session
  is running;
- as a loop starts and between its items, at most every `EVERY` seconds for each program.

How a program is updated follows from where it really is, its links resolved (`kind_of`):

| where | what runs |
| --- | --- |
| a Homebrew cask, `Caskroom/<cask>` | `brew update`, then `brew upgrade --cask <cask>` |
| the cask `claude-code` | it is replaced by `claude-code@latest`: the first follows the stable channel, about a week behind |
| a Homebrew formula, `Cellar/<formula>` | `brew update`, then `brew upgrade --formula <formula>` |
| claude's own install, `~/.local/share/claude` | `claude update` |
| codex's own install, `~/.codex/packages` | the container's `agentloop-ensure-codex`, else `codex update` |
| anywhere else - npm, WinGet | nothing: said once, and left to the person |

An update never happens under a running session, since upgrading a cask deletes the version it
replaces. Every session holds a lock of its own while it runs (`in_use`), which the OS lets go of
if its loop dies; an update holds `update.lock`, looks for a session on the program, and leaves it
for later when there is one. A session, and a loop looking for its program, wait for `update.lock`.

A failed update is said and the loop goes on with the version it has. While brew replaces a cask
there is a moment with none: `replacing.json` says so, and `settle`, which every loop and serve
call as they start, puts the program back if something ended the app in that moment.

The machine setting `updateClis: false`, or AGENTLOOP_UPDATE_CLIS=0 in the environment, turns all of
this off. A codex pinned by CODEX_RELEASE is left alone, as is a claude whose own switches
(DISABLE_UPDATES, DISABLE_AUTOUPDATER, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC) are set.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator

from agentloop import config

SWITCH = "AGENTLOOP_UPDATE_CLIS"
# How long a program that was looked at is left before a loop looks again.
EVERY = 6 * 3600
# How long one command may take: a download of some 200 MB, on a slow line.
LIMIT = 900
# How long a session, or a loop starting, waits for an update to be done with its program.
WAIT = 1800

STABLE, LATEST = "claude-code", "claude-code@latest"

Say = Callable[[str], None]
# Given a command that a kill may end, and None once it has ended.
OnStart = Callable[["subprocess.Popen | None"], None]


class UpdateError(Exception):
    """An update that did not succeed; its message is for the person."""


class Stopped(Exception):
    """A stop or a kill was asked for between two of an update's commands."""


@dataclass
class Kind:
    """How a program was installed: "cask", "formula", "native" or "other"; and for Homebrew's, the
    cask or formula, and the brew that has it."""

    name: str
    token: str = ""
    brew: str = ""


def enabled() -> bool:
    if os.environ.get(SWITCH) == "0":
        return False
    try:
        return config.load_settings().update_clis
    except (config.ConfigError, OSError):
        return False


def _folder() -> Path:
    return config.paths().data / "cli"


def _update_lock() -> Path:
    return _folder() / "update.lock"


def _sessions() -> Path:
    return _folder() / "sessions"


def _replacing() -> Path:
    return _folder() / "replacing.json"


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


# How a program was installed

def kind_of(program: str, engine: str) -> Kind:
    real = Path(os.path.realpath(program))
    parts = real.parts
    for folder, name in (("Caskroom", "cask"), ("Cellar", "formula")):
        if folder in parts[:-1]:
            at = parts.index(folder)
            # The brew of the prefix it is in, not another on PATH: a Mac can have two.
            beside = Path(*parts[:at]) / "bin" / "brew"
            return Kind(name, parts[at + 1], str(beside) if beside.is_file() else shutil.which("brew") or "")
    joined = "/".join(parts)
    # On Windows ~/.local/bin/claude.exe is a copy of the version in use, not a link to it.
    own = Path(program).parent == Path.home() / ".local" / "bin"
    if engine == "claude" and ("/share/claude/versions/" in joined or (own and config.this_system() == "windows")):
        return Kind("native")
    if engine == "codex" and "/.codex/packages/" in joined:
        return Kind("native")
    return Kind("other")


def held_back(engine: str) -> bool:
    """Whether the person's own switches say this program is not to be updated."""
    given = os.environ.get
    if engine == "codex":
        return (given("CODEX_RELEASE") or "latest") != "latest"
    # The last counts whatever its value, "0" too, as claude itself reads it.
    return any((given(k) or "0").lower() not in ("0", "false") for k in ("DISABLE_UPDATES", "DISABLE_AUTOUPDATER")) \
        or bool(given("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"))


# Sessions and updates, kept apart

@contextlib.contextmanager
def in_use(engine: str) -> Iterator[None]:
    """Held around a session: no update touches its program until it ends. It waits for one that is
    being made. Files that cannot be written keep no session from running."""
    if not enabled():
        yield
        return
    from agentloop import loop

    with contextlib.ExitStack() as stack:
        path = _sessions() / f"{engine}-{os.getpid()}-{uuid.uuid4().hex[:8]}.lock"
        with contextlib.suppress(OSError, loop.Held):
            # Taken under the update's lock, so that an update beginning now either sees this
            # session or is waited for.
            with loop.file_lock(_update_lock(), WAIT):
                stack.enter_context(loop.file_lock(path))
        try:
            yield
        finally:
            stack.close()
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)


def _busy(engine: str) -> bool:
    """Whether a session runs on the engine. Called under the update's lock, when none can begin, so
    the file of one that died is cleared away here."""
    from agentloop import loop

    busy = False
    for path in _sessions().glob(f"{engine}-*.lock"):
        if loop.lock_held(path):
            busy = True
        else:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
    return busy


def settle(say: Say) -> None:
    """Before a program is looked for: waits for an update being made, during which it may be
    missing for a moment, and puts back one that an update cut off left missing."""
    if not enabled() or not _update_lock().exists():
        return
    from agentloop import loop

    with contextlib.suppress(OSError, loop.Held):
        with loop.file_lock(_update_lock(), WAIT):
            _put_back(say)


def _put_back(say: Say) -> None:
    left = _read(_replacing())
    program, brew, cask = (left.get(k) for k in ("program", "brew", "cask"))
    if program and brew and cask and not os.path.exists(program):
        say(f"{cask} was being replaced when AgentLoop was cut off: installing it again.")
        try:
            _install(brew, cask, program)
        except UpdateError as error:
            # Kept, so that the next start tries again.
            say(f"{cask} could not be installed again: {error}. Install it by hand: brew install --cask {cask}")
            return
    _replacing().unlink(missing_ok=True)


# Running the commands

def _run(argv: list[str], on_start: OnStart | None = None, stopped: Callable[[], bool] | None = None, **more: str) -> str:
    """One command to its end, and what it printed; an UpdateError when it fails or takes too long.
    It has a process group of its own, so that it can be ended with all it started. One that must
    not be cut off is given no `on_start`: a kill then ends the loop, and the command finishes."""
    from agentloop import runner, session

    what = f"{Path(argv[0]).stem} {' '.join(argv[1:])}".strip()
    env = {**os.environ, "NONINTERACTIVE": "1", "HOMEBREW_NO_AUTO_UPDATE": "1", "HOMEBREW_NO_ENV_HINTS": "1", **more}
    try:
        process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   **session._popen_options())
    except OSError as error:
        raise UpdateError(f"{what} could not be started ({type(error).__name__})") from None
    if on_start:
        on_start(process)
    try:
        output, _ = process.communicate(timeout=LIMIT)
    except subprocess.TimeoutExpired:
        runner.end_tree(process.pid)
        process.kill()
        process.communicate()
        raise UpdateError(f"{what} was ended after {LIMIT // 60} minutes") from None
    finally:
        if on_start:
            on_start(None)
    if stopped and stopped():
        raise Stopped
    text = output.decode("utf-8", "replace").strip()
    if process.returncode != 0:
        last = text.splitlines()[-1].strip() if text else "it printed nothing"
        raise UpdateError(f"{what} ended with exit code {process.returncode}: {last}")
    return text


def version(program: str) -> str | None:
    try:
        done = subprocess.run([program, "--version"], stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = done.stdout.decode("utf-8", "replace").strip()
    return text.splitlines()[0] if done.returncode == 0 and text else None


def _install(brew: str, cask: str, program: str) -> None:
    _run([brew, "install", "--cask", cask])
    if not os.path.exists(program):
        # Brew takes a cask it has a record of for installed, whatever became of its link.
        _run([brew, "reinstall", "--cask", cask])
    if not os.path.exists(program):
        raise UpdateError(f"brew installed {cask}, but left no {Path(program).name}")


@contextlib.contextmanager
def _journal(brew: str, cask: str, program: str) -> Iterator[None]:
    """`replacing.json` while a cask is replaced. It stays when the program is missing afterwards."""
    from agentloop import loop

    loop.write_json(_replacing(), {"brew": brew, "cask": cask, "program": program})
    try:
        yield
    finally:
        if os.path.exists(program):
            _replacing().unlink(missing_ok=True)


def _upgrade_cask(kind: Kind, program: str) -> None:
    with _journal(kind.brew, kind.token, program):
        try:
            _run([kind.brew, "upgrade", "--cask", kind.token])
        finally:
            if not os.path.exists(program):
                _install(kind.brew, kind.token, program)


def _to_latest(kind: Kind, program: str, say: Say, step: Callable[[list[str]], str]) -> None:
    """`claude-code` replaced by `claude-code@latest`. The two conflict, so one goes before the
    other comes: the new one is downloaded first, and the old one put back if it will not install.
    Never with --zap, which deletes claude's settings and logins."""
    step([kind.brew, "fetch", "--cask", LATEST])
    with _journal(kind.brew, LATEST, program):
        _run([kind.brew, "uninstall", "--cask", STABLE])
        try:
            _install(kind.brew, LATEST, program)
        except UpdateError as error:
            _install(kind.brew, STABLE, program)
            raise UpdateError(f"{LATEST} could not be installed, so {STABLE} was put back: {error}") from None
    say(f"claude now comes from Homebrew's {LATEST}, in place of {STABLE}, which is about a week behind.")


# An update

def update(program: str, engine: str, say: Say, *, deploy: bool = False, on_start: OnStart | None = None,
           stopped: Callable[[], bool] | None = None) -> bool:
    """Looks for a newer version of the program and installs it, as the module says. Whether it was
    looked at: not when that is off or not yet due, or a session is on it. On a `deploy`, Homebrew's
    is always due. It raises nothing: what went wrong is said, and the version there is kept."""
    if not enabled() or held_back(engine):
        return False
    from agentloop import loop

    try:
        with loop.file_lock(_update_lock(), 1.0):
            _put_back(say)
            kind = kind_of(program, engine)
            checked = _folder() / "checked.json"
            seen = _read(checked)
            last = seen.get(program) if isinstance(seen.get(program), dict) else {}
            due = not 0 <= time.time() - last.get("at", 0) < EVERY
            if not due and not (deploy and kind.name in ("cask", "formula")):
                return False
            if kind.name != "other" and _busy(engine):
                return False
            if kind.name != "other":
                _one(kind, program, engine, say, on_start, stopped)
            elif not last.get("left"):
                say(f"{engine} is not updated by AgentLoop: it was installed neither by Homebrew nor by {engine}'s own installer.")
            loop.write_json(checked, {**seen, program: {"at": time.time(), "left": kind.name == "other"}})
            return True
    except loop.Held:
        # Another loop is at it.
        return False
    except Stopped:
        return False
    except OSError as error:
        say(f"{engine} could not be looked at for an update ({type(error).__name__}).")
        return False


def _one(kind: Kind, program: str, engine: str, say: Say, on_start: OnStart | None, stopped: Callable[[], bool] | None) -> None:
    def step(argv: list[str]) -> str:
        return _run(argv, on_start, stopped)

    before = version(program)
    say(f"Looking for a newer {engine} than {before or 'the one here'}.")
    try:
        if kind.name == "native":
            ensure = shutil.which("agentloop-ensure-codex") if engine == "codex" and os.environ.get("AGENTLOOP_CODEX") == "1" else None
            printed = step([ensure] if ensure else [program, "update"])
            if ensure and "could not be updated" in printed:
                # It ends well with a codex to go on with, updated or not.
                raise UpdateError("OpenAI's installer failed")
        elif not kind.brew:
            raise UpdateError("Homebrew installed it, but brew was not found")
        else:
            # Said outright: brew's own update before an upgrade can be set to once a day, as the
            # container image has it.
            step([kind.brew, "update", "--quiet"])
            if kind.name == "formula":
                _run([kind.brew, "upgrade", "--formula", kind.token])
            elif kind.token == STABLE:
                _to_latest(kind, program, say, step)
            else:
                _upgrade_cask(kind, program)
    except UpdateError as error:
        if os.path.exists(program):
            say(f"{engine} could not be updated, and stays at {version(program) or 'the version it had'}: {error}")
        else:
            say(f"{engine} is missing after an update that failed: {error}. The next start tries to install it again.")
        return
    after = version(program)
    if after != before:
        say(f"{engine} was updated: {before or 'unknown'} to {after or 'unknown'}.")


def on_deploy(say: Say) -> None:
    """As `serve` starts, before any loop does: every program the accounts' sessions run on."""
    from agentloop import engine, session

    settle(say)
    try:
        settings = config.load_settings()
    except config.ConfigError:
        return
    for its in {engine.of(a).program: engine.of(a) for a in settings.accounts}.values():
        try:
            program = its.find_program(its.setting(settings))
        except session.SessionError:
            continue
        update(program, its.program, say, deploy=True)


def then(start: Callable[[], object], say: Say) -> threading.Thread:
    """`on_deploy`, and then `start`, beside the page, which is not kept waiting for a download."""

    def work() -> None:
        try:
            on_deploy(say)
        except Exception as error:  # The loops start whatever became of the update.
            say(f"The programs sessions run on could not be updated ({type(error).__name__}).")
        start()

    thread = threading.Thread(target=work, name="cli-update", daemon=True)
    thread.start()
    return thread
