"""Accounts whose login is over (item signed-out): one a session found so is kept in the account's
data folder, and no loop on the account begins a session until a person has signed in again. That is
seen by the login's file, which signing in writes anew. Where there is no file to go by - a token or
key from a variable, a login in a keychain - the account is tried again after `HOLDS` seconds, or as
a loop on it is started."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from agentloop import accounts, config, engine

HOLDS = 3600


def record_file(account: str) -> Path:
    return config.paths().data / "workers" / account / "signed-out.json"


def stamp(account: config.Account) -> list[int] | None:
    """What tells one login's file from the next, without reading it; None with no file to go by."""
    its = engine.of(account)
    if account.sign_in or any(os.environ.get(name) for name in its.sign_in_names):
        return None
    try:
        found = (its.home(its.account(account)) / its.login_file).stat()
    except OSError:
        return None
    return [found.st_mtime_ns, found.st_size]


def note(account: config.Account, why: str, now: float | None = None) -> None:
    accounts._write_whole(record_file(account.name), {"at": time.time() if now is None else now, "why": why, "stamp": stamp(account)})


def _said(account: config.Account, now: float) -> str | None:
    try:
        kept = json.loads(record_file(account.name).read_text(encoding="utf-8"))
        at, why, was = float(kept["at"]), str(kept["why"]), kept["stamp"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    is_now = stamp(account)
    if was is None:
        return why if is_now is None and now - at < HOLDS else None
    # A login taken away is still none: a person is between signing out and signing in.
    return why if is_now is None or is_now == was else None


def lost(settings: config.Settings, account: config.Account, now: float | None = None) -> str | None:
    """Why the account has to be signed in to again, as any of the settings that signs in to it the same
    way found, or None."""
    now = time.time() if now is None else now
    same = [a for a in settings.accounts if a.name != account.name and a.sign_in == account.sign_in and engine.same_account(a, account)]
    return next((why for a in (account, *same) if (why := _said(a, now))), None)


def try_again(account: config.Account) -> None:
    """Forgets a login found over with no file to say when it is made anew."""
    try:
        if json.loads(record_file(account.name).read_text(encoding="utf-8")).get("stamp") is None:
            record_file(account.name).unlink()
    except (OSError, ValueError, AttributeError):
        pass


def how(account: config.Account) -> str:
    """What a person does to sign in: a command, or for a token or key where it goes."""
    its = engine.of(account)
    return its.sign_in_hint(account.sign_in) if account.sign_in else its.login_command(its.account(account))


def warning(account: config.Account) -> str | None:
    """What is wrong with a login that still works."""
    its = engine.of(account)
    return None if stamp(account) is None else its.login_trouble(its.account(account))


def trouble(settings: config.Settings, account: config.Account) -> str | None:
    why = lost(settings, account)
    return f"needs signing in again: {why}" if why else warning(account)
