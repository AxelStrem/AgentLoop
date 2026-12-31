"""The `auto` worker (item auto-worker-choice): a loop whose worker is `auto` picks one of the
settings' workers itself, before each item it takes afresh, by the usage each account has left, the
other loops at work on it and on the same tracker, and spreading the work.

What it reads, each read whole when a pick is made:
- each worker's last usage report (`accounts.last_usage`) and its own limits and approvals
  (item h87x);
- `<data>/workers/auto.json`, where every loop of this machine says which worker it is on, the
  tracker it works and whether a session of it is at work, and where each pick is remembered.
  Several loops, each a process of its own, write it, always under `auto.lock` beside it, and the
  pick and the record of it are made under the one lock, so that two auto loops picking at once
  do not both take the same idle account. A loop whose run lock is not held any more is gone, and
  its line is not counted (`alive`, which loop.py gives).

Only this machine's loops are seen. Another machine's use of a shared account shows only in the
usage that account's sessions report.

The candidates are the workers that reach the loop's tracker on the server it is reached on: the
loop's own, else that of its base worker (`config.auto_base`). The loop itself goes on as that one
account whichever worker is picked - the queue, the claims, its own comments - while a session has
its worker's key, so that what it writes is by its worker's account (item rww3,
`config.session_overseer`). An account that may not edit the tracker is found out by the loop, which
gives its worker as `refused`. The candidates also have the base worker's `assignedOnly` (item
assigned-only), so that which items the loop may take does not change from one to the next; when
that is set, they have its key file too, since the items are those of the loop's account. Which
workers take part is the run setting `autoWorkers` (item auto-select-agent-modes), the machine's
defaults and then the loop's own, worker by worker: "exclude" leaves a worker out, "include" judges
it with the rest, and "force" picks it before the others whatever weekly usage it has left - its
week is to be spent first - as long as its 5-hour window has room (FORCE_ROOM5); with less, it is
judged with the rest on its score, the week still not counted against it. A worker the setting does
not name is "include" on Claude and "exclude" on Codex and OpenCode Go, so that work planned for
Claude's models goes to another company's only when the owner says so. Two workers on one Claude
folder are one account (`engine.same_account`): they share its usage report, the newest either of
them kept, and its count of loops at work.

Which items a worker may take may be set by their tags too, for each loop (`workerTags`, item
account-tag-rules), and by their level, for each worker (`levels`, item worker-levels). The pick is made before the item is known, so the loop gives `tracker.py next`
the rules of the workers not blocked, which offers the first item one of them may take; when the
worker picked is not among those, it picks again, `only` from them (`Run._suit`).

The script has nothing like it: one run of it is on one account.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agentloop import accounts, commits, config, engine, session, signin, usage

WEEK = 7 * 24 * 3600

# The weights of the pick, together so that they are tuned in one place.
# The share of a 5-hour window one task is guessed to use: each loop at work on an account takes
# it off what is left before the account is judged.
TASK5 = 0.15
# What is left of the 5-hour window, after the tasks at work on it, at or above which it costs the
# account nothing: below it the score falls in proportion, to FLOOR5 at nothing left.
ROOM5 = 0.3
FLOOR5 = 0.1
# How much each loop already at work on an account divides its score by, beyond the 5-hour room
# it takes: 0.35 lets an idle account of about the same usage win, and one with about twice the
# weekly usage left still win though two loops work on it.
SPREAD = 0.35
# The weekly score is the weekly share left per share of the week left. The share of the week
# left is floored, so that an account that resets within hours does not outweigh every other;
# the score is capped for the same reason.
WEEK_FLOOR = 0.05
WEEK_CAP = 3.0
# An account with no report yet: taken as half used, in both windows, so that it is tried
# without beating an account known to have more left.
UNKNOWN_USED = 0.5
# The account this loop was on for its last item counts this much of its score, so that two
# accounts about equal take turns rather than one taking every item.
LAST_FACTOR = 0.9
# A forced worker goes before every other while what is left of its 5-hour window, after the tasks
# at work on it, is at least this much.
FORCE_ROOM5 = ROOM5
# A report that refuses the account and names no reset holds it for this long after it came.
REFUSAL_HOLDS = 3600


def registry_file() -> Path:
    return config.paths().data / "workers" / "auto.json"


def _lock_file() -> Path:
    return config.paths().data / "workers" / "auto.lock"


def _read() -> dict:
    try:
        data = json.loads(registry_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"loops": {}, "picked": {}}
    if not isinstance(data, dict):
        return {"loops": {}, "picked": {}}
    loops = data.get("loops") if isinstance(data.get("loops"), dict) else {}
    picked = data.get("picked") if isinstance(data.get("picked"), dict) else {}
    return {"loops": loops, "picked": picked}


def _write(data: dict) -> None:
    accounts._write_whole(registry_file(), data)


def note(loop: str, project: str, tracker: str, worker: str, busy: bool, now: float | None = None) -> None:
    """This loop's line: the worker it is on, its tracker, and whether a session of it is at work
    or about to be (`busy`) rather than waiting for work or for a limit."""
    with commits._file_lock(_lock_file()):
        data = _read()
        data["loops"][loop] = {"project": project, "tracker": tracker, "worker": worker, "busy": busy,
                               "at": time.time() if now is None else now}
        _write(data)


def leave(loop: str) -> None:
    """This loop's line taken out, as its run ends."""
    with commits._file_lock(_lock_file()):
        data = _read()
        if data["loops"].pop(loop, None) is not None:
            _write(data)


# The pick

@dataclass
class Judged:
    """One candidate as the pick judged it: its score, or why it is blocked, and what the line
    saying the pick shows of it."""

    worker: config.Worker
    score: float = 0.0
    blocked: str | None = None
    # When what blocks it ends, if known.
    until: float | None = None
    left5: float | None = None
    left7: float | None = None
    days7: float | None = None
    running: int = 0
    same_tracker: bool = False
    reported: bool = True
    forced: bool = False
    # What is left of its 5-hour window after the tasks at work on it.
    spare5: float | None = None

    def line(self) -> str:
        if self.blocked:
            return f"{self.worker.name}: {self.blocked}"
        if not self.reported:
            said = "no usage reported yet"
        else:
            five = f"5-hour {_percent(self.left5)} left" if self.left5 is not None else "5-hour not reported"
            week = (f"weekly {_percent(self.left7)} left with {self.days7:.1f} of 7 days to go" if self.left7 is not None
                    and self.days7 is not None else f"weekly {_percent(self.left7)} left" if self.left7 is not None
                    else "weekly not reported")
            said = f"{week}, {five}"
        if self.running:
            said += f", {self.running} other {'loop' if self.running == 1 else 'loops'} at work on its account"
        if self.same_tracker:
            said += ", another loop is on this tracker with it"
        if self.forced:
            said += ", forced"
        return f"{self.worker.name}: {said} (score {self.score:.2f})"


@dataclass
class Picked:
    """What a pick came to: the worker, or None when every candidate is blocked - then `until`, the
    soonest any of them is free again, if known - and each candidate as judged, best first.
    `left_out` says why each worker `autoWorkers` lets take part is no candidate all the same."""

    worker: config.Worker | None
    judged: list[Judged] = field(default_factory=list)
    until: float | None = None
    left_out: dict[str, str] = field(default_factory=dict)

    def left_line(self) -> str:
        """The workers left out and why, or nothing."""
        return "Left out: " + "; ".join(f"{name} ({why})" for name, why in self.left_out.items()) if self.left_out else ""

    def line(self) -> str:
        if self.worker is None:
            return "Auto: every worker is blocked - " + "; ".join(j.line() for j in self.judged)
        chosen = next(j for j in self.judged if j.worker.name == self.worker.name)
        rest = [j.line() for j in self.judged if j is not chosen]
        return f"Auto: picked {chosen.line()}" + (f". The others: {'; '.join(rest)}" if rest else "")


def _percent(share: float | None) -> str:
    return f"{round(max(0.0, share or 0.0) * 100)}%"


def mode(worker: config.Worker, modes: dict | None) -> str:
    """How a worker takes part in a pick, by the run setting `autoWorkers`: its own entry, else
    "include" on Claude and "exclude" on any other engine."""
    named = (modes or {}).get(worker.name)
    if named in config.AUTO_MODES:
        return named
    return "include" if engine.of(worker) is engine.CLAUDE else "exclude"


def candidates(settings: config.Settings, loop: config.Loop, modes: dict | None = None,
               refused: dict[str, str] | None = None) -> list[config.Worker]:
    """The workers an auto loop may be on: those `autoWorkers` (`modes`) does not exclude, that
    reach its tracker on the server it is reached on, with a key file that is there, whose sign-in
    is there to use - a token or key variable set, or the folder of a login - in the settings'
    order, and that take only assigned items if its base worker does, and any if it does not. Not
    one `refused` names, whose account may not work the tracker."""
    out = {**(refused or {}), **left_out(settings, loop)}
    return [w for w in settings.workers if mode(w, modes) != "exclude" and w.name not in out]


def left_out(settings: config.Settings, loop: config.Loop) -> dict[str, str]:
    """Why each worker that cannot take part in the loop's pick cannot, by its name (item
    auto-left-out), whatever `autoWorkers` says of it: the page asks it for a mode not saved yet.
    A key file is named by its path, as the settings do, and never read."""
    reach = config.overseer_for(settings, loop, config.AUTO)
    base = config.auto_base(settings, loop)
    out = {}
    for w in settings.workers:
        why = _unreached(settings, loop, w, reach, base) or _other_items(settings, loop, w, reach, base) or _no_sign_in(w)
        if why:
            out[w.name] = why
    return out


def _unreached(settings: config.Settings, loop: config.Loop, w: config.Worker, reach: dict | None,
               base: config.Worker | None) -> str | None:
    theirs = config.overseer_for(settings, loop, w.name)
    if not theirs or not reach or base is None:
        return "names no server to reach the tracker with"
    if _server(theirs) != _server(reach):
        return f"reaches the tracker on another server ({_server(theirs)}) than {base.name} ({_server(reach)})"
    # The loop's own key file, when it is that one, is looked for before the loop starts.
    if not same_key(theirs, reach) and not config.expand(str(theirs.get("keyFile") or "")).is_file():
        return f"its key file ({theirs.get('keyFile')}) is not there"
    return None


def _other_items(settings: config.Settings, loop: config.Loop, w: config.Worker, reach: dict | None,
                 base: config.Worker | None) -> str | None:
    if base is None:
        return None
    if w.assigned_only == base.assigned_only:
        # The loop's queue is its own account's, which would give this one another's items.
        if w.assigned_only and not same_key(config.overseer_for(settings, loop, w.name), reach):
            return f"takes only the items assigned to its own account, and the loop takes those of {base.name}'s"
        return None
    if w.assigned_only:
        return f"takes only the items assigned to it, and {base.name} takes any"
    return f"takes any item, and {base.name} only those assigned to it"


def _no_sign_in(w: config.Worker) -> str | None:
    its = engine.of(w)
    if w.sign_in:
        try:
            its.sign_in_variables(w.sign_in)
        except session.SessionError:
            kind, variable = next(iter(w.sign_in.items()))
            if os.environ.get(variable):
                return f"cannot sign in to {its.name} with its signIn, {kind}"
            return f"has no sign-in: {variable} is not set"
        return None
    if not its.signs_in_by_folder:
        return None if any(os.environ.get(name) for name in its.sign_in_names) else f"has no sign-in: {its.sign_in_names[0]} is not set"
    account = its.account(w)
    if account and not config.expand(account).is_dir():
        return f"has no sign-in: its folder {account} is missing"
    return None


def _server(o: dict) -> str:
    return str(o.get("server") or "").rstrip("/")


def _key_path(o: dict) -> str:
    try:
        return str(config.expand(str(o.get("keyFile") or "")).resolve()).lower()
    except OSError:
        return str(o.get("keyFile") or "")


def same_key(a: dict | None, b: dict | None) -> bool:
    """Whether two `overseer` settings name one key file, however each writes its path."""
    return _key_path(a or {}) == _key_path(b or {})


def _account(settings: config.Settings, worker: config.Worker) -> str:
    """The account a worker is on, named by the first worker of the settings on it."""
    return next(w.name for w in settings.workers if engine.same_account(w, worker))


def _newest_report(settings: config.Settings, account: str) -> tuple[float, dict] | None:
    reports = [r for w in settings.workers if _account(settings, w) == account
               if (r := accounts.last_usage(w.name)) is not None]
    return max(reports, key=lambda r: r[0]) if reports else None


def _window(rate: dict | None, key: str, now: float) -> tuple[float | None, float | None]:
    """A window's share used and its reset: 0 used once its reset has passed, None unreported."""
    w = ((rate or {}).get("unifiedWindows") or {}).get(key)
    if not isinstance(w, dict):
        return None, None
    used = usage._number(w.get("utilization"))
    resets = usage._number(w.get("resetsAt"))
    if resets is not None and resets <= now:
        return 0.0, None
    return used, resets


def refused(report: tuple[float, dict] | None, now: float, windows: bool = True) -> tuple[str, float | None] | None:
    """Why an account's newest report holds every loop on it, and until when if known, or None:
    it refused a session and names a reset still ahead, or refused one within REFUSAL_HOLDS and
    names none, or one of its windows is used up. A loop on a worker of its own is held by it too
    (item pause-group-claims-during-limit-wait), so that it claims nothing while another loop on
    the account waits out its limit. Without `windows`, a window used up does not hold: a worker
    whose extra usage is allowed goes on past it, billed, as it may."""
    at, rate = report if report else (None, None)
    if usage.blocked(rate):
        resets = usage._number(rate.get("resetsAt"))
        if resets is not None and resets > now:
            return f"refused by a usage limit until {usage.clock(resets)}", resets
        if resets is None and at is not None and now - at < REFUSAL_HOLDS:
            return "refused by a usage limit lately", at + REFUSAL_HOLDS
    for key, name in usage.LINE_WINDOWS:
        used, resets = _window(rate, key, now)
        if windows and used is not None and used >= 1.0:
            return f"its {name} usage is used up" + (f" until {usage.clock(resets)}" if resets else ""), resets
    return None


def account_report(settings: config.Settings, worker: config.Worker) -> tuple[float, dict] | None:
    """The newest usage report of the account the worker is on, whichever worker on it kept it;
    the worker's own when the settings do not name it."""
    if not any(w.name == worker.name for w in settings.workers):
        return accounts.last_usage(worker.name)
    return _newest_report(settings, _account(settings, worker))


def judge(worker: config.Worker, report: tuple[float, dict] | None, approved: dict, now: float,
          running: int = 0, same_tracker: bool = False, was_last: bool = False, forced: bool = False,
          signed_out: str | None = None) -> Judged:
    """One worker judged: blocked - to be signed in to again (`signed_out`, why), its 5-hour or weekly window used up, past a limit of its own and
    not approved, or refused by its last report until a reset still ahead - or scored, higher the
    better (see the weights above). A `forced` one's weekly part of the score is WEEK_CAP, whatever
    is left of its week: its blocks and its 5-hour window count as any other's."""
    at, rate = report if report else (None, None)
    j = Judged(worker, running=running, same_tracker=same_tracker, reported=rate is not None, forced=forced)
    if signed_out:
        j.blocked = f"needs signing in again ({signed_out})"
        return j
    over = usage.over_limit(rate, worker.enforced_limits, approved, now)
    if over is not None:
        j.blocked = (f"past its own {usage.window_name(over.window)} limit"
                     + (f" until {usage.clock(over.resets)}" if over.resets else ""))
        j.until = over.resets
        return j
    held = refused(report, now)
    if held is not None:
        j.blocked, j.until = held
        return j
    used5, resets5 = _window(rate, "five_hour", now)
    used7, resets7 = _window(rate, "seven_day", now)
    limits = worker.limits or {}
    limit5 = float(limits.get("five_hour") if limits.get("five_hour") is not None else 1.0)
    limit7 = float(limits.get("seven_day") if limits.get("seven_day") is not None else 1.0)
    j.left5 = max(0.0, limit5 - (used5 if used5 is not None else UNKNOWN_USED))
    week_left = (resets7 - now) / WEEK if resets7 is not None else None
    if used7 is None:
        # Unreported: as far through its allowance as the week is through, or half.
        used7 = 1.0 - week_left if week_left is not None else UNKNOWN_USED
    j.left7 = max(0.0, limit7 - used7)
    if resets7 is not None:
        j.days7 = max(0.0, (resets7 - now) / 86400)
    share = max(WEEK_FLOOR, min(1.0, week_left if week_left is not None else 0.5))
    weekly = WEEK_CAP if forced else min(WEEK_CAP, j.left7 / share)
    spare5 = j.left5 - running * TASK5
    j.spare5 = spare5
    five = max(FLOOR5, min(1.0, spare5 / ROOM5))
    j.score = weekly * five / (1 + SPREAD * running)
    if was_last:
        j.score *= LAST_FACTOR
    return j


def pick(settings: config.Settings, loop: config.Loop, tracker: str, *, alive: Callable[[str, dict], bool],
         last: str | None = None, now: float | None = None, take: bool = True, busy: bool = True,
         modes: dict | None = None, only: list[str] | None = None,
         refused: dict[str, str] | None = None) -> Picked:
    """The worker an auto loop takes for its next item, judged as the module says; with `take`, the
    loop's line in auto.json is set to it - `busy`, unless it is picked while waiting for work -
    under the lock the judging read under. `alive`
    says whether another loop's line, by its name, is of a loop still running. `last` is the worker
    this loop was on for its last item. `modes` is the loop's `autoWorkers`.
    `only` names the workers the item to take is for, by its tags; without it, any candidate.
    `refused` says why each worker whose account may not work the tracker may not, by its name."""
    now = time.time() if now is None else now
    found = [w for w in candidates(settings, loop, modes, refused) if only is None or w.name in only]
    # One excluded was left out by the owner, who needs no telling.
    left = {name: why for name, why in {**(refused or {}), **left_out(settings, loop)}.items()
            if mode(settings.worker(name), modes) != "exclude"}
    with commits._file_lock(_lock_file()):
        data = _read()
        others = {name: e for name, e in data["loops"].items()
                  if name != loop.name and isinstance(e, dict) and alive(name, e)}
        at_work: dict[str, int] = {}
        here: set[str] = set()
        for e in others.values():
            w = settings.worker(str(e.get("worker") or ""))
            if w is None:
                continue
            account = _account(settings, w)
            if e.get("busy"):
                at_work[account] = at_work.get(account, 0) + 1
            if e.get("tracker") == tracker:
                here.add(account)
        last_account = _account(settings, settings.worker(last)) if last and settings.worker(last) else None
        judged = []
        for w in found:
            account = _account(settings, w)
            judged.append(judge(w, _newest_report(settings, account), accounts.approvals(w.name), now,
                                running=at_work.get(account, 0), same_tracker=account in here,
                                was_last=account == last_account, forced=mode(w, modes) == "force",
                                signed_out=signin.lost(settings, w, now)))
        free = [j for j in judged if not j.blocked]
        # Another loop on this tracker with the account is left out, unless that leaves none.
        preferred = [j for j in free if not j.same_tracker] or free
        recent = data["picked"]

        def order(j: Judged):
            # A forced worker with room in its 5-hour window goes before every other.
            first = j.forced and j.spare5 is not None and j.spare5 >= FORCE_ROOM5
            return (not first, -j.score, float(recent.get(_account(settings, j.worker)) or 0.0), j.worker.name)

        preferred.sort(key=order)
        chosen = preferred[0] if preferred else None
        rest = sorted((j for j in judged if j is not chosen), key=lambda j: (j.blocked is not None, order(j)))
        judged = ([chosen] if chosen else []) + rest
        if chosen is None:
            untils = [j.until for j in judged if j.until]
            return Picked(None, judged, min(untils) if untils else None, left)
        if take:
            data["loops"][loop.name] = {"project": loop.project, "tracker": tracker, "worker": chosen.worker.name,
                                        "busy": busy, "at": now}
            data["picked"][_account(settings, chosen.worker)] = now
            _write(data)
        return Picked(chosen.worker, judged, left_out=left)
