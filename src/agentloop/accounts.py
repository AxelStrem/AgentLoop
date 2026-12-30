"""This machine's accounts, as the settings' workers are on them: adding one as a worker, logging one
in, the default worker, two loops on one account, and the last usage each worker's sessions reported.

What an account is - its folder, whether it is logged in, the command that logs it in - is its
engine's to say (engine.py). A worker's `claude`, `codex` or `opencode` names that folder (docs/settings.md); the
Overseer half is config's.

Differences from the script, each deliberate:
- `accounts login --run` runs the login in the terminal it is given, for `docker exec -it`: claude
  prints an address to open on any machine and takes the code back, with no browser here.
- The last usage a worker's sessions reported is kept, so the page can show it before a loop runs;
  the script only knows it from the stream of the run it is in.
- Going on past a worker's limit (item h87x) is approved for the worker, in its data folder beside
  its usage, so every loop on it sees it; each approval lapses as its window resets.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from agentloop import config, engine, session, usage


# Logging in

def run_login(program: str, worker: config.Worker) -> int:
    """Runs the login in this terminal, with the worker's account folder in its variable, the folder
    made first so that a container's volume holds it. claude prints an address to open on any
    machine and reads the code back, and codex one to enter its code at where there is no display, so
    no browser is needed here."""
    its = engine.of(worker)
    argv = its.login_argv(program, worker.sign_in)
    account = its.account(worker)
    variables: dict[str, str | None] = {its.home_variable: None}
    if account and not worker.sign_in:
        folder = its.home(account)
        folder.mkdir(parents=True, exist_ok=True)
        variables[its.home_variable] = str(folder)
    env = session.build_env(variables)
    if not worker.sign_in and its.login_trouble(account):
        # The file goes first: one written over it would have its owner again (item signed-out).
        subprocess.run([program, "logout"], env=env)
    return subprocess.run(argv, env=env).returncode


# Adding one, and the default

def add_worker(name: str, folder: str | None, path: Path | None = None, its: engine.Engine = engine.CLAUDE) -> config.Settings:
    """A worker on an account of the engine `its`, with no Overseer half, added to the settings. A second worker
    of the name, or on the same account, is refused; the folder need not exist yet, since logging
    in makes it."""
    settings = config.load_settings(path)
    where = settings.path.name
    if not config.NAME.match(name):
        raise config.ConfigError(where, "workers", f'"{name}" is not a name: lower case letters, digits, - and _')
    if settings.worker(name):
        raise config.ConfigError(where, "workers", f'there is a worker named "{name}" already')
    if name == config.AUTO:
        raise config.ConfigError(where, "workers", f'"{config.AUTO}" is kept for a loop that has its worker picked for it: give the worker another name')
    folder = its.normalize(folder)
    other = next((w for w in settings.workers if engine.of(w) is its and its.same_home(its.account(w), folder)), None)
    if other:
        raise config.ConfigError(where, "workers", f"worker {other.name} is on that account already")
    raw = settings.raw
    # A Claude worker is written as it was before there was another engine.
    named = {} if its is engine.CLAUDE else {"engine": its.name}
    raw.setdefault("workers", []).append({"name": name, **named, its.name: folder, "overseer": None})
    return config.save_settings(raw, settings.path)


def set_default(name: str, path: Path | None = None) -> config.Settings:
    """The worker a loop made on the page starts with."""
    settings = config.load_settings(path)
    if not settings.worker(name):
        raise config.ConfigError(settings.path.name, "defaultWorker", f'no worker named "{name}"')
    settings.raw["defaultWorker"] = name
    return config.save_settings(settings.raw, settings.path)


# Two loops on one account

def sharing(worker: str, running: dict[str, str], settings: config.Settings) -> list[str]:
    """The running loops, of `running` (a loop's name to its worker's), already on the account a
    loop on `worker` would run on, by name."""
    mine = settings.worker(worker)
    if mine is None:
        return []
    return [loop for loop, theirs in running.items()
            if (w := settings.worker(theirs)) is not None and engine.same_account(w, mine)]


def sharing_line(worker: str, loops: list[str]) -> str | None:
    if not loops:
        return None
    named = ", ".join(loops)
    verb = "is" if len(loops) == 1 else "are"
    return f"{named} {verb} already running on {worker}'s account; the loops share its 5-hour and weekly usage."


# The last usage reported

def usage_file(worker: str) -> Path:
    return config.paths().data / "workers" / worker / "usage.json"


def save_usage(worker: str, rate: dict, at: float | None = None) -> None:
    """The last `rate_limit_info` a session on this worker reported, and when."""
    _write_whole(usage_file(worker), {"at": time.time() if at is None else at, "rate": rate})


def _write_whole(target: Path, data: dict) -> None:
    """Written to a temporary file and renamed over the old one; several loops in one process may
    write it, so the temporary name is the OS's, not the process's."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".usage.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(data, indent=2) + "\n")
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def last_usage(worker: str) -> tuple[float, dict] | None:
    """When the worker's sessions last reported their usage, and what; None if they never did, or
    the file is not what this writes."""
    try:
        data = json.loads(usage_file(worker).read_text(encoding="utf-8"))
        at, rate = data["at"], data["rate"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(at, (int, float)) or not isinstance(rate, dict):
        return None
    return float(at), rate


# Going on past a worker's limits (item h87x)

def approvals_file(worker: str) -> Path:
    return config.paths().data / "workers" / worker / "approvals.json"


def approvals(worker: str) -> dict[str, float]:
    """Each window going on past whose limit is approved, and when that lapses: when the window
    resets. Nothing, if none was or the file is not what this writes."""
    try:
        data = json.loads(approvals_file(worker).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def over_limit(worker: config.Worker, now: float | None = None) -> usage.Over | None:
    """The window of the worker's last report that is past its limit, unapproved, or None."""
    last = last_usage(worker.name)
    if not last or not worker.enforced_limits:
        return None
    return usage.over_limit(last[1], worker.enforced_limits, approvals(worker.name), time.time() if now is None else now)


# Why going on into the extra usage is refused (item 83ys).
NO_EXTRA_USAGE = ("Going on into extra usage, billed past the plan's allowance, is not approved for a while: "
                  "{worker}'s loops wait for the window to reset, unless its extraUsage setting allows it.")


def approve(worker: config.Worker, window: str | None = None, now: float | None = None) -> usage.Over:
    """Approves going on past the limit the worker is over - `window`'s, or the first - until that
    window resets; the approvals that have lapsed are let go of. A ValueError when it is over none,
    or not over `window`'s, and when it is the extra usage (item 83ys): paid usage is never approved
    for a while, only allowed by the worker's `extraUsage` setting."""
    now = time.time() if now is None else now
    if window == usage.OVERAGE:
        raise ValueError(NO_EXTRA_USAGE.format(worker=worker.name))
    over = over_limit(worker, now)
    if window is not None and (over is None or over.window != window):
        # Over another first, perhaps: `window` is asked of alone, as if the others were approved.
        last = last_usage(worker.name)
        limits = worker.enforced_limits
        only = {window: limits[window]} if limits and window in limits else None
        over = usage.over_limit(last[1], only, approvals(worker.name), now) if last and only else None
    if over is None:
        said = f"its {usage.window_name(window)} limit" if window else "any of its limits"
        raise ValueError(f"{worker.name} is not past {said}: there is nothing to approve.")
    if over.window == usage.OVERAGE:
        raise ValueError(NO_EXTRA_USAGE.format(worker=worker.name))
    kept = {k: v for k, v in approvals(worker.name).items() if v > now}
    kept[over.window] = over.until(now)
    _write_whole(approvals_file(worker.name), kept)
    return over


# Asking the account for its usage now (item zxwv)

# Why a worker on an API key is not asked: it is billed per use, with no window to be past.
NO_WINDOWS = "{worker} signs in with an API key: it is billed per use, and has no usage window to check."

# One check at a time for each worker: a second click while one is asked waits for it, rather than
# asking - and, on extra usage, paying for - a second reply.
_checking: dict[str, threading.Lock] = {}
_checking_guard = threading.Lock()


@dataclass
class CheckedUsage:
    """What asking the account gave: whether the account reported its usage (and that report was kept),
    the limit of the worker's own it is still past, if any, and a line saying so."""

    reported: bool
    over: usage.Over | None
    line: str


def check_usage(worker: config.Worker, setting: str | None = None) -> CheckedUsage:
    """Asks the worker's account for its usage now, with one `Engine.probe`, and keeps the report it
    gives as the worker's last (item zxwv). Its loops pause on the last report a session gave, and
    no session runs while they are paused, so a usage reset done on the account is seen only once
    the old report's window resets; this is what lets them see it sooner. Run only when a person
    asks: on extra usage Claude's probe, one short reply, is billed past the plan, which is why no
    loop runs it by itself (item 83ys); Codex's and OpenCode Go's make no model call. A report still past a limit is kept too, for its reset time is
    the fresh one. `setting` is the program as the machine settings name it, as a loop finds it.

    A ValueError for a worker on an API key, or one whose sign-in variable is not set (naming the
    variable, never its value), or when its program cannot be found."""
    its = engine.of(worker)
    if its.per_use(worker):
        raise ValueError(NO_WINDOWS.format(worker=worker.name))
    try:
        program = its.find_program(setting)
        variables = its.account_variables(its.account(worker), worker.sign_in)
    except session.SessionError as error:
        raise ValueError(str(error)) from None
    with _checking_guard:
        lock = _checking.setdefault(worker.name, threading.Lock())
    with lock:
        # The worker's data folder holds no CLAUDE.md, so the question carries nothing it need not,
        # as a loop's probes are run in its logs folder for.
        folder = usage_file(worker.name).parent
        settings = its.write_settings(folder / "probe-settings.json")
        answer = its.probe(program, variables, settings, folder)
        if answer.rate:
            save_usage(worker.name, answer.rate)
    over = over_limit(worker)
    if not answer.rate:
        return CheckedUsage(False, over, f"{its.name} gave no usage report for {worker.name}: its last usage was left as it was.")
    if over is None:
        return CheckedUsage(True, None, f"{worker.name} is past none of its limits now: its loops go on within seconds.")
    until = f" until it resets {usage.clock(over.resets)}" if over.resets else ""
    return CheckedUsage(True, over, f"{worker.name} is still past its {usage.window_name(over.window)} limit{until}.")
