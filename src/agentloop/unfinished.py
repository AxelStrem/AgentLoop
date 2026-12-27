"""The unfinished work of a loop on an item it does not go on with (item held-items).

An item is the loop's from its claim until its work is upstream, whatever becomes of the session: a
loop killed, crashed or failed keeps it claimed, marked halted in the tracker, and its next start
goes on with it before any other. Where it does not - a person hands the item over or discards the
work, the item was closed or given to another loop meanwhile, or it was cut off too many times -
the session's changes go on a branch of the clone, `agentloop/unfinished/<handle>`, and the clone is
clean for the next item (`commits.set_aside`).

What is handed over is kept in `unfinished.json`, beside the project's logs, by handle: the
branches, and where the session's log is. Whichever loop on this machine takes the item next, in
whichever clone, is given the changes in its working tree and told what they are. Nothing of it is
pushed, so a loop on another machine begins from the item alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

from agentloop import commits, config

# How much of what the session said last is given to the one after it.
SAID_MESSAGES = 6
SAID_LENGTH = 4000


def records_path(project: str) -> Path:
    return config.paths().data / "logs" / project / "unfinished.json"


def _read(project: str) -> dict[str, dict]:
    from agentloop import loop

    return {handle: record for handle, record in (loop.read_record(records_path(project)) or {}).items() if isinstance(record, dict)}


def _change(project: str, change: Callable[[dict], None]) -> None:
    from agentloop import loop

    path = records_path(project)
    with loop.file_lock(path.with_name("unfinished.lock"), wait=60.0):
        records = _read(project)
        change(records)
        if records:
            loop.write_json(path, records)
        else:
            loop.remove(path)


def find(project: str, handle: str) -> dict | None:
    """The work handed over on an item, or None."""
    return _read(project).get(handle)


def keep(project: str, handle: str, record: dict) -> None:
    _change(project, lambda records: records.__setitem__(handle, record))


def drop(project: str, handle: str) -> None:
    if find(project, handle) is not None:
        _change(project, lambda records: records.pop(handle, None))


def branch_of(handle: str) -> str:
    return f"agentloop/unfinished/{handle}"


def put_aside(project: str, loop_name: str, record: dict, why: str, *, hand_over: bool, own: commits.Own | None = None) -> list[commits.Aside]:
    """The changes of the session `record` (interrupted.json) names, on a branch and out of the
    working tree, and with `hand_over` kept for the item's next session; without it, any handed over
    before are dropped too. commits.NotSetAside when a branch could not be made."""
    handle = str(record["item"])
    try:
        before = commits.snapshot_from(record.get("before") or {})
    except ValueError:
        before = {}
    # The repositories as the session's snapshot has them, the loop's working folder first.
    repos = [repo for repo in before if (repo / ".git").exists()]
    if own is None:
        from agentloop import brew

        own = {repos[0]: {brew.BREWFILE}} if repos else {}
    message = f"{handle}: unfinished work of {loop_name}\n\n{why}"
    asides = commits.set_aside(before, repos, branch_of(handle), message, own=own)
    if hand_over:
        keep(project, handle, {
            "at": datetime.now().astimezone().isoformat(timespec="seconds"), "loop": loop_name, "why": why,
            "kind": record.get("kind"), "session": record.get("session"), "logs": list(record.get("logs") or []),
            "repos": [{"name": aside.repo.name, "path": str(aside.repo), "branch": aside.branch, "base": aside.base, "commit": aside.commit,
                       "files": list(aside.files), "mixed": list(aside.mixed)} for aside in asides],
        })
    else:
        drop(project, handle)
    return asides


class CannotGiveBack(Exception):
    """Why a loop's halted item could not be given back."""


@dataclass
class GivenBack:
    """What became of a loop's halted item (`give_back`)."""

    item: str
    handed_over: bool
    branches: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    # The files a program had open, still in the working tree as well.
    stuck: list[str] = field(default_factory=list)
    # Whether the tracker has let go of the item: if it could not be reached, the loop's next start does.
    freed: bool = True


def give_back(project: str, name: str, *, hand_over: bool) -> GivenBack:
    """The item a loop that is not running still has, let go of as a person asks: its unfinished
    changes on a branch and the clone clean, and with `hand_over` given to the item's next session,
    on whichever loop of this machine takes it."""
    from agentloop import loop

    folder = loop.loop_dir(project, name)
    why = "handed over to other loops" if hand_over else "discarded"
    try:
        with loop.file_lock(loop.lock_path(project, name), wait=2.0):
            record = loop.read_record(loop.interrupted_path(folder))
            if record is None or not record.get("item"):
                raise CannotGiveBack(f"{name} has no unfinished item.")
            handle = str(record["item"])
            try:
                asides = put_aside(project, name, record, f"It was {why}", hand_over=hand_over)
            except commits.NotSetAside as error:
                raise CannotGiveBack(f"The unfinished changes could not be put on a branch, and are as they were: {error}.") from None
            names = files_of(asides)
            loop.remove(loop.interrupted_path(folder))
            claims = loop.read_record(loop.claims_path(folder)) or {}
            tracker, env = claims.get("tracker"), {**(claims.get("env") or {}), "AGENT_AUTHOR": "agentloop"}
            if tracker and names:
                _note(tracker, env, folder, handle, loop.unfinished_note(name, f"it was {why}", asides, hand_over))
            loop.release_left(folder)
            return GivenBack(handle, hand_over, [f"{aside.branch} in {aside.repo}" for aside in asides], names,
                             [f"{aside.repo.name}/{path}" for aside in asides for path in aside.stuck],
                             handle not in loop.held_left(folder))
    except loop.Held:
        raise CannotGiveBack(f"{name} is running: stop or kill it first.") from None


def _note(tracker: str, env: dict, folder: Path, handle: str, text: str) -> None:
    """The comment on the item, but on one closed or with a question open, whose answer by a click
    has to be on the last comment. One that cannot be written is left out."""
    from agentloop import loop

    shown = loop._run_tracker(tracker, env, "show", handle, "--json")
    try:
        item = json.loads(shown.stdout.decode("utf-8")) if shown.returncode == 0 else {}
    except ValueError:
        item = {}
    if not item or item.get("closed") or "asked" in str(item.get("flags") or ""):
        return
    path = folder / "cut-off.md"
    path.write_text(text, encoding="utf-8")
    loop._run_tracker(tracker, env, "note", handle, f"@{path.as_posix()}")


def files_of(asides: Iterable[commits.Aside]) -> list[str]:
    return [f"{aside.repo.name}/{path}" for aside in asides for path in (*aside.files, *aside.mixed)]


def _texts(line: str) -> list[str]:
    """What the agent itself wrote in one line of a session's log, on either engine."""
    try:
        event = json.loads(line)
    except ValueError:
        return []
    if not isinstance(event, dict):
        return []
    found = []
    if event.get("type") == "assistant" and isinstance(event.get("message"), dict):
        content = event["message"].get("content")
        # Not a subagent's, which reports to the session.
        if isinstance(content, list) and not event.get("parent_tool_use_id"):
            found = [part.get("text") for part in content if isinstance(part, dict) and part.get("type") == "text"]
    elif event.get("type") == "item.completed" and isinstance(event.get("item"), dict) and event["item"].get("type") == "agent_message":
        found = [event["item"].get("text")]
    return [text.strip() for text in found if isinstance(text, str) and text.strip()]


def last_said(logs: Iterable[str]) -> str:
    """The last things a session wrote, oldest first, from its logs: what it was doing, in its own
    words. Empty when there is no log to read."""
    said: list[str] = []
    for log in reversed(list(logs)):
        try:
            with open(log, encoding="utf-8", errors="replace") as lines:
                texts: list[str] = []
                for line in lines:
                    texts = (texts + _texts(line))[-SAID_MESSAGES:]
        except OSError:
            continue
        said = (texts + said)[-SAID_MESSAGES:]
        if len(said) == SAID_MESSAGES:
            break
    kept: list[str] = []
    left = SAID_LENGTH
    for text in reversed(said):
        if left <= 0:
            break
        kept.append(text if len(text) <= left else "..." + text[-left:])
        left -= len(text)
    return "\n\n".join(reversed(kept))
