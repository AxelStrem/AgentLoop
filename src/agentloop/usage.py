"""Usage limits: waiting them out, asking whether they lifted early, the usage line, an account's limits.

The script's side is `Write-Usage` and the waiting inside `Invoke-Phase` (`$until`, `$resumeAt`,
the asking every `AskEveryMinutes`, the prompt a resumed session is given). These are library
functions for item loop, which runs the sessions and decides whether to resume or begin afresh
(`Find-Transcript`); this reads no settings and no tracker. Whether a limit stopped a session, and
asking an account whether it is back, are its engine's (`Engine.limited`, `Engine.probe`); the
rate report both go by has one shape, whatever the engine. A kill comes from item runner as a
callable, which this takes as it is.

Differences from the script, each deliberate:
- Times are Unix seconds (floats) through a `Clock` the caller may replace, so a test moves time
  instead of waiting; `Waiting` carries local datetimes for whoever shows them.
- `wait_out` returns what the wait ended in, where the script sets `$Killed` itself; each report an
  asking gives is its caller's to keep, in `probe`, as it comes.
- A wait goes by the newest report that names a reset (item ncmd): the script waits to the time it
  began with, an hour when the refusal named none.
- `usage_line` returns the line (or None), where the script writes it to the host. It says
  nothing when no window is reported, where the script would print an empty list.
- An account on an API key (item claude-container) has no five-hour or weekly window: its usage line
  says it is billed per use.
- An account's own limits (item h87x): `over_limit` says which window of its last report is past
  the share its settings allow, so that no session is begun on it. The script has
  nothing like it; its `Test-WeekUsed`, which stopped the loop at a share of the week, is retired.
- Extra usage, billed past the plan (item 83ys), is a limit of every account unless its
  `extraUsage` allows it, and no approval lifts it: `over_limit` honours none for it.
- Codex's limits (item codex-usage) are put in the shape of Claude's report by its engine
  (`engine.codex_rate`), so nothing here knows which program gave one.
- Nothing here was tried on macOS or Linux: this machine is Windows.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

# `rate_limit_info.status` values that mean the account can be used.
_ALLOWED = ("allowed", "allowed_warning")

# How often a wait looks at the kill, in seconds (`Start-Sleep -Seconds 5`).
POLL_SECONDS = 5

# How long a probe may take before it counts as not answered.
PROBE_TIMEOUT = 180

# What a session stopped by a limit is told when it is resumed, followed by the prompt it was asked.
RESUME_PROMPT = (
    "Your session was stopped by a usage limit and has been resumed; what you changed before then is "
    "still in the working tree, uncommitted. Carry on from where you left off with what you were asked: "
)

LIFTED_LINE = "The limit has lifted before its time. Resuming."

# Said when a session is ended for using extra usage its account does not allow (item 83ys).
OVERAGE_CUT_LINE = ("Ended the session: it began using extra usage, billed past the plan's allowance, which account "
                    "{account} does not allow (its extraUsage setting). Resuming it once the window resets.")


def resume_prompt(asked: str) -> str:
    return RESUME_PROMPT + asked


# Time

class Clock:
    """The real clock; a test passes one with the same two methods that it moves itself."""

    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def local(timestamp: float) -> datetime:
    return datetime.fromtimestamp(timestamp).astimezone()


def clock(when: float | datetime, date: bool = False) -> str:
    """A time as the loop writes it - `Tue 05:00 CET`, or `2026-12-15 05:00 CET` with the date - in
    the machine's zone, named, so that a reader in another zone does not take it for their own (item
    usage-limit-reset-local-time). A container runs in UTC unless given `TZ`. Windows names its zones
    in long words ("W. Europe Standard Time"), and a name that is not short is given as its offset."""
    at = local(when) if isinstance(when, (int, float)) else when.astimezone()
    zone = at.strftime("%Z")
    if not zone or len(zone) > 5 or " " in zone:
        offset = at.strftime("%z")
        zone = f"UTC{offset[:3]}:{offset[3:]}" if offset not in ("", "+0000") else "UTC"
    return f"{at:%Y-%m-%d %H:%M} {zone}" if date else f"{at:%a %H:%M} {zone}"


# Whether a limit holds

def blocked(rate: dict | None) -> bool:
    """Whether a rate report refuses the account."""
    return bool(rate) and rate.get("status") not in _ALLOWED


def resume_at(rate: dict | None, now: float) -> float:
    """When to resume: a minute after the limit resets, or an hour from now when the report names no
    reset; never less than a minute from now (`$until`, `$resumeAt`)."""
    reset = _number((rate or {}).get("resetsAt"))
    until = reset + 60 if reset is not None else now + 3600
    return now + max(60.0, until - now)


def _number(value) -> float | None:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


# Asking the account

@dataclass
class Probe:
    """What asking gave: whether the account can be used again, and its rate report, if any."""

    back: bool
    rate: dict | None = None


# Waiting

@dataclass
class Waiting:
    """What a loop waits for: what the page's pane and row show."""

    limit: str | None
    until: datetime
    next_ask: datetime
    ask_every: float

    def line(self) -> str:
        return (f"Rate limited ({self.limit}). Waiting until {clock(self.until, date=True)}, asking every "
                f"{self.ask_every:g} minutes whether it has lifted sooner...")


@dataclass
class Waited:
    """How a wait ended: `reset` (the time came), `lifted` (an asking found the account usable) or
    `killed`."""

    outcome: str


def _names_reset(asking: Probe, now: float) -> bool:
    """Whether an asking found the account still held, and says until when. A report that allows the
    account names a reset too, its window's, which is nothing to wait for."""
    if asking.back or not (blocked(asking.rate) or using_overage(asking.rate)):
        return False
    reset = _number(asking.rate.get("resetsAt"))
    return reset is not None and reset > now


def wait_out(
    rate: dict | None,
    *,
    ask_every: float,
    probe: Callable[[], Probe],
    killed: Callable[[], bool],
    clock: Clock | None = None,
    on_wait: Callable[[Waiting], None] | None = None,
    ask_first: bool = False,
) -> Waited:
    """Waits out a usage limit (`Invoke-Phase`). A wait can last hours - days, for the weekly limit.
    A stop asked for meanwhile is not looked at: the item at work is finished once the limit lifts,
    and the loop stops after it. Only a kill ends the wait early, or an asking, every `ask_every`
    minutes, that finds the account usable again. `on_wait` is called as the wait begins and after
    each asking.

    An asking that finds the account still held and names its reset moves the wait to that (item
    ncmd). With `ask_first`, for an account that is asked for nothing, a refusal that named no reset
    is asked about at once. That answer gives only the time: a call refused just now by an account
    said to be usable would be made, and refused, again and again without a pause."""
    clock = clock or Clock()
    started = clock.now()
    resume = resume_at(rate, started)
    if ask_first and _number((rate or {}).get("resetsAt")) is None:
        asking = probe()
        if _names_reset(asking, clock.now()):
            rate = asking.rate
            resume = resume_at(rate, clock.now())
    ask_at = clock.now() + ask_every * 60

    def tell() -> None:
        if on_wait:
            on_wait(Waiting((rate or {}).get("rateLimitType"), local(resume), local(ask_at), ask_every))

    tell()
    while clock.now() < resume:
        if killed():
            return Waited("killed")
        if clock.now() >= ask_at:
            asking = probe()
            if asking.back:
                return Waited("lifted")
            if _names_reset(asking, clock.now()):
                rate = asking.rate
                resume = resume_at(rate, clock.now())
            ask_at = clock.now() + ask_every * 60
            tell()
        clock.sleep(POLL_SECONDS)
    return Waited("reset")


# What the account has used

# The windows the usage line says, by the name it gives each.
LINE_WINDOWS = (("five_hour", "5-hour"), ("seven_day", "weekly"), ("monthly", "monthly"))

def usage_line(rate: dict | None, account: str) -> str | None:
    """How much of the account's allowance is used, five-hour, weekly and - on OpenCode Go - monthly, and
    when each resets, as the last report said (`Write-Usage`); None until a session has reported."""
    windows = (rate or {}).get("unifiedWindows")
    if not windows:
        return None
    parts = []
    for key, name in LINE_WINDOWS:
        w = windows.get(key)
        if not w:
            continue
        resets = ""
        at = _number(w.get("resetsAt"))
        if at:
            resets = f", resets {clock(at)}"
        parts.append(f"{name} {round(float(w.get('utilization') or 0) * 100)}% used{resets}")
    return f"Usage on {account}: {'; '.join(parts)}" if parts else None


def usage_resets(rate: dict | None) -> dict[str, float]:
    """When each window of the usage line resets, by the name the line gives it: what lets the page
    say those times in its reader's zone rather than in the machine's (item
    usage-limit-reset-local-time)."""
    windows = (rate or {}).get("unifiedWindows") or {}
    resets = {}
    for key, name in LINE_WINDOWS:
        at = _number((windows.get(key) or {}).get("resetsAt"))
        if at:
            resets[name] = at
    return resets


def per_use_line(account: str) -> str:
    """The usage line of an account on an API key, which has no allowance to show."""
    return f"Usage on {account}: billed per use (API key), no 5-hour or weekly limit"


# An account's own limits (item h87x)

# How the page and the log name a window; any other is named by its key.
WINDOW_NAMES = {"five_hour": "5-hour", "seven_day": "weekly", "overage": "extra usage"}
# The extra usage: reports say whether it is used, never how much, so its one limit is 0, none.
OVERAGE = "overage"
# How long an approval lasts for a window whose report names no reset.
APPROVAL_FALLBACK = 5 * 3600


def window_name(key: str) -> str:
    return WINDOW_NAMES.get(key, key.replace("_", " "))


@dataclass
class Over:
    """A window past the account's limit for it: its key, the share used (None for the extra usage,
    which is not reported as a share), the limit, and when it resets (None if not said)."""

    window: str
    used: float | None
    limit: float
    resets: float | None

    def line(self, account: str) -> str:
        if self.window == OVERAGE:
            what = f"Paused: account {account} is using extra usage, which it does not allow"
        else:
            what = (f"Paused: account {account} is at {round(self.used * 100)}% of its {window_name(self.window)} allowance "
                    f"(its limit {round(self.limit * 100)}%)")
        until = f", until it resets {clock(self.resets)}" if self.resets else ""
        if self.window == OVERAGE:
            # Never approved for a while (item 83ys): only the account's setting allows it.
            return f"{what}{until}, or until its extraUsage setting allows it."
        return (f"{what}{until}, or until going on past it is approved - on the page, or with "
                f"agentloop approve-limit {account} {self.window}.")

    def until(self, now: float) -> float:
        """When an approval of it given now lapses: when the window resets."""
        return self.resets if self.resets and self.resets > now else now + APPROVAL_FALLBACK


def using_overage(rate: dict | None) -> bool:
    """Whether a rate report says the session is on extra usage, billed past the plan."""
    return bool(rate) and rate.get("isUsingOverage") is True


def over_limit(rate: dict | None, limits: dict | None, approved: dict | None, now: float) -> Over | None:
    """The first window of the account's last report that is at or past its limit and not approved,
    or None. A window whose reset has passed is not counted: the report is older than the window.
    `approved` maps a window to when its approval lapses."""
    if not rate or not limits:
        return None
    approved = approved or {}
    windows = rate.get("unifiedWindows") or {}
    for key, limit in limits.items():
        if limit is None:
            continue
        a = _number(approved.get(key))
        # The extra usage is never approved (item 83ys): one an older approvals file holds is not
        # honoured.
        if a is not None and now < a and key != OVERAGE:
            continue
        if key == OVERAGE:
            if using_overage(rate) and float(limit) <= 0:
                # The extra usage is spent once a window ran out; it ends when that window resets.
                resets = _number(rate.get("resetsAt")) or _number(rate.get("overageResetsAt"))
                if resets is not None and resets <= now:
                    continue
                return Over(key, None, float(limit), resets)
            continue
        w = windows.get(key)
        if not isinstance(w, dict):
            continue
        used = _number(w.get("utilization"))
        resets = _number(w.get("resetsAt"))
        if used is None or (resets is not None and resets <= now):
            continue
        if used >= float(limit):
            return Over(key, used, float(limit), resets)
    return None
