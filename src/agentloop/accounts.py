"""This machine's accounts: adding one, logging one in, the default worker, and the last usage each
account's sessions reported. What is kept of an account is in `<data>/workers/<name>/`, a worker having
been its own account once (item work-settings).

What an account is - its folder, whether it is logged in, the command that logs it in - is its
engine's to say (engine.py). An account's `claude`, `codex` or `opencode` names that folder (docs/settings.md); the
Overseer half is config's.

Differences from the script, each deliberate:
- `accounts login --run` runs the login in the terminal it is given, for `docker exec -it`: claude
  prints an address to open on any machine and takes the code back, with no browser here.
- The last usage an account's sessions reported is kept, so the page can show it before a loop runs;
  the script only knows it from the stream of the run it is in.
- Going on past an account's limit (item h87x) is approved for the account, in its data folder beside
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

from agentloop import config, engine, session, usage, work


# Logging in

def run_login(program: str, account: config.Account) -> int:
    """Runs the login in this terminal, with the account's folder in its variable, the folder
    made first so that a container's volume holds it. claude prints an address to open on any
    machine and reads the code back, and codex one to enter its code at where there is no display, so
    no browser is needed here."""
    its = engine.of(account)
    argv = its.login_argv(program, account.sign_in)
    named = its.account(account)
    variables: dict[str, str | None] = {its.home_variable: None}
    if named and not account.sign_in:
        folder = its.home(named)
        folder.mkdir(parents=True, exist_ok=True)
        variables[its.home_variable] = str(folder)
    env = session.build_env(variables)
    if not account.sign_in and its.login_trouble(named):
        # The file goes first: one written over it would have its owner again (item signed-out).
        subprocess.run([program, "logout"], env=env)
    return subprocess.run(argv, env=env).returncode


# Adding one, and the default

# The worker the first account added is given, so that a loop has one to be on.
FIRST_WORKER = "main"


def add_account(name: str, folder: str | None, path: Path | None = None, its: engine.Engine = engine.CLAUDE,
                worker: str | None = None) -> config.Settings:
    """An account of the engine `its` added to the settings, and to the accounts of `worker` when one is
    named. With no worker yet, one is made too, `main`, with no Overseer half and every kind of work on
    that account's engine - but for the build after a failed one, which is on Claude alone, as it was
    before workers said so. A second account of the name, or on the same folder, is refused; the folder
    need not exist yet, since logging in makes it."""
    settings = config.load_settings(path)
    where = settings.path.name
    if not config.NAME.match(name):
        raise config.ConfigError(where, "accounts", f'"{name}" is not a name: lower case letters, digits, - and _')
    if settings.account(name):
        raise config.ConfigError(where, "accounts", f'there is an account named "{name}" already')
    folder = its.normalize(folder)
    other = next((a for a in settings.accounts if engine.of(a) is its and its.same_home(its.account(a), folder)), None)
    if other:
        raise config.ConfigError(where, "accounts", f"{other.name} is that account already")
    raw = settings.raw
    if worker is not None and (settings.worker(worker) is None and (settings.workers or worker != FIRST_WORKER)):
        raise config.ConfigError(where, "workers", f'no worker named "{worker}"')
    raw.setdefault("accounts", []).append({"name": name, "engine": its.name, its.name: folder})
    if not settings.workers:
        rows = [row for row in config.WORK_ROWS if row != "retry" or its is engine.CLAUDE]
        raw["workers"] = [{"name": FIRST_WORKER, "accounts": [name], "overseer": None,
                           "work": {row: {"engine": its.name} for row in rows}}]
    elif worker is not None:
        entry = next(w for w in raw["workers"] if w["name"] == worker)
        entry["accounts"] = [*(entry.get("accounts") or []), name]
    return config.save_settings(raw, settings.path)


def rows_of(settings: config.Settings, worker: str, name: str) -> list[str]:
    """The rows of a worker's table that run on an account."""
    found = settings.worker(worker)
    return [row for row in config.WORK_ROWS if found and any(name in c.accounts for c in work.choices(found, None, row, None, settings.accounts))]


def set_default(name: str, path: Path | None = None) -> config.Settings:
    """The worker a loop made on the page starts with."""
    settings = config.load_settings(path)
    if not settings.worker(name):
        raise config.ConfigError(settings.path.name, "defaultWorker", f'no worker named "{name}"')
    settings.raw["defaultWorker"] = name
    return config.save_settings(settings.raw, settings.path)


# The last usage reported

def usage_file(account: str) -> Path:
    return config.paths().data / "workers" / account / "usage.json"


def save_usage(account: str, rate: dict, at: float | None = None) -> None:
    """The last `rate_limit_info` a session on this account reported, and when."""
    _write_whole(usage_file(account), {"at": time.time() if at is None else at, "rate": rate})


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


def last_usage(account: str) -> tuple[float, dict] | None:
    """When the account's sessions last reported their usage, and what; None if they never did, or
    the file is not what this writes."""
    try:
        data = json.loads(usage_file(account).read_text(encoding="utf-8"))
        at, rate = data["at"], data["rate"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(at, (int, float)) or not isinstance(rate, dict):
        return None
    return float(at), rate


# Going on past an account's limits (item h87x)

def approvals_file(account: str) -> Path:
    return config.paths().data / "workers" / account / "approvals.json"


def approvals(account: str) -> dict[str, float]:
    """Each window going on past whose limit is approved, and when that lapses: when the window
    resets. Nothing, if none was or the file is not what this writes."""
    try:
        data = json.loads(approvals_file(account).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def over_limit(account: config.Account, now: float | None = None) -> usage.Over | None:
    """The window of the account's last report that is past its limit, unapproved, or None."""
    last = last_usage(account.name)
    if not last or not account.enforced_limits:
        return None
    return usage.over_limit(last[1], account.enforced_limits, approvals(account.name), time.time() if now is None else now)


# Why going on into the extra usage is refused (item 83ys).
NO_EXTRA_USAGE = ("Going on into extra usage, billed past the plan's allowance, is not approved for a while: "
                  "{account}'s loops wait for the window to reset, unless its extraUsage setting allows it.")


def approve(account: config.Account, window: str | None = None, now: float | None = None) -> usage.Over:
    """Approves going on past the limit the account is over - `window`'s, or the first - until that
    window resets; the approvals that have lapsed are let go of. A ValueError when it is over none,
    or not over `window`'s, and when it is the extra usage (item 83ys): paid usage is never approved
    for a while, only allowed by the account's `extraUsage` setting."""
    now = time.time() if now is None else now
    if window == usage.OVERAGE:
        raise ValueError(NO_EXTRA_USAGE.format(account=account.name))
    over = over_limit(account, now)
    if window is not None and (over is None or over.window != window):
        # Over another first, perhaps: `window` is asked of alone, as if the others were approved.
        last = last_usage(account.name)
        limits = account.enforced_limits
        only = {window: limits[window]} if limits and window in limits else None
        over = usage.over_limit(last[1], only, approvals(account.name), now) if last and only else None
    if over is None:
        said = f"its {usage.window_name(window)} limit" if window else "any of its limits"
        raise ValueError(f"{account.name} is not past {said}: there is nothing to approve.")
    if over.window == usage.OVERAGE:
        raise ValueError(NO_EXTRA_USAGE.format(account=account.name))
    kept = {k: v for k, v in approvals(account.name).items() if v > now}
    kept[over.window] = over.until(now)
    _write_whole(approvals_file(account.name), kept)
    return over


# Asking the account for its usage now (item zxwv)

# Why an account on an API key is not asked: it is billed per use, with no window to be past.
NO_WINDOWS = "{account} signs in with an API key: it is billed per use, and has no usage window to check."

# One check at a time for each account: a second click while one is asked waits for it, rather than
# asking - and, on extra usage, paying for - a second reply.
_checking: dict[str, threading.Lock] = {}
_checking_guard = threading.Lock()


@dataclass
class CheckedUsage:
    """What asking the account gave: whether the account reported its usage (and that report was kept),
    the limit of its own it is still past, if any, and a line saying so."""

    reported: bool
    over: usage.Over | None
    line: str


def check_usage(account: config.Account, setting: str | None = None) -> CheckedUsage:
    """Asks the account for its usage now, with one `Engine.probe`, and keeps the report it
    gives as its last (item zxwv). Its loops pause on the last report a session gave, and
    no session runs while they are paused, so a usage reset done on the account is seen only once
    the old report's window resets; this is what lets them see it sooner. Run only when a person
    asks: on extra usage Claude's probe, one short reply, is billed past the plan, which is why no
    loop runs it by itself (item 83ys); Codex's and OpenCode Go's make no model call. A report still past a limit is kept too, for its reset time is
    the fresh one. `setting` is the program as the machine settings name it, as a loop finds it.

    A ValueError for an account on an API key, or one whose sign-in variable is not set (naming the
    variable, never its value), or when its program cannot be found."""
    its = engine.of(account)
    if its.per_use(account):
        raise ValueError(NO_WINDOWS.format(account=account.name))
    try:
        program = its.find_program(setting)
        variables = its.account_variables(its.account(account), account.sign_in)
    except session.SessionError as error:
        raise ValueError(str(error)) from None
    with _checking_guard:
        lock = _checking.setdefault(account.name, threading.Lock())
    with lock:
        # The account's data folder holds no CLAUDE.md, so the question carries nothing it need not,
        # as a loop's probes are run in its logs folder for.
        folder = usage_file(account.name).parent
        settings = its.write_settings(folder / "probe-settings.json")
        answer = its.probe(program, variables, settings, folder)
        if answer.rate:
            save_usage(account.name, answer.rate)
    over = over_limit(account)
    if not answer.rate:
        return CheckedUsage(False, over, f"{its.name} gave no usage report for {account.name}: its last usage was left as it was.")
    if over is None:
        return CheckedUsage(True, None, f"{account.name} is past none of its limits now: its loops go on within seconds.")
    until = f" until it resets {usage.clock(over.resets)}" if over.resets else ""
    return CheckedUsage(True, over, f"{account.name} is still past its {usage.window_name(over.window)} limit{until}.")
