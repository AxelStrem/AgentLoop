"""The pick (items auto-worker-choice, work-pick): a loop picks one of its worker's accounts for each
item it takes afresh, by what the worker's `work` says the item's kind of work runs on, and among
equals by the usage each account has left, the other loops at work on it and on the same tracker, and
spreading the work.

What an item runs on is its row of `work` - its level's, or `triage` - whose choices `work.choices`
gives, each with a priority. The lowest priority with an account that is not blocked wins, whatever
another has left; within it the accounts are scored, and another loop on this tracker with the same
account is avoided, but never by going to a later priority. The route is the winning choice's; an
account in two choices of a row is taken by its lowest priority, the first of them where they are equal.

What it reads, each read whole when a pick is made:
- each account's last usage report (`accounts.last_usage`) and its own limits and approvals
  (item h87x);
- `<data>/workers/auto.json`, where every loop of this machine says which account it is on, under
  `worker`, the tracker it works and whether a session of it is at work, and where each pick is
  remembered. Several loops, each a process of its own, write it, always under `auto.lock` beside it,
  and the pick and the record of it are made under the one lock, so that two loops picking at once
  do not both take the same idle account. A loop whose run lock is not held any more is gone, and
  its line is not counted (`alive`, which loop.py gives). A loop on a build from before accounts were
  apart from workers writes the same file, its worker's name being its account's.

Only this machine's loops are seen. Another machine's use of a shared account shows only in the
usage that account's sessions report.

Two accounts on one Claude folder are one (`engine.same_account`): they share its usage report, the
newest either of them kept, and its count of loops at work.

Which items an account may take may be set by their tags too, for each loop (`accountTags`, item
account-tag-rules). The loop gives `tracker.py next` the rules of the accounts not blocked, each with
the rows it serves, which offers the first item one of them may take and says which may; the pick is
`only` from those.

The script has nothing like it: one run of it is on one account.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from agentloop import accounts, commits, config, engine, session, signin, usage, work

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


def note(loop: str, project: str, tracker: str, account: str, busy: bool, now: float | None = None) -> None:
    """This loop's line: the account it is on, its tracker, and whether a session of it is at work
    or about to be (`busy`) rather than waiting for work or for a limit."""
    with commits._file_lock(_lock_file()):
        data = _read()
        data["loops"][loop] = {"project": project, "tracker": tracker, "worker": account, "busy": busy,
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
    """One account as the pick judged it: its score, or why it is blocked, and what the line
    saying the pick shows of it."""

    account: config.Account
    # The lowest priority of the row's choices it is in.
    priority: int = 1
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

    def line(self) -> str:
        if self.blocked:
            return f"{self.account.name}: {self.blocked}"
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
        if self.priority > 1:
            said += f", priority {self.priority}"
        return f"{self.account.name}: {said} (score {self.score:.2f})"


@dataclass
class Picked:
    """What a pick came to: the account and the choice of the row it was taken by, or None when every
    one is blocked - then `until`, the soonest any of them is free again, if known - and each account
    as judged, best first. `left_out` says why each account of the row that cannot be used is none of them."""

    account: config.Account | None
    choice: work.Choice | None = None
    judged: list[Judged] = field(default_factory=list)
    until: float | None = None
    left_out: dict[str, str] = field(default_factory=dict)

    def left_line(self) -> str:
        """The accounts left out and why, or nothing."""
        return "Left out: " + "; ".join(f"{name} ({why})" for name, why in self.left_out.items()) if self.left_out else ""

    def line(self) -> str:
        if self.account is None:
            return "Every account is blocked - " + "; ".join(j.line() for j in self.judged)
        chosen = next(j for j in self.judged if j.account.name == self.account.name)
        rest = [j.line() for j in self.judged if j is not chosen]
        return f"Picked {chosen.line()}" + (f". The others: {'; '.join(rest)}" if rest else "")


def _percent(share: float | None) -> str:
    return f"{round(max(0.0, share or 0.0) * 100)}%"


def no_sign_in(w: config.Account) -> str | None:
    """Why an account has no sign-in to use, or None: a token or key variable that is not set, or the
    folder of a login that is not there."""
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


def _whose(settings: config.Settings, account: config.Account) -> str:
    """The sign-in an account is, named by the first account of the settings that is the same one."""
    return next((a.name for a in settings.accounts if engine.same_account(a, account)), account.name)


def _newest_report(settings: config.Settings, whose: str) -> tuple[float, dict] | None:
    reports = [r for a in settings.accounts if _whose(settings, a) == whose
               if (r := accounts.last_usage(a.name)) is not None]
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
    names none, or one of its windows is used up. A loop with one account is held by it too
    (item pause-group-claims-during-limit-wait), so that it claims nothing while another loop on
    the account waits out its limit. Without `windows`, a window used up does not hold: an account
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


def account_report(settings: config.Settings, account: config.Account) -> tuple[float, dict] | None:
    """The newest usage report of the account, whichever of the settings' names for it kept it;
    its own when the settings do not name it."""
    if settings.account(account.name) is None:
        return accounts.last_usage(account.name)
    return _newest_report(settings, _whose(settings, account))


def judge(account: config.Account, report: tuple[float, dict] | None, approved: dict, now: float,
          running: int = 0, same_tracker: bool = False, was_last: bool = False,
          signed_out: str | None = None, alone: bool = False) -> Judged:
    """One account judged: blocked - to be signed in to again (`signed_out`, why), its 5-hour or weekly window used up, past a limit of its own and
    not approved, or refused by its last report until a reset still ahead - or scored, higher the
    better (see the weights above). One that is `alone`, with no other to go to, and allows extra
    usage is not blocked by a window used up: it goes on past it, billed, as it may."""
    at, rate = report if report else (None, None)
    j = Judged(account, running=running, same_tracker=same_tracker, reported=rate is not None)
    if signed_out:
        j.blocked = f"needs signing in again ({signed_out})"
        return j
    over = usage.over_limit(rate, account.enforced_limits, approved, now)
    if over is not None:
        j.blocked = (f"past its own {usage.window_name(over.window)} limit"
                     + (f" until {usage.clock(over.resets)}" if over.resets else ""))
        j.until = over.resets
        return j
    held = refused(report, now, windows=not (alone and account.extra_usage))
    if held is not None:
        j.blocked, j.until = held
        return j
    used5, resets5 = _window(rate, "five_hour", now)
    used7, resets7 = _window(rate, "seven_day", now)
    limits = account.limits or {}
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
    weekly = min(WEEK_CAP, j.left7 / share)
    five = max(FLOOR5, min(1.0, (j.left5 - running * TASK5) / ROOM5))
    j.score = weekly * five / (1 + SPREAD * running)
    if was_last:
        j.score *= LAST_FACTOR
    return j


def _others(settings: config.Settings, loop: config.Loop, tracker: str, data: dict,
            alive: Callable[[str, dict], bool]) -> tuple[dict[str, int], set[str]]:
    """How many other loops are at work on each account, and the accounts others on this tracker have."""
    at_work: dict[str, int] = {}
    here: set[str] = set()
    for name, e in data["loops"].items():
        if name == loop.name or not isinstance(e, dict) or not alive(name, e):
            continue
        a = settings.account(str(e.get("worker") or ""))
        if a is None:
            continue
        whose = _whose(settings, a)
        if e.get("busy"):
            at_work[whose] = at_work.get(whose, 0) + 1
        if e.get("tracker") == tracker:
            here.add(whose)
    return at_work, here


def pick(settings: config.Settings, loop: config.Loop, tracker: str, choices: list[work.Choice], *,
         alive: Callable[[str, dict], bool], last: str | None = None, now: float | None = None, take: bool = True,
         busy: bool = True, only: list[str] | None = None, left_out: dict[str, str] | None = None,
         alone: str | None = None) -> Picked:
    """The account a loop takes for its next item, out of the `choices` of the item's row, judged as
    the module says; with `take`, the loop's line in auto.json is set to it - `busy`, unless it is
    picked while waiting for work - under the lock the judging read under. `alive`
    says whether another loop's line, by its name, is of a loop still running. `last` is the account
    this loop was on for its last item.
    `only` names the accounts the item to take is for, by its tags; without it, any of the choices'.
    `left_out` says why each account that cannot be used cannot, by its name; `alone` names the one
    the loop has no other to go to beside (`judge`)."""
    now = time.time() if now is None else now
    # The choice each account is taken by: the sort is stable, so the first of equal priority.
    by: dict[str, work.Choice] = {}
    for choice in sorted(choices, key=lambda c: c.priority):
        for name in choice.accounts:
            by.setdefault(name, choice)
    out = {name: why for name, why in (left_out or {}).items() if name in by}
    found = [a for a in settings.accounts if a.name in by and a.name not in out and (only is None or a.name in only)]
    with commits._file_lock(_lock_file()):
        data = _read()
        at_work, here = _others(settings, loop, tracker, data, alive)
        before = settings.account(last) if last else None
        last_whose = _whose(settings, before) if before else None
        judged = []
        for a in found:
            whose = _whose(settings, a)
            j = judge(a, _newest_report(settings, whose), accounts.approvals(a.name), now,
                      running=at_work.get(whose, 0), same_tracker=whose in here, was_last=whose == last_whose,
                      signed_out=signin.lost(settings, a, now), alone=a.name == alone)
            j.priority = by[a.name].priority
            judged.append(j)
        free = [j for j in judged if not j.blocked]
        first = [j for j in free if j.priority == min(f.priority for f in free)]
        # Another loop on this tracker with the account is left out, unless that leaves none.
        preferred = [j for j in first if not j.same_tracker] or first
        recent = data["picked"]

        def order(j: Judged):
            return (-j.score, float(recent.get(_whose(settings, j.account)) or 0.0), j.account.name)

        preferred.sort(key=order)
        chosen = preferred[0] if preferred else None
        rest = sorted((j for j in judged if j is not chosen), key=lambda j: (j.blocked is not None, j.priority, order(j)))
        judged = ([chosen] if chosen else []) + rest
        if chosen is None:
            untils = [j.until for j in judged if j.until]
            return Picked(None, None, judged, min(untils) if untils else None, out)
        if take:
            data["loops"][loop.name] = {"project": loop.project, "tracker": tracker, "worker": chosen.account.name,
                                        "busy": busy, "at": now}
            data["picked"][_whose(settings, chosen.account)] = now
            _write(data)
        return Picked(chosen.account, by[chosen.account.name], judged, left_out=out)
