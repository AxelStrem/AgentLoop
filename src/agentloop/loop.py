"""The loop: picking an item, routing it, triage and build, going on to another item, repeats, and
the records of each session.

The script's side is the heart of run-agent-loop.ps1: `Get-Prompt`, `Get-ItemContext`,
`Read-Tracker`, `Get-RouteName`, `Get-Signature`, `Format-Figure`, `Test-Tried`, `Add-Attempt`,
`Add-WorkRecord`, `Invoke-Phase`, `Complete-Session`, `Note-Outcome`, `Get-Repeats`, `Get-Plan`, `Invoke-Item`, `Get-NextInSession`, the preamble that finds the project's tracker and
repositories, and the main loop around them. One `Run` is one loop, as one run of the script is;
several at once are runner.py's. Running a session is session.py's, waiting out a limit
usage.py's, committing commits.py's: this decides what each is asked, and records what came of it.

Differences from the script, each deliberate:
- What it prints goes to an `out` callable, a line at a time, so the runner and the page can take
  the lines; `agentloop run` prints them. Each is given the script's colour for it, through
  `paint`: plain by default, ANSI codes for a terminal and the runner's output log (colours.py).
- attempts.jsonl and the session logs are under the app's data folder, `logs/<project>/`, as
  docs/settings.md settles, not the script's `logs\\<project>`. Whether a model has had its go at
  an item is read first from the item's work records on the server (item shared-attempts), which
  every PC's loops and the script's write, and only then from this PC's attempts.jsonl. The stop and kill
  files, running.json, system.md, the sessions' settings and their scratch folders are the loop's,
  under `logs/<project>/loops/<loop>/`.
- The start line names the stop and kill files, not stop-agent-loop.ps1 and kill-agent-loop.ps1.
  A kill file is seen between sessions and while a limit is waited out; ending a session's program in the
  middle of its session is runner.py's, through the `child` running.json names.
- status.json beside them says what the page shows of the loop - its state, the item and session at
  work, the run's cost, the usage line - and how it ended. The script has none: its window shows it.
- A tracker is a document on an Overseer server, never a file in a repository (item simplify):
  nothing of the tracker is committed, so there is no tracker repository to keep clean before the
  run, no other projects' tracker files to leave out of a commit, and no limit of one loop to a
  project for the tracker's sake. The script still works trackers that are files.
- Each loop holds a file lock of its own under the data folder while it runs, and on Windows the
  script's own `Local\\run-agent-loop-<project>` mutex too, so that the app and the script never
  work one project at once while they run side by side (item switchover). Several loops of the app
  may work one project, each in clones of its own, when its tracker is on a server (item
  loop-like): a mutex has one owner, so the first takes it, a later one goes on without it while
  another of the app's loops on the project is alive, and takes it between items once it is free.
  That leaves a gap - the loop that had it ends, and the script starts before another retakes it -
  which is let be: the script only ever adds a loop that ignores claims.
- attempts.jsonl is appended by every loop of the project, each line under a lock beside it.
- Time - the waits, the pause between items - goes through a `Clock` a test
  replaces.
- What a session runs on is the worker's `work` (items work-settings, work-pick, work.py), in place of
  the script's `$Routes`, `$Escalation` and `$Trial`: for each kind of work, by its row, choices of an
  account, a model, an effort and a priority. The worker is who the loop is to the tracker - its key,
  its manager, `assignedOnly` - the whole run, and every session writes with that key; the account is a
  sign-in, picked for each item (`self.account`, `pick_for`). `Test-Tried`'s other model is the row
  `retry`, which may be on another account altogether.
- Each usage report is also kept as the account's last (`accounts.save_usage`), so the page can show
  it before a loop runs. It is kept as each report comes, during a session too; the script
  reports usage only between iterations.
- `dry` is a start that stops where the first session would begin, writing its prompts; the
  script has none.
- With `autoStart` on, a loop with nothing to work waits rather than ending, and while it waits
  hears its tracker change through the server's watch stream (watch.py, item instant-auto); the
  script ends on an empty queue.
- With `autoStart` on, a run the runner started moves to a newer build (build.newer_build) between
  items and in its idle wait, never in a session: it ends, `endedBy` "update", and hands its start
  to the new build with `agentloop start --after <its pid>` (`_hand_over`, item autoloops-update).
  The script runs from AgenticLoop's files, and has no builds to move between.
- Each session claims its item before it begins and releases it when it ends, however it ends,
  so that other loops leave it alone (item tracker-claim); the script does neither. A session that
  ends well is released only once its commit is pushed, and one whose push stops the loop not at
  all, until the next start: the tracker shows the stage a session set at once, but its work
  reaches the other loops' clones only with the push, so no loop finishes a claimed item and the
  items after it wait (item finish-after-push). It is claimed
  with `tracker.py claim` once the session's snapshot is taken, as the session's own work begins.
  A claimed item another loop has is skipped. claims.json in the loop's folder names
  what the run holds, for the next start - or the runner, when it ends a loop by force - to let go
  of what a run that died left claimed: all but the items whose commit is still to be pushed.
- A worker may have a manager, an Overseer username: its loops then take that user's items first,
  before those flagged first, through `tracker.py next --owner` (item manager-first). The script
  has no manager.
- A worker may take only the items for its own account, `assignedOnly` (item assigned-only): its
  loops pass `--assigned-only` to `tracker.py next` and `claim`, and leave the items for no one,
  the quick-add requests and the voice messages to other loops (`assigned_only`). An item named by
  hand, `--dry --item`, is not held to it. The script takes any item.
- With the run setting `push` on, each session's clones are pulled before it and its commit pushed
  after it (item git-sync, sync.py); the script never pushes. A push whose replay conflicts resumes
  the session with a prompt of its own, `merge`, and one without a conflict whose two sides changed
  the same files has the session check it, `recheck` (item clean-replay-unchecked). Each such phase
  is a line of attempts.jsonl of kind `merge`, and no work record on the item. A commit's hash in
  attempts.jsonl is the one it was made with, before any replay. A pull that finds commits in the
  clone that were never pushed pushes them before the session (item merge-conflicts), a session of
  their own settling a replay that needs one, as there is none to resume.
  Commits a session could not settle are set aside on a branch and asked about in the tracker, and
  the loop goes on (item triage-before-dirty-tree-repair, aside.py).
  An item is done with only once its commit is upstream or set aside (item unpushed-finished): a
  push or a pull that cannot be made now is tried again until it is, with no other item taken
  (`_until_through`), and one that needs somebody - uncommitted changes in the way, a fault of
  git's, a question that could not be written - stops the loop, saying which repository and what to
  do (item push-conflict). An item left so stays claimed, past the run too: the next one pushes its
  commit before anything else (`_settle_unsent`).
- A run has no limit on its items, and the queue none on the items flagged asked (item no-limits):
  it works until nothing on the tracker can be worked, or something else ends it. The script stops
  after `-MaxIterations` items, and on ten items flagged asked.
- An account may have limits of its own, a share of each usage window (item h87x): past one, no
  session is begun on it - for an item, a triage's build, or going on to another item
  in a session - until the window resets or going on past it is approved (`_pause`). The script
  has none; its `-StopAtWeeklyUse` (`Test-WeekUsed`) stopped the loop at a share of the week, and
  is retired here. What the account last reported holds it
  too (item pause-group-claims-during-limit-wait, `_refused`): while the newest report any
  account on the same Claude folder kept refuses it until a reset still ahead - another
  loop waiting out the limit, say - or has a window used up and no extra usage is allowed,
  no session is begun on it, the reports being read again without asking the
  account, whose every answer would be billed. Only this machine's reports are seen.
- An account allows no extra usage, billed past the plan, unless its `extraUsage` says so (item
  83ys): a session that reports using it is ended on that report and resumed once the window
  resets, waited out without asking the account, whose every answer would be billed. The script
  has nothing like it.
- Each item begun afresh is picked an account for (items auto-worker-choice, work-pick, choose.py): of
  its row's choices, the first priority with one that is not blocked, and in it by the usage each
  has left and the other loops at work. A loop waits only when every account of what is left is blocked
  (`_wait_for_any`, `_awaiting`), and one with a single account waits on that one as it always did
  (`_pause`). A triage's build and an item gone on to in the same session are built there only where the
  session's account is among the first for them now (`route_here`); a cut-off session taken up, and
  one kept for its parts, go back to the account they ran on. Every run says in auto.json which
  account it is on. The script runs on one account.
- An item stays the loop's until its work is upstream (item held-items): a session that ends
  without its commit leaves it claimed, marked halted in the tracker, and the next start goes on
  with it first (`take_interrupted`). Where it cannot, the changes go on a branch and the clone is
  left clean, for whichever loop here takes the item next (unfinished.py). A drive that is full, or
  nearly, is waited out (disk.py). The script lets go of the item and leaves the changes.
- An account whose login is over holds the loops with no other until a person has signed in again
  (item signed-out, signin.py, `_login_hold`); the rest pick another. The script stops on it, or
  waits an hour for the word "limit" in what claude says.
- The tags an item must have and must not have for an account to take it may be set for each loop,
  the run setting `accountTags` (item account-tag-rules): `read_next` gives `tracker.py next
  --takers` the rules of every account not blocked, with the rows each runs. When all that is left is for
  accounts that are blocked, the loop waits for one of them (`_awaiting`) and does not end as on an
  empty queue; an item in a row nobody here runs, or kept by its tags, is left and counted. A triage's
  own build, a cut-off session taken up, what is at testing, voice messages and quick-add requests
  are not held to the tags. The script has no such rules.
- A session that goes on to a build - its own triage's, or an item at ready it asked for - takes
  the item's own effort when that is higher, and leaves an item rated for a higher model to a new
  session (item same-session-model-effort, `carried_route`). The script stays on the route the
  session began on.
- With the run setting `transcribe` naming an engine, the voice messages that hold items back are
  transcribed before an item is taken, and in the idle wait as the tracker changes (item
  voice-loop, `hear`) - before the build a triage goes on to and the item a session goes on to as
  well, which take an item without a pick (item voice102): the engine (voice.py), then a one-turn call with no tools on the `voice`
  row makes the text clear English, which `tracker.py heard` writes under the recording, with a
  work record of kind `voice`. The item is claimed while it is transcribed and let go of after,
  without being made this loop's account's; one claimed already is left alone (item voice-tweaks).
  A usage limit that stops the clean-up call is waited out as a session's is (`wait_limit`), the
  loop marked waiting and the item still claimed, and the call is made again after it (item
  transcribe-wait). Nothing is moved or committed. The script has no voice messages.
- With the run setting `transcribeOnly` on, a loop only transcribes (item transcribe-only): it
  never takes an item into work, runs a session or commits, and runs no setup or Brewfile, since it
  never touches its repositories - so it may share them with another loop of the project. It waits
  as `_idle` does, whatever `autoStart` says, transcribing at each look, until a stop or a kill,
  and takes no seat on the bench (`_transcribe_only`). It refuses to start with `transcribe` off.
- Before the voice messages are heard, one quick-add request a look is filed as an item (item
  quick-add, `quick_add`), from what `next` names in `inbox`: a recording in it transcribed into
  it first, then a one-turn call on the `file` route that works out the item, checked by
  `voice.parse_filing`, and `tracker.py take`. One that fails is left for the next run. The script
  has no quick-add.
- Before those, at each look for an item, the tracker's rules whose time has come, or that are
  marked as needed while no item is being worked, are spawned into its open items (items
  tracker-rules, flagged-workflow-rules, `spawn_due`), from what `next` names in `rules`: the template
  does it, on `tracker.py spawn`. It costs no session, and every loop does it, one that takes only
  its account's items and one that only transcribes too. The script has no rules.
- A loop waiting for work in its idle wait takes a seat on its tracker's bench, `project/Bench`,
  and gives it up as the wait ends, for the page to show who is waiting (item projbench,
  `tracker.py bench`). The seat is `<account>@<machine>/<loop>`; a run gives up its own once as it
  first reads the tracker, clearing one a killed run left. The script has no bench.
- An item is finished by the loop once it is at testing (items trusted-item, autoaccept,
  `finish_tested`), unless a person is to check it first - it is flagged review, manual or asked;
  on a template from before review, only one flagged trusted: after the session's work record,
  commit and push, once its claim is let go of, and before each pick for one that came to testing
  otherwise. `tracker.py finish` leaves a claimed item alone. The script finishes nothing.
- A file a session changed that was changed before it too is left uncommitted, as `Commit-Session`
  leaves it, but not only said in the output (item leftfiles, `keep_left`): it is counted in
  `left.json` beside status.json from session to session, named on the page and in a comment on
  the session's item, and once one has been left `leftSessions` sessions in a row or `leftHours`
  hours the loop takes no item until it is committed or stashed (`_left_hold`). The script only
  prints it.
- A session cut off before its commit - its process ended under it, a kill, a failure, the
  agent's STOP_LOOP - is taken up again as the next run starts (item smart-resume,
  `take_interrupted`): interrupted.json beside status.json names it from just before it runs until
  its commit. It is carried on under its own id when its engine saved it, with a prompt of its own,
  `resume`, else begun again on its item as the queue would plan it, and its commit is reckoned
  from the snapshot taken before the cut-off session, so that what it changed is committed as its
  own. It is given up after `resumeUpTo` goes, or once its item is closed or another loop's. A
  person may ask for a new session in its place, as they kill the loop or start it (item
  start-afresh, `mark_fresh`): its conversation is dropped then, and its work kept as above. The
  script never knows a session was cut off: the next session takes its changes for the owner's.
- A session that left its item waiting on parts it split it into is kept, and carried on once the queue
  gives this loop the item again (item split-resume, `take_kept`): kept-sessions.json beside status.json
  names it, its account, route, scratch folder and context. A new session is begun as ever where it
  cannot be: with its account blocked, for a higher model, past `chainContextUpTo`, or after `SCRATCH_DAYS`.
  The loop neither holds the item meanwhile nor waits for an account for it. The script clears every
  session once its work is committed.
- Only Windows has been tried: this machine is Windows.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Iterator

from agentloop import accounts, brew, build, choose, cliupdate, colours, commits, config, definition, disk, engine, session, setup, signin, sync, tools, unfinished, usage, voice, watch, work
from agentloop.aside import Asked

# The pause between clean iterations, in seconds.
COOLDOWN = 5
# How many times a session is asked to put right a commit a hook refused before the loop stops
# (item commit-refused), and how many of its files that prompt names.
COMMIT_FIXES = 2

# The pauses before tracker.py is asked again for what the loop cannot go on without, in seconds.
TRACKER_PAUSES = (5, 15, 60)

# How long the scratch folder of a session that never came to its commit is kept, in days, and a
# session kept until the parts of its item are done.
SCRATCH_DAYS = 14

# With less than this free on a drive, in gigabytes, a session that failed is taken to have failed for it.
ROOM_GONE = 0.2

# The minutes between two goes at a push or a pull that waits on something, the last for all after.
PUSH_PAUSES = (1, 2, 5, 10)
FILES_NAMED = 40
# How long a tracker that changed must stay still before an idle loop looks at it (item instant-auto).
SETTLE_SECONDS = 10
# How often an idle loop looks for a newer build to move to, in seconds (item autoloops-update).
UPDATE_SECONDS = 60


class LoopError(Exception):
    """A loop that cannot start: its project, its worker or its repositories are not as they must be."""


def check_transcribe_only(name: str, settings: dict) -> None:
    """Refuses a loop set to only transcribe whose transcribe setting is off: it would have nothing
    to do at all (item transcribe-only)."""
    if settings.get("transcribeOnly") and str((settings.get("transcribe") or {}).get("engine") or "off") == "off":
        raise LoopError(f"The loop {name} is set to only transcribe, but its transcribe setting is off: "
                        "name an engine, or turn transcribeOnly off.")


# Small things the script does inline

# What keeps items from accounts, as tracker.py's `kept_by` names it, and as the output says it.
REASONS = {"tags": "tags", "level": "kind of work"}


def kept_reasons(reasons: Iterable[list[str]]) -> list[str]:
    """What keeps items from accounts, "tags" and "level" (tracker.py's `kept_by`), each said once."""
    said = {what for each in reasons for what in each}
    return [what for what in REASONS if what in said]


def by_its(reasons: list[str] | None) -> str:
    return f", by its {' and '.join(REASONS[what] for what in reasons)}" if reasons else ""


def called(route: dict) -> str:
    """A route's model as the output and the tracker name it: the one it names, or `codex` where it
    names none and Codex runs on its own default, which its stream never says (item codex-worker).
    No other engine runs without one."""
    return route["model"] or engine.CODEX.name


def route_name(route: dict) -> str:
    """`Get-RouteName`."""
    if route.get("effort"):
        return f"{called(route)} {route['effort']}"
    return called(route)


def signature(model: str, route: dict) -> str:
    """Who a model at an effort is in the tracker: the author of its comments, the model of its
    sessions (`Get-Signature`)."""
    if route.get("effort"):
        return f"{model} ({route['effort']})"
    return model


def same_model(recorded: str, model: str) -> bool:
    """Whether a work record's model is a route's: the record names the model the session
    reported, with its effort - `claude-opus-5-5 (medium)` - where a route may name it by its
    alias, `opus`."""
    name = re.sub(r"\s*\([^()]*\)$", "", recorded.strip())
    if name == model:
        return True
    return "-" not in model and (name == f"claude-{model}" or name.startswith(f"claude-{model}-"))


# Claude's model families, the lowest first, and the efforts any engine takes, the lowest first: what
# says whether an item's own route is above the one a session is on (`carried_route`).
FAMILIES = ("haiku", "sonnet", "opus", "fable", "mythos")
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def _family(model: str) -> int | None:
    """Where a model's family stands in FAMILIES, by its alias or its full name; None for one that
    is of none of them."""
    return next((i for i, name in enumerate(FAMILIES) if name in re.split(r"[^a-z]+", model.lower())), None)


def carried_route(route: dict, planned: dict) -> dict | None:
    """The route a session on `route` goes on with to build an item whose own route is `planned`, or
    None when the build is for a new session (item same-session-model-effort). On the same model,
    the higher effort of the two: the CLI takes another effort for a session it resumes, and the
    current models keep their cache across it. Never a downgrade: an item for a lower model is built
    on the session's, as it is. One for a higher model, or for another whose order is not known, is
    not the session's to build."""
    mine, its = route["model"], planned["model"]
    if mine == its or (mine and its and (same_model(mine, its) or same_model(its, mine))):
        now, wanted = route.get("effort") or "", planned.get("effort") or ""
        if not wanted or (now in EFFORTS and wanted in EFFORTS and EFFORTS.index(wanted) <= EFFORTS.index(now)):
            return route
        return {**route, "effort": wanted}
    at, needed = _family(mine), _family(its)
    return route if at is not None and needed is not None and needed < at else None


def spent_text(cost: float, unpriced: int = 0) -> str:
    """What was spent, as the output says it: dollars, and the tokens no price is known for, which are
    never made into dollars (item codex-usage)."""
    tokens = f"{round(unpriced / 1000)}k tokens" if unpriced >= 1000 else f"{unpriced} tokens"
    if unpriced and cost:
        return f"${figure(round(cost, 2))} and {tokens} with no price set"
    return f"{tokens}, with no price set" if unpriced else f"${figure(round(cost, 2))}"


def figure(value: float) -> str:
    """A figure as PowerShell writes a double, and as tracker.py reads one (`Format-Figure`): no
    trailing zeros, a point for the fraction."""
    text = repr(float(value))
    if text.endswith(".0"):
        text = text[:-2]
    return text


def points_of(item: dict | None) -> int:
    """An item's points as the script reads them: `[int]$item.points`, or 1 when it has none."""
    value = (item or {}).get("points")
    try:
        return int(value) if value not in (None, "", 0, "0") else 1
    except (TypeError, ValueError):
        return 1


def _json_number(value: float) -> float | int:
    # ConvertTo-Json writes a whole double as an integer: 1, not 1.0.
    return int(value) if float(value).is_integer() else value


def _flags(item: dict | None) -> list[str]:
    return [f.strip() for f in str((item or {}).get("flags") or "").split(",") if f.strip()]


def _free(item: dict | None) -> bool:
    """Whether an item as `show --json` gives it is one the queue could offer: open, waiting on
    nothing, and held for no person by a manual or asked flag."""
    return (bool(item) and not item.get("closed") and not item.get("waiting")
            and not any(f in ("manual", "asked") for f in _flags(item)))


def _split(item: dict | None) -> bool:
    """Whether an item as `show --json` gives it is left waiting on open parts of its own."""
    waiting = (item or {}).get("waiting") or []
    return any(r.get("relation") == "part" and r.get("handle") in waiting for r in (item or {}).get("related") or [])


def kind_of(item: dict) -> str:
    """The kind of session an item gets where it stands."""
    return "discuss" if item.get("discuss") else "build" if item.get("stage") == "ready" else "triage"


def row_of(item: dict) -> str:
    """The row of a worker's `work` an item runs on (item work-pick), as tracker.py's `row_of` has it:
    its level's for a build, and `triage` for anything else, or a build with no level."""
    level = item.get("complexity")
    return level if kind_of(item) == "build" and level in work.ITEM_ROWS else "triage"


def _sessions_on(item: dict | None) -> int:
    """How many sessions have worked an item, by its work records: a voice message transcribed is none."""
    work = (item or {}).get("work")
    return sum(isinstance(r, dict) and r.get("kind") != "voice" for r in (work if isinstance(work, list) else []))


def _slashes(path) -> str:
    return str(path).replace("\\", "/")


# What is said of work a loop does not go on with (item held-items)

def unfinished_places(asides: list[commits.Aside]) -> str:
    return " and ".join(f"the branch {aside.branch} of {_slashes(aside.repo)}" for aside in asides)


def unfinished_lines(asides: list[commits.Aside]) -> str:
    """Where the changes are and which files they are in, for a comment: the first of many."""
    lines = []
    for aside in asides:
        paths = [*aside.files, *aside.mixed]
        shown = ", ".join(f"`{path}`" for path in paths[:20])
        more = f" and {len(paths) - 20} more" if len(paths) > 20 else ""
        lines.append(f"- on the branch `{aside.branch}` of `{_slashes(aside.repo)}`, not pushed: {shown}{more}")
    return "\n".join(lines)


def unfinished_note(name: str, why: str, asides: list[commits.Aside], hand_over: bool) -> str:
    then = ("The next session on this item is given them, on whichever loop of that machine takes it." if hand_over
            else "The next session on this item begins without them; the branch is kept.")
    return f"**Unfinished work set aside.** The loop {name} does not go on with its session on this item: {why}. What the session changed is kept:\n\n{unfinished_lines(asides)}\n\n{then}"


# Where a loop keeps its files

def loop_dir(project: str, name: str) -> Path:
    """The loop's own folder: its stop and kill files, running.json, status.json and output."""
    return config.paths().data / "logs" / project / "loops" / name


def write_json(path: Path, value: dict) -> None:
    """Written whole or not at all, for a reader in another process. Windows refuses to replace a
    file another process has open for that moment, so it is tried again."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(json.dumps(value, separators=(",", ":")).encode("utf-8"))
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise
    for attempt in range(50):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.02)


def remove(path: Path) -> None:
    """Gone, or an error. Windows refuses to delete a file for the moment another process - the
    runner, reading running.json for a kill - has it open, so it is tried again."""
    for attempt in range(50):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.02)


# The items a loop has claimed

def claims_path(folder: Path) -> Path:
    """The items the loop in `folder` holds, and how to reach their tracker: what a run that died
    holding them, or was ended by force, leaves for the next start - or the runner - to let go of."""
    return folder / "claims.json"


def interrupted_path(folder: Path) -> Path:
    """The session the loop in `folder` has at work, from just before it runs until its commit:
    what a start finds when the run before it was cut off - or stopped - in the middle of one, and
    takes up again (item smart-resume)."""
    return folder / "interrupted.json"


def kept_sessions_path(folder: Path) -> Path:
    """The sessions the loop in `folder` keeps to carry on, by the handle of the item each split into
    parts and left waiting on them (item split-resume)."""
    return folder / "kept-sessions.json"


def read_record(path: Path) -> dict | None:
    """A record another process may be writing, as status.json or that of a cut-off session, or None
    when there is none or it cannot be read."""
    # Windows refuses the read for the moment the record is replaced (write_json).
    for _ in range(50):
        try:
            record = json.loads(path.read_bytes().decode("utf-8"))
        except PermissionError:
            time.sleep(0.02)
            continue
        except (OSError, ValueError):
            return None
        return record if isinstance(record, dict) else None
    return None


def mark_fresh(folder: Path, fresh: bool) -> bool:
    """Says in the record of a loop's cut-off session whether its next start is to begin a new
    session in its place, or to carry it on (item start-afresh). Only while the loop is not
    running, which rewrites the record itself. Returns whether there is one to say it in."""
    path = interrupted_path(folder)
    record = read_record(path)
    if record is None:
        return False
    if bool(record.get("fresh")) != fresh:
        record.pop("fresh", None)
        write_json(path, dict(record, fresh=True) if fresh else record)
    return True


def _tracker_command() -> list[str]:
    """tracker.py run as an import rather than as a script: Python keeps an imported module's
    bytecode beside it, and compiles a script anew every time - ~20 ms of each of the ten or so
    calls an item takes (trackerstart). Its folder takes the place `-c` gives the current one on
    the module path, so the tool sees the path a script would. Where the folder cannot be written,
    it is compiled each time, as before."""
    script = tools.path("tracker.py")
    return [sys.executable, "-c",
            f"import sys; sys.path[0] = {str(script.parent)!r}; sys.argv[0] = {str(script)!r}; "
            "import tracker; tracker.main()"]


def _moment(written) -> datetime | None:
    """A comment's `at` as a moment, however the server wrote it, for finding a comment by it."""
    try:
        return datetime.fromisoformat(str(written).strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def _run_tracker(tracker: str, env: dict[str, str | None], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([*_tracker_command(), "--doc", tracker, *args],
                          capture_output=True, env=session.build_env(env))


def release_left(folder: Path) -> list[str]:
    """Lets go of every item claims.json in `folder` still names, and every quick-add request
    (`requests`, by their `added`), and says which were let go of - a request as "the quick-add
    request of <added>". One that cannot be released now stays named, to be tried again. An item
    whose commit is not upstream yet (`unsent`) stays claimed and named, so that no loop finishes it
    before the next start of this one has pushed it (item unpushed-finished). So does one whose
    session never came to its commit (interrupted.json): it is this loop's until the next start has
    gone on with it (item held-items)."""
    path = claims_path(folder)
    try:
        held = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return []
    kept = [handle for handle in held.get("handles") or [] if handle in (held.get("unsent") or []) or handle == halted_item(folder)]
    left, left_requests, released = list(kept), [], []
    for handle in held.get("handles") or []:
        if handle in kept:
            continue
        if _run_tracker(held["tracker"], held.get("env") or {}, "release", handle).returncode == 0:
            released.append(handle)
        else:
            left.append(handle)
    for added in held.get("requests") or []:
        if _run_tracker(held["tracker"], held.get("env") or {}, "inbox-release", added).returncode == 0:
            released.append(f"the quick-add request of {added}")
        else:
            left_requests.append(added)
    if left or left_requests:
        write_json(path, dict(held, handles=left, requests=left_requests))
    else:
        remove(path)
    return released


def halted_item(folder: Path) -> str | None:
    """The item of the session the loop in `folder` had at work and has not committed, or None."""
    record = read_record(interrupted_path(folder)) or {}
    return str(record["item"]) if record.get("item") else None


def held_left(folder: Path) -> set[str]:
    """The items claims.json in `folder` names: what its loop has claimed, running or not."""
    record = read_record(claims_path(folder)) or {}
    return {str(handle) for handle in record.get("handles") or []}


def mark_halted(project: str, name: str, killed: bool = False) -> bool:
    """Says for a loop that ended without a word - its process gone, or ended by force - that the
    item it had at work is halted: in the tracker, for whoever looks there, and in its record, with
    `killed` that a person ended it. Returns whether there was one to say it of. A loop that is
    running, or begins meanwhile, says it itself."""
    folder = loop_dir(project, name)
    record = read_record(interrupted_path(folder))
    if record is None or not record.get("item") or record.get("stopped") or lock_held(lock_path(project, name)):
        return False
    claims = read_record(claims_path(folder)) or {}
    if claims.get("tracker") and record["item"] in (claims.get("handles") or []):
        _run_tracker(claims["tracker"], claims.get("env") or {}, "halt", str(record["item"]), "--loop", name)
    try:
        with file_lock(lock_path(project, name)):
            if read_record(interrupted_path(folder)) != record:
                return False
            write_json(interrupted_path(folder), dict(record, stopped=datetime.now().astimezone().isoformat(timespec="seconds"),
                                                      **({"killed": True} if killed else {})))
    except Held:
        return False
    return True


# How a session stopped as its account has to be signed in to again ended, in its records.
SIGNED_OUT = "signed out"


def takes_of(record: dict) -> int:
    """How many times a cut-off session has been taken up again, for `resumeUpTo`: one a person
    killed, or that lost its login, is no sign that it cannot be finished, and the time it was taken up last is not counted."""
    resumes = record.get("resumes")
    resumes = resumes if isinstance(resumes, int) else 0
    return max(0, resumes - 1) if record.get("killed") or record.get("ended") in ("killed", SIGNED_OUT) else resumes


def unsent_left(folder: Path) -> set[str]:
    """The items the last run of the loop in `folder` left claimed, their commits still local."""
    try:
        return set(json.loads(claims_path(folder).read_bytes().decode("utf-8")).get("unsent") or [])
    except (OSError, ValueError):
        return set()


# The locks: each loop's own, and the script's

class Held(LoopError):
    """A lock another process - or another loop in this one - holds."""


@contextlib.contextmanager
def file_lock(path: Path, wait: float = 0.0) -> Iterator[None]:
    """The OS's lock on a file, tried again for `wait` seconds; Held if it cannot be had. Each open
    of the file is a holder of its own, so two in one process exclude each other too. A lock whose
    holder died is released by the OS, so nothing is left to clear up by hand."""
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait
    handle = open(path, "a+b")
    try:
        while not commits.try_lock(handle):
            if time.monotonic() >= deadline:
                raise Held(f"{path.name} is held.")
            time.sleep(0.05)
        try:
            yield
        finally:
            commits.unlock(handle)
    finally:
        handle.close()


def lock_held(path: Path) -> bool:
    """Whether a process holds the lock: taken and let go of again at once if nobody does."""
    try:
        with file_lock(path):
            return False
    except Held:
        return True


def lock_path(project: str, name: str) -> Path:
    """A loop's run lock, held while it runs. Each loop of a project has its own in the project's
    folder, where the others find it (item loop-like)."""
    return config.paths().data / "loops" / project / f"{name}.lock"


def alive_loops(project: str, but: str | None = None) -> list[str]:
    """The loops of this app working the project now, by their run locks: all but `but`."""
    return _alive_in(config.paths().data / "loops" / project, but)


def _alive_in(folder: Path, but: str | None) -> list[str]:
    if not folder.is_dir():
        return []
    return [lock.stem for lock in sorted(folder.glob("*.lock")) if lock.stem != but and lock_held(lock)]


class ScriptMutex:
    """run-agent-loop.ps1's own `Local\\run-agent-loop-<project>`, which keeps the script and the
    app from working one project at once (item switchover). Owned by the thread that took it, which
    is the one the whole loop runs in. macOS and Linux have no script, so there it is always had."""

    def __init__(self, project: str):
        self.held = sys.platform != "win32"
        self._mutex = None
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = wintypes.HANDLE
        kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._kernel = kernel
        self._mutex = kernel.CreateMutexW(None, False, config.script_mutex(project.lower()))
        if not self._mutex:
            # As before: a mutex that cannot be made keeps nobody out.
            self.held = True

    def take(self, wait: float = 0.0) -> bool:
        """Takes it if it is free, waiting up to `wait` seconds; whether this now holds it."""
        if self.held:
            return True
        # WAIT_OBJECT_0, or WAIT_ABANDONED: a script that died holding it.
        self.held = self._kernel.WaitForSingleObject(self._mutex, int(wait * 1000)) in (0, 0x80)
        return self.held

    def close(self) -> None:
        if self._mutex:
            if self.held:
                self._kernel.ReleaseMutex(self._mutex)
            self._kernel.CloseHandle(self._mutex)
            self._mutex = None
        self.held = sys.platform != "win32"


def script_holds(project: str) -> bool:
    """Whether something holds the script's mutex for the project: the script, or an app loop.
    Taken and let go of again at once if nobody does."""
    mutex = ScriptMutex(project)
    try:
        return not mutex.take()
    finally:
        mutex.close()


# How long a start tries again for a lock that is held: the runner, and a loop starting, look at
# each loop's lock and the script's mutex by taking them for a moment.
LOCK_RETRY = 1.0


@dataclass
class RunLock:
    """What a running loop holds: its own lock, and the script's mutex - or not, while another app
    loop on the project has it."""

    project: str
    name: str
    mutex: ScriptMutex
    # The project's other app loops alive as this one began.
    others: list[str]

    def retake(self) -> bool:
        """Takes the script's mutex if this loop does not have it and it is free: between items, so
        that it is held again once the loop that had it ends."""
        return self.mutex.take()


@contextlib.contextmanager
def run_lock(project: str, path: Path, wait: float = 0.0) -> Iterator[RunLock]:
    """The loop's own lock, and the script's mutex. Raises LoopError when the loop is running
    already, or when the script works the project: the mutex held while no other loop of this app
    on the project is alive. A loop that cannot have the mutex because another of this app's loops
    has it goes on without, and takes it between items once it is free."""
    name = path.stem
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(file_lock(path, max(wait, LOCK_RETRY)))
        except Held:
            raise LoopError(f"The loop {name} is already working {project}.") from None
        mutex = stack.enter_context(contextlib.closing(ScriptMutex(project)))
        mutex.take(LOCK_RETRY)
        # Looked at after the mutex, so that a loop starting beside this one is seen either way.
        others = _alive_in(path.parent, name)
        if not mutex.held and not others:
            raise LoopError(f"A loop is already working {project}: the script, run-agent-loop.ps1.")
        yield RunLock(project, name, mutex, others)


# Extra usage, which an account may not allow (item 83ys)

class OverageGuard:
    """Ends a session on its first rate report of extra usage when its account allows none (item
    83ys). claude goes on into extra usage by itself once a window runs out, if the account lets
    it; the loop's limits are looked at only between sessions, so one session could otherwise
    spend extra usage for as long as it runs. At most what the call that report came with cost is
    billed. The session's tree is ended as runner ends it on each system."""

    def __init__(self, allowed: bool, on_start: Callable[[subprocess.Popen], None] | None):
        self.allowed = allowed
        self.on_start = on_start
        self.process: subprocess.Popen | None = None
        self.cut = False
        self.rate: dict | None = None

    def started(self, process: subprocess.Popen) -> None:
        self.process = process
        if self.on_start:
            self.on_start(process)

    def watch(self, on_event: Callable[[session.Event], None]) -> Callable[[session.Event], None]:
        def seen(event: session.Event) -> None:
            on_event(event)
            if event.kind == "rate" and not self.allowed and not self.cut and usage.using_overage(event.data):
                self.cut = True
                self.rate = event.data
                self.end()
        return seen

    def end(self) -> None:
        # runner imports this module, so it is imported only here.
        from agentloop import runner

        if self.process is not None and self.process.poll() is None:
            runner.end_tree(self.process.pid)


# What a phase used

@dataclass
class Phase:
    """What a phase used, over every session it took - one stopped by a usage limit used some too
    (`$script:Phase`)."""

    cost: float = 0.0
    turns: int = 0
    ms: int = 0
    input: int = 0
    read: int = 0
    write: int = 0
    output: int = 0
    model: str | None = None


@dataclass
class Plan:
    kind: str
    route: dict


@dataclass
class Resume:
    """A session cut off before its commit, taken up again as a run starts (item smart-resume):
    the item and the kind of work it was, its route, and the session to run - the same id carried
    on (`resume`), or a new one when its engine never saved the first or a person asked for a new
    one (`fresh`) - with the prompt it is given and the snapshot taken before the cut-off session,
    which its commit is reckoned from."""

    item: dict
    kind: str
    route: dict
    session: str
    prompt_kind: str
    resume: bool
    before: commits.Snapshot
    scratch: Path
    # What the cut-off session changed, as `commits.since` gives it, for the prompt.
    files: dict[str, dict[str, list[str]]]
    # How many times it has been taken up, this one included.
    resumes: int = 1
    # A new session because a person asked for one (item start-afresh), whatever its engine saved.
    fresh: bool = False
    # The logs of the session cut off, and of those before it on the item.
    logs: list[str] = field(default_factory=list)
    # The account the session cut off ran on, where this one is on another, which has none of it.
    other_account: str | None = None
    # The work an earlier loop handed over, which the session cut off had been given.
    handed: dict | None = None


# The loop

class Run:
    """One loop on one project, as one run of run-agent-loop.ps1 is."""

    # Whether it says in auto.json which account it is on (item auto-worker-choice): set as a run is
    # made, and off for one a test builds bare.
    choosing = False
    # The id an engine's program gave a session, by the id the loop began it with, for a program
    # that names its sessions itself (item engine-seam): empty for Claude, which is given one.
    # Replaced and never added to, so that this empty one is no run's to change.
    engine_ids: dict[str, str] = {}
    # The tokens of the run that its cost leaves out, their model's price not known (item codex-usage).
    run_unpriced = 0
    # The account its last item was on, which the pick for the next weighs, and the accounts not
    # blocked at its last look (item account-tag-rules).
    before_pick: str | None = None
    offered: set[str] | frozenset[str] = frozenset()
    # The items claimed whose session has not come to its commit: this loop's until its next start has
    # gone on with them (item held-items). Replaced, never added to, as `engine_ids` is.
    held: set[str] | frozenset[str] = frozenset()
    # Whether the tracker's template says which loop has an item, as the last claim found.
    marked = False
    # The work handed over on the item at work, while its prompt is written.
    handed: dict | None = None
    # A session that failed for want of room on a drive: gone on with once there is some.
    out_of_room = False
    # Set by a session stopped as its account has to be signed in to again (item signed-out): why,
    # and that the loop waits for it rather than end. `login_retried` is that a login found over had
    # just been written anew, by another session on the account, and so was tried once more.
    signed_out: str | None = None
    wait_login = False
    login_retried = False
    # A stop or a kill asked while a cut-off session could not be taken up yet.
    wait_ended = False

    def __init__(
        self,
        machine: config.Machine,
        loop: config.Loop,
        *,
        out: Callable[[str], None] = print,
        paint: Callable[[str, str | None], str] = colours.plain,
        clock: usage.Clock | None = None,
        overrides: dict | None = None,
        worker: str | None = None,
        on_start: Callable[[subprocess.Popen], None] | None = None,
        lock_wait: float = 0.0,
        setup_only: bool = False,
        again: bool = False,
        managed: bool = False,
    ):
        self.out = disk.tolerant(out)
        # Started by the runner, as a process of its own: such a run, waiting in Auto start, moves
        # to a newer build by handing its start over to it (item autoloops-update). One in a
        # terminal is only told of the build.
        self.managed = managed
        # A run that only sets the project up, and runs no session: `agentloop setup`, and the
        # page's Rerun setup on a loop that is stopped (item project-setup). `again` runs the
        # script whether or not it is due.
        self.setup_only = setup_only
        self.again = again
        self.paint = paint
        self.clock = clock or usage.Clock()
        self.on_start = on_start
        self.lock_wait = lock_wait
        self.machine = machine
        self.loop = loop
        worker_name = worker or loop.worker
        self.choosing = True
        # The accounts left out of its picks and why, as last said (_left_out), and the kinds of work
        # of its own that waited for an account, each said once (_ready).
        self.told_left_out: dict[str, str] = {}
        self.told_waiting: set[str] = set()
        found = machine.settings.worker(worker_name)
        if found is None:
            raise LoopError(f'No worker named "{worker_name}" in the settings.')
        if not found.accounts:
            raise LoopError(f"Worker {found.name} has no accounts to run a session on: add one, with agentloop accounts add --worker {found.name}.")
        # Who the loop is to the tracker, the whole run; what its sessions run on is `self.account`,
        # picked for each item.
        self.worker = found
        self.project = loop.project

        # The tracker is a document on an Overseer server, named as it is there, reached at the
        # server the loop names, else its worker (item loop-from-url), with the key of the Overseer
        # account the loop acts as, and its sessions too, whichever account runs them.
        overseer = config.overseer_for(machine.settings, loop, worker_name)
        key = config.expand(overseer["keyFile"]) if overseer else None
        if not overseer or not key.is_file():
            if loop.overseer:
                raise LoopError(f"{self.project}'s tracker is on a server, but the key file loop {loop.name} names is not there.")
            raise LoopError(f"{self.project}'s tracker is on a server, but worker {self.worker.name} names no file holding the agents' key.")
        self.overseer: dict = overseer
        self.tracker_env: dict[str, str | None] = {"OVERSEER_URL": str(overseer["server"]).rstrip("/"),
                                                   "OVERSEER_KEY_FILE": str(key.resolve())}

        # The project: its definition read from the tracker, or the copy kept when the server
        # cannot be reached (item doc-read).
        self.loop_dir = loop_dir(self.project, loop.name)
        try:
            loaded = definition.project_for(machine, loop, self.loop_dir, worker=worker_name)
        except config.ConfigError as error:
            raise LoopError(str(error)) from None
        project = loaded.project
        assert project is not None
        # What the run says first: that it starts from the copy, or on a changed definition, when
        # it does.
        self.definition_note = loaded.note
        # The definition document's version, for the check between sessions (item doc-change),
        # and whether the server was away at the last one, so that it is said once.
        self.definition_tag = loaded.tag
        self.definition_away = False
        self.project_def = project
        # What the project's setup script left for its sessions, once it has run or been read
        # (item project-setup); None while there is none.
        self.project_env: setup.SessionEnv | None = None
        self.overrides = {name: value for name, value in (overrides or {}).items() if value is not None}
        self.settings = config.loop_settings(machine, loop, project)
        self.settings.update(self.overrides)
        check_transcribe_only(loop.name, self.settings)
        try:
            # A change waiting to be accepted is the definition the run goes on with once it is,
            # and the run is held until then: a copy that left this OS out, put right on the
            # server, must not refuse the start that would show the fix (item 4rw6). `_take`
            # judges it again when it is accepted.
            waiting = definition.pending(self.loop_dir, loop.tracker) if loaded.pending else None
            config.check_system(definition.project(loop.tracker, waiting["definition"]) if waiting else project)
            placed = config.place_repos(loop, project)
        except config.ConfigError as error:
            raise LoopError(str(error)) from None
        self.placed = placed
        self.repos: list[Path] = placed.tops
        self.workdir = self.repos[0]
        self.tracker = _slashes(placed.tracker_name)

        data = config.paths().data
        self.log_dir = data / "logs" / self.project
        self.attempts = self.log_dir / "attempts.jsonl"
        self.stop_file = self.loop_dir / "stop"
        self.kill_file = self.loop_dir / "kill"
        self.state_file = self.loop_dir / "running.json"
        self.claims_file = claims_path(self.loop_dir)
        self.status_file = self.loop_dir / "status.json"
        # The files left uncommitted, changed before a session and again, from one session to the
        # next and from one run to the next (item leftfiles): commits.track_left's record.
        self.left_file = self.loop_dir / "left.json"
        # The session at work until its commit, for the next start to take up again if it is cut
        # off before it (item smart-resume).
        self.interrupted_file = interrupted_path(self.loop_dir)
        self.system_file = self.loop_dir / "system.md"
        self.session_settings = self.loop_dir / "session-settings.json"
        # Where a push replays the clones' commits onto their upstream, a worktree for each.
        self.worktrees = self.loop_dir / "sync"
        self.lock_file = lock_path(self.project, loop.name)
        self.lock: RunLock | None = None
        cliupdate.settle(lambda line: self.say(f" {line}", "DarkYellow"))
        self._begin_on_first()

        # The run's state, as the script keeps it in its script scope.
        self.started_at = ""
        self.iteration = 0
        self.run_cost = 0.0
        self.last_rate: dict | None = None
        self.killed = False
        # A stop or a kill asked while paused at an account's limit, before a triage's build.
        self.limit_stopped = False
        # How the run ended, when a person or the queue ended it rather than an error: "stop",
        # "kill", "autoOff", "empty" or "update" (items autoloops-start, autoloops-update). Written
        # into the final status, so that `serve` starting again can tell a loop a person ended from
        # one that only died.
        self.ended_by: str | None = None
        self.seen: dict[str, dict] = {}
        self.session_spent: dict[str, session.Spent] = {}
        self.session_context = 0
        self.suggested: str | None = None
        self.went_on_from: str | None = None
        self.commits: list[dict] = []
        self.phase = Phase()
        self.variables: dict[str, str | None] = {}
        self.scratch: Path | None = None
        self._beside: list[str] | None = None
        # What the project says about its tags, read once a run: it is the same answer for every
        # item, and a tracker.py call is most of an item's overhead (trackerstart).
        self._tags: dict | None = None
        # The item as complete_session last read it, for invoke_item to go on from without
        # reading it again; None once a merge session may have changed it.
        self.last_shown: dict | None = None
        # The cut-off session the session at work takes up again, while its prompt is written.
        self.resuming: Resume | None = None
        self.status: dict = {}
        # The items this run holds now, and the one a session could not have: another loop's.
        self.claimed: set[str] = set()
        # Of those, the ones whose commit is not upstream yet: kept past the run, for the next start
        # to push first, so that no loop finishes them while their work is local (item finish-after-push).
        self.kept: set[str] = set()
        # The quick-add requests it holds, by their `added`, while it files them.
        self.requests_claimed: set[str] = set()
        self.taken: str | None = None
        # Why the last claim was refused, in tracker.py's words, when it was not another loop's.
        self.refused = ""
        # The conflict a merge phase is asked to resolve.
        self.conflict: sync.Conflict | None = None
        # Whether those are commits found in the clone before a session, which no session is left of.
        self.found = False
        # What tracker.py gave as the reason of its last failure.
        self.tracker_said = ""
        # The finished replay one is asked to check.
        self.combined: sync.Combined | None = None
        # The commit a hook refused, which one is asked to put right.
        self.refusal: commits.Refused | None = None
        # The tracker's watch stream while the loop is idle, for a test to see.
        self.watcher: watch.Watcher | None = None
        # The items whose voice messages could not be transcribed this run, and why: skipped for
        # the rest of it, said once (item voice-loop).
        self.unheard_failed: dict[str, str] = {}
        # The quick-add requests that could not be filed this run, by their `added`, and why:
        # skipped for the rest of it, said once (item quick-add); and those left for a loop that
        # transcribes, said once.
        self.inbox_failed: dict[str, str] = {}
        self.inbox_left: set[str] = set()
        # The rules that could not be spawned this run: left for the rest of it, said once (item
        # tracker-rules).
        self.rules_failed: set[str] = set()
        # The items flagged asked that tracker.py could not lift once their question was answered
        # by a click: left held for the rest of the run (item md-controls-agents).
        self.answer_failed: set[str] = set()
        # Whether this run has given up the seat on the bench a killed run of the loop may have
        # left, and whether a sit or a leave has failed - said once a run (item projbench).
        self.bench_cleared = False
        self.bench_failed = False
        # The files changed before a session and not touched by it that this run has said, once.
        self.told_untouched: set[tuple[str, str]] = set()
        # The newer build this run ends to move to, the one a run in a terminal was told of, and
        # when an idle wait last looked for one (item autoloops-update).
        self.moving_to: str | None = None
        self.told_newer: str | None = None
        self.update_looked: float | None = None

    def _begin_on_first(self) -> None:
        """The run on the first of its accounts that can be used, until the pick for its first item.
        One with a single account is refused here when that one cannot sign in, rather than by its
        first session after a triage's worth of waiting (item claude-container)."""
        settings = self.machine.settings
        every = self._every(settings)
        if not every:
            raise LoopError(f"Worker {self.worker.name} takes no {'voice messages' if self.transcribe_only() else 'items'} for this loop: "
                            "no row of its work names an account it has.")
        self.account = settings.account(every[0])
        one = self._only_one(settings)
        if one is not None:
            self.account = one
            try:
                self.engine.sign_in_variables(one.sign_in)
            except session.SessionError as error:
                raise LoopError(str(error)) from None
        else:
            out = self._unusable(settings, every)
            self.account = settings.account(next((name for name in every if name not in out), every[0]))
        self.program = self.engine.find_program(self.engine.setting(settings))

    @property
    def engine(self) -> engine.Engine:
        """The engine the account's sessions run on. A pick may change it, and `_take_account` then
        changes `program` with it."""
        return engine.of(self.account)

    @property
    def account_folder(self) -> str | None:
        """The folder the account's sessions run on, as its engine takes it."""
        return self.engine.account(self.account)

    def engine_id(self, session_id: str) -> str:
        """The id the engine knows a session by, of the one the loop began it with."""
        return self.engine_ids.get(session_id, session_id)

    def _named(self, session_id: str, name: str) -> None:
        """The engine's program gave the session the loop began as `session_id` a name of its own:
        what carries it on from here - the page's status, and the record the next start takes a
        cut-off session up from - has that name. Both only where they are of this session: one
        resolving a conflict before an item is neither's."""
        was = self.engine_id(session_id)
        if name == was:
            return
        self.engine_ids = {**self.engine_ids, session_id: name}
        if self.status.get("session") == was:
            self._status(session=name)
        record = self._read_interrupted()
        if record is not None and record.get("session") == was:
            self._write_interrupted(dict(record, session=name))

    def _account_name(self) -> str:
        """The account the session at work is on, as the usage line names it."""
        return self.engine.account_name(self.variables.get(self.engine.home_variable))

    def _status(self, **changes) -> None:
        """status.json, for the page: written on each change, whole."""
        self.status.update(changes)
        self.status["updated"] = self._now()
        try:
            write_json(self.status_file, self.status)
        except OSError as error:
            # Only what the page shows: the next change writes it whole again.
            if not disk.is_full(error):
                raise

    def _when_room(self, write: Callable[[], None], what: str) -> None:
        """A record the next start needs, written once its drive has room for it: a full one is
        waited out, and does not end the loop (item held-items). A kill leaves it unwritten."""
        told = False
        while True:
            try:
                write()
                return
            except OSError as error:
                if not disk.is_full(error):
                    raise
            if self._killed():
                return
            if not told:
                told = True
                self.say(f"  No room on the drive to write {what}. Waiting for some.", "Red")
            self.clock.sleep(usage.POLL_SECONDS)

    def _now(self) -> str:
        return datetime.fromtimestamp(self.clock.now()).astimezone().isoformat(timespec="seconds")

    def _took_rate(self, rate: dict) -> None:
        self.last_rate = rate
        self._status(usage=usage.usage_line(rate, self._account_name()),
                     usageResets=usage.usage_resets(rate))
        self._keep_rate(rate)

    def _keep_rate(self, rate: dict) -> None:
        try:
            accounts.save_usage(self.account.name, rate, self.clock.now())
        except OSError:
            # The page's record of it only; the loop goes on without it.
            pass

    # Settings, by the script's names

    def _s(self, key: str):
        return self.settings[key]

    # tracker.py

    def _tracker(self, *args: str) -> subprocess.CompletedProcess:
        return _run_tracker(self.tracker, self.tracker_env, *args)

    def tracker_for(self, handle: str, *args: str) -> subprocess.CompletedProcess:
        """tracker.py for what the loop writes of its own accord while it has an item in hand: signed
        as a loop's, which a question has to be for a click to answer it, and what it files is that
        item's owner's, flagged auto."""
        return _run_tracker(self.tracker, {**self.tracker_env, "AGENT_AUTHOR": "agentloop", "AGENTIC_LOOP": "1",
                                           "OVERSEER_ITEM": f"{Path(self.tracker).stem}:{handle}"}, *args)

    def read_tracker(self, *args: str) -> dict | None:
        """Asks tracker.py, which answers in one line of JSON; None if it refused (`Read-Tracker`)."""
        done = self._tracker(*args)
        text = done.stdout.decode("utf-8", errors="replace").strip()
        if done.returncode != 0 or not text:
            self.tracker_said = ((done.stderr or b"").decode("utf-8", errors="replace").strip().splitlines() or [""])[-1]
            return None
        try:
            return json.loads(text)
        except ValueError:
            return None

    def patiently(self, ask: Callable[[], object], what: str):
        """An answer of tracker.py's that the loop cannot go on without, asked for again when it
        fails: a server that restarts, or a moment without a network, is no reason to stop. None
        when it failed every time."""
        for pause in (*TRACKER_PAUSES, None):
            answer = ask()
            if answer is not None or pause is None or self._killed():
                return answer
            self.say(f"tracker.py could not {what}{f': {self.tracker_said}' if self.tracker_said else ''}. Trying again in {pause} seconds.", "DarkYellow")
            self.clock.sleep(pause)

    def read_next(self, *args: str) -> dict | None:
        """`tracker.py next`: the item to take, or the signal. A worker with a manager asks for that
        user's items first, one that takes only its account's items for those alone, and the rules
        of its accounts are given with it; every `next` goes through here so that they cannot differ."""
        rules = self._next_rules(self._takers(in_session="--prefer" in args))
        answer = self.read_tracker("next", *args, *rules)
        # A question answered by a click in the asking comment frees its item, which may be the
        # one to take: asked again once their flags are off (item md-controls-agents). A dry run
        # writes nothing.
        if answer is not None and self.status and self.lift_answered(answer.get("answered") or []):
            answer = self.read_tracker("next", *args, *rules) or answer
        # The account the loop signs in as, and the items held for other accounts by a mention
        # (item assign-bot), for the page to warn about a bot no loop here runs. Each answer
        # replaces the last, so a mention taken back clears the warning. A dry run, whose status a run never
        # began, writes none.
        if answer is not None and self.status:
            self._status(account=answer.get("me"), others=answer.get("others") or [],
                         unheard=len(answer.get("unheard") or []), assignedOnly=self.assigned_only(),
                         unassigned=len(answer.get("unassigned") or []), tagged=len(answer.get("tagged") or []),
                         taggedBy=kept_reasons((answer.get("taggedBy") or {}).values()))
        return answer

    def _next_rules(self, takers: dict[str, dict] | None) -> tuple[str, ...]:
        return (*(("--owner", self.worker.manager) if self.worker.manager else ()),
                *(("--assigned-only",) if self.assigned_only() else ()),
                *(("--takers", json.dumps(takers)) if takers is not None else ()))

    # What runs each kind of work (items work-settings, work-pick)

    def _choices(self, row: str, settings: config.Settings | None = None) -> list[work.Choice]:
        """What a row of the worker's `work` is run by, as the settings are now, so that a change on
        the page reaches the next pick: the choices with an account of the worker's, the run's one
        model in the place of theirs if it has one. None for work this loop does not take."""
        settings = settings or self._settings_now()
        worker, loop = settings.worker(self.worker.name) or self.worker, settings.loop(self.loop.name) or self.loop
        found = work.choices(worker, loop, row, self.project_def.settings, settings.accounts)
        return [replace(c, route=self._one_model(c.route, engine.ENGINES[c.engine])) for c in found if c.accounts]

    def _rows(self) -> tuple[str, ...]:
        """The rows of what this loop takes: items', or for one that only transcribes, its calls'."""
        return ("voice", "file") if self.transcribe_only() else work.ITEM_ROWS

    def _every(self, settings: config.Settings) -> list[str]:
        """The accounts that run some of what this loop takes, in the settings' order."""
        serving = {name for row in self._rows() for c in self._choices(row, settings) for name in c.accounts}
        return [a.name for a in settings.accounts if a.name in serving]

    def _only_one(self, settings: config.Settings) -> config.Account | None:
        """The account, where the loop has no other to go to: it then waits on that one's own limits
        and sign-in, with its figures and its **Go on** (`_pause`), rather than for any of several."""
        every = self._every(settings)
        if len(every) > 1:
            out = self._unusable(settings, every)
            every = [name for name in every if name not in out]
        return settings.account(every[0]) if len(every) == 1 else None

    def _unusable(self, settings: config.Settings, names: Iterable[str]) -> dict[str, str]:
        """Why each of the accounts that has no sign-in to use, or whose engine's program is not on this
        machine (item auto-engine-program), cannot be used. Looked for at each pick, so that one
        made good meanwhile is used."""
        missing: dict[str, str | None] = {}
        out = {}
        for name in names:
            account = settings.account(name)
            if account is None:
                continue
            its = engine.of(account)
            # The run's own engine has its program already.
            if its.name not in missing and not (its is self.engine and getattr(self, "program", None)):
                try:
                    its.find_program(its.setting(settings))
                    missing[its.name] = None
                except session.SessionError as error:
                    missing[its.name] = str(error)
            why = missing.get(its.name) or choose.no_sign_in(account)
            if why:
                out[name] = why
        return out

    def _pick(self, choices: list[work.Choice], *, only: list[str] | None = None, take: bool = True, busy: bool = True) -> choose.Picked:
        """`choose.pick` among the choices, with what this run knows. An OSError when who works where
        cannot be read."""
        settings = self._settings_now()
        one = self._only_one(settings)
        out = self._unusable(settings, [name for c in choices for name in c.accounts])
        if one is not None:
            out.pop(one.name, None)
        return choose.pick(settings, self.loop, self.tracker, choices, alive=self._alive_other, last=self.before_pick,
                           now=self.clock.now(), take=take, busy=busy, only=only, left_out=out, alone=one.name if one else None)

    def _pick_or_first(self, choices: list[work.Choice], **how) -> choose.Picked:
        """`_pick`, or the first that could do where who works where cannot be read."""
        try:
            return self._pick(choices, **how)
        except OSError as error:
            settings, only = self._settings_now(), how.get("only")
            for choice in sorted(choices, key=lambda c: c.priority):
                for name in choice.accounts:
                    account = settings.account(name)
                    if account is not None and (only is None or name in only):
                        self.say(f" Who works where could not be read ({type(error).__name__}); taking {name}.", "DarkYellow")
                        return choose.Picked(account, choice, [choose.Judged(account, choice.priority)])
            return choose.Picked(None)

    # Which items an account may take, by their tags (item account-tag-rules) and the work it runs

    def _rules(self, settings: config.Settings) -> dict[str, dict]:
        """The rule of each account of the worker's that has one: its tags of the loop's `accountTags`
        as they are now, and the rows it runs where those are not all. An account that only runs a
        build after a failed one has no row of its own, and its tags are still asked after."""
        found = settings.loop(self.loop.name)
        tags = (found.settings if found is not None else self.settings).get("accountTags") or {}
        runs: dict[str, list[str]] = {}
        for row in (*work.ITEM_ROWS, "retry"):
            for c in self._choices(row, settings):
                for name in c.accounts:
                    runs.setdefault(name, [])
                    if row != "retry" and row not in runs[name]:
                        runs[name].append(row)
        rules = {}
        for name, rows in runs.items():
            rule = {k: v for k, v in (tags.get(name) or {}).items() if v}
            if len(rows) < len(work.ITEM_ROWS):
                rule["work"] = rows
            rules[name] = rule
        return rules

    def _takers(self, in_session: bool = False) -> dict[str, dict] | None:
        """The accounts the next item may be taken on, each with its rule: every one that is not
        blocked. None when no rule bears on them, and `next` is asked as ever. A session going on to
        another item (`in_session`) stays on its account, whichever that is."""
        # One that only transcribes takes no item.
        if self.transcribe_only():
            return None
        settings = self._settings_now()
        rules = self._rules(settings)
        if in_session:
            rule = rules.get(self.account.name, {"work": []})
            return {self.account.name: rule} if rule else None
        free, _ = self._candidates(settings, rules)
        self.offered = set(free)
        # With none free there is nothing to offer, whatever the rules.
        if free and not any(rules.values()):
            return None
        return {name: rules[name] for name in free}

    def _candidates(self, settings: config.Settings, rules: dict[str, dict]) -> tuple[list[str], list[str]]:
        """The accounts with a rule that are not blocked now, best first, and all of them that can be
        used. The loop's only one counts as free: it is waited on by itself, before an item (`_pause`)."""
        one = self._only_one(settings)
        alone = [one.name] if one is not None else []
        try:
            picked = self._pick([work.Choice("", [name], {}) for name in rules], take=False)
        except OSError:
            return list(rules), list(rules)
        free = [j.account.name for j in picked.judged if not j.blocked]
        return [*(name for name in alone if name not in free), *free], [j.account.name for j in picked.judged]

    def _awaiting(self, answer: dict) -> list[str]:
        """With nothing to take, the accounts the next item is for when each of them is blocked now:
        the loop waits for them rather than end. Empty when no item is so held."""
        waited: list[str] = []
        by: list[str] = []
        said = ""
        if answer.get("tagged"):
            settings = self._settings_now()
            rules = self._rules(settings)
            free, every = self._candidates(settings, rules)
            if set(free) != set(every):
                wider = self.read_tracker("next", *self._next_rules({name: rules[name] for name in every})) or {}
                waited = list(wider.get("takers") or [])
                by = kept_reasons(why for name, why in (wider.get("barred") or {}).items() if name in free)
                said = f"{wider.get('handle')} is only for {', '.join(waited)}{by_its(by)}{',' if by else ' -'}"
        if not waited:
            # Nor are the calls this loop makes of its own left for a loop that may never come.
            row = ("voice" if self._unheard(answer) and self.transcribing() else
                   "file" if self._requests(answer) and self._files() else None)
            if row and not self._ready(row):
                waited = list(dict.fromkeys(name for c in self._choices(row) for name in c.accounts))
                said = f"What waits to be {'transcribed' if row == 'voice' else 'filed'} is for {', '.join(waited)} -"
        if waited != (self.status.get("awaiting") or []):
            if waited:
                self.say(f" {said} none of them free now. Waiting until one is.", "Yellow")
            self._status(awaiting=waited, awaitingBy=by)
        return waited

    def _newly_free(self) -> bool:
        """Whether an account blocked at the last look is free now."""
        settings = self._settings_now()
        return bool(set(self._candidates(settings, self._rules(settings))[0]) - self.offered)

    def lift_answered(self, handles: list[str]) -> bool:
        """`tracker.py answered` for the items next named as answered by a click: their asked flags
        taken off, each with a comment saying so. True when one was. One that could not be lifted
        is not tried again this run, so that a refusal never turns every `next` into two."""
        handles = [h for h in handles if h not in self.answer_failed]
        if not handles:
            return False
        done = self.read_tracker("answered", *handles)
        lifted = (done or {}).get("lifted") or []
        for handle in handles:
            if handle in lifted:
                self.say(f"{handle}: its question was answered by a click - the asked flag is off.", "Green")
            else:
                self.answer_failed.add(handle)
                self.say(f"{handle}: its question looked answered by a click, but tracker.py could not take the asked flag off. It is left held.", "DarkYellow")
        return bool(lifted)

    def _tracker_text(self, *args: str) -> str:
        # Its lines joined with a line feed, as PowerShell's -join gives them, whatever line ends
        # python wrote on this OS.
        return "\n".join(self._tracker(*args).stdout.decode("utf-8", errors="replace").splitlines())

    # Claiming the item at work

    def _write_claims(self) -> None:
        if self.claimed or self.requests_claimed:
            value = {"tracker": self.tracker, "env": self.tracker_env, "handles": sorted(self.claimed),
                     **({"unsent": sorted(self.kept)} if self.kept else {}),
                     **({"requests": sorted(self.requests_claimed)} if self.requests_claimed else {})}
            self._when_room(lambda: write_json(self.claims_file, value), "which items the loop has claimed")
        else:
            remove(self.claims_file)

    def claim(self, handle: str, worker: str | None = None, hold_only: bool = False, again: bool = False) -> bool | None:
        """Marks the item as this loop's for its session, with `worker` - who works it - for the
        page to show: True when it is, False when another loop has it already or it is for another
        account (item for-col) - `refused` saying which - None when tracker.py could not say.
        `hold_only` only holds it against other loops, whoever it is for, and does not make it
        this account's: what transcribing it takes (item voice-tweaks). A worker that takes only
        its account's items is refused one for no one by now too (item assigned-only). `again` is
        for the item of a cut-off session, which this loop has claimed already (item held-items)."""
        self.refused = ""
        name = self._name()
        said = self.read_tracker("claim", handle, *(("--worker", worker) if worker else ()),
                                 *(("--hold-only",) if hold_only else ()),
                                 *(("--assigned-only",) if self.assigned_only() else ()),
                                 *(("--loop", name) if name else ()), *(("--again",) if again else ()))
        if not said:
            return None
        if not said.get("claimed"):
            # tracker.py's own refusal only when it is not the claim button's, which the line
            # has always put as another loop at work.
            refusal = str(said.get("refused") or "")
            self.refused = refusal if refusal.startswith("it is for ") else ""
            return False
        self.marked = bool(said.get("loop"))
        self.claimed.add(handle)
        self._write_claims()
        return True

    def _name(self) -> str | None:
        """The loop's name, as the tracker shows it."""
        found = getattr(self, "loop", None)
        return found.name if found is not None else None

    def _halt(self, handle: str) -> None:
        """Keeps the item of a session that did not come to its commit: it stays claimed, marked in
        the tracker as halted, and in its record as stopped, until the next start goes on with it
        (item held-items). A template without the marks refuses them, and the claim stands alone."""
        self.held = {*self.held, handle}
        record = self._read_interrupted()
        if record is not None and record.get("item") == handle:
            self._write_interrupted(dict(record, stopped=self._now()))
        name = self._name()
        self._tracker("halt", handle, *(("--loop", name) if name else ()))

    def release(self, handle: str) -> None:
        """Lets go of an item claimed. One that cannot be let go of now is left in claims.json, for
        the next start to try again."""
        if handle not in self.claimed:
            return
        if self._tracker("release", handle).returncode == 0:
            self.claimed.discard(handle)
            self._write_claims()
        else:
            self.say(f"  {handle} could not be released; the next start of this loop tries again.", "DarkYellow")

    # The prompts

    def item_context(self, item: dict) -> str:
        """The item as tracker.py show prints it, and what the project says about the tags it
        carries (`Get-ItemContext`)."""
        h = item["handle"]
        # One call for both: `show --json` carries the text `show` prints. Its lines are joined
        # with a line feed, as _tracker_text joins them.
        details = self.read_tracker("show", h, "--json")
        shown = "\n".join(str((details or {}).get("text") or "").splitlines()).strip()
        text = f"\n\nThe item, as tracker.py show {h} prints it now:\n\n{shown}\n"
        tags = self.tags()
        if tags:
            carried = [t.strip() for t in str((details or {}).get("labels") or "").split(",")] if details and details.get("labels") else []
            said, others = [], []
            for name, value in tags.items():
                if not value.get("about"):
                    continue
                if name in carried:
                    said.append(f"## {name} - {value.get('name')}\n\n{value.get('about')}")
                else:
                    others.append(f"{name} ({value.get('name')})")
            if said:
                text += "\nWhat the project says about the tags this item carries:\n\n" + "\n\n".join(said) + "\n"
            if others:
                text += f"\nOther tags with something to say: {', '.join(others)} - tracker.py tag <tag> prints what one says, should the work turn out to reach that part.\n"
        return text + "\n"

    def tags(self) -> dict | None:
        """`tracker.py tag --json`, read the first time it is asked for in a run; a read that
        failed is tried again next time."""
        if self._tags is None:
            self._tags = self.read_tracker("tag", "--json")
        return self._tags

    def beside(self) -> list[str]:
        if self._beside is None:
            self._beside = [line for line in self._tracker_text("projects").splitlines() if line.strip()]
        return self._beside

    def prompt(self, kind: str, item: dict, from_: str | None) -> str:
        """What each kind of session is told (`Get-Prompt`). `from_` is the item a session has just
        finished, when it goes on to this one at its own asking."""
        h = item["handle"]
        if kind == "merge":
            return self.merge_prompt(h)
        if kind == "recheck":
            return self.recheck_prompt(h)
        if kind == "refused":
            return self.refused_prompt(h)
        if kind == "resume":
            return self.resume_prompt(h)
        # The session that split the item, carried on with it as its stage says.
        parted = kind == "parts"
        if parted:
            kind = kind_of(item)
            picked = self.parts_done_paragraph(item)
        elif from_:
            picked = (f"Your work on {from_} has been committed. As you asked, go on in this same session with {h}, "
                      f"at {item.get('stage')}, in the tracker {self.tracker}: work that item and no other now.")
        else:
            picked = (
                "AUTOTASK.md and the project's brief are in your system prompt: follow them, and do not read either file again. "
                f"The loop has picked the item for you: {h}, at {item.get('stage')}, in the tracker {self.tracker}. "
                f"The repositories you may change, which the loop commits, are {', '.join(_slashes(r) for r in self.repos)} - run git in those folders and no others. "
                f"For files of your own, use the scratch folder {self.variables.get('AGENT_SCRATCH')}, also in AGENT_SCRATCH. "
                "Work that item and no other."
            )
        beside = self.beside() if not parted else []
        if beside and not from_:
            picked += (f" The other projects' trackers beside this one: {', '.join(beside)}. An item of one is named <project>:<handle>: "
                       "tracker.py show reads it, after waits on it, and file --into <project> files an item there - as AUTOTASK.md says under Other projects.")
        # A build going on from its own triage has the item before it already.
        if kind != "continue":
            picked += self.item_context(item)
        if kind != "continue" and not from_:
            # A new session in the place of one cut off, whose transcript claude never saved or
            # which the owner would not have carried on (item start-afresh): its changes are said
            # to be this item's before the status would have them the owner's.
            if self.resuming is not None:
                picked += self.cut_off_paragraph(h, saved=False) + "\n\n"
            if self.handed is not None:
                picked += self.handed_paragraph(h) + "\n\n"
            picked += commits.repo_status(self.repos)
        close = self.close_prompt(h)
        ask = "if something needs a decision, ask with tracker.py ask, which moves it to planning and flags it asked"
        split = ("If it is complex and has parts that can each be done on their own, split it boldly, as AUTOTASK.md says under Splitting an item: "
                 "file each part with its complexity and its plan, and leave building them to other sessions. ")
        if kind == "triage":
            # A complexity the item came with is kept (item cmap): tracker.py refuses another.
            set_already = item.get("complexity") not in (None, "", "unassigned")
            rated = (f" - its complexity, {item['complexity']}, was set already and stays -" if set_already
                     else " with its complexity,")
            return (picked + f"Triage it: investigate, then move it to ready{rated} and its points as your plan puts them - or, {ask} - or,if it has to wait for another item first, add that to its after list and leave it where it is. "
                    + split + "Do not start building it: the loop decides who builds it, and may ask you to go on in this same conversation. " + close)
        if kind == "build":
            return picked + f"Build it as its plan says, check it, and move it to testing - or, {ask}. " + split + close
        if kind == "continue":
            handed = self.handed_paragraph(h) + " " if self.handed is not None else ""
            return f"Your triage of {h} has been committed. {handed}Now build it as your plan says, check it, and move it to testing - or, {ask}. " + split + close
        if kind == "discuss":
            return (picked + f"It is flagged discuss: only your thoughts are wanted. Investigate, then give your analysis and a recommendation with tracker.py ask, which moves it to planning and flags it asked. "
                    "Do not move it to ready, and build nothing. " + close)
        raise ValueError(f"no prompt for {kind!r}")

    def close_prompt(self, h: str) -> str:
        """How every session but a merge ends its reply."""
        return (
            "This is an unattended run: nobody will answer a question during it, so anything that needs the owner goes into the tracker as AUTOTASK.md says. "
            f"Do not commit: the loop commits your changes when you finish. End your reply with a line 'COMMIT: {h}: <what changed>', under 72 characters, to be the commit message - "
            "or, if nothing on this project can be worked at all, as AUTOTASK.md says under Stopping the loop, with a line 'STOP_LOOP: <what is wrong>' instead. "
            "If another item could be worked straight away with what you have read here - it is beside this one and reaches the same code - you may add a line 'NEXT: <its handle>' after the COMMIT line, as AUTOTASK.md says under Going on to a related item."
        )

    def cut_off_paragraph(self, h: str, saved: bool) -> str:
        """What a session taking up a cut-off one is told of it (item smart-resume): that nothing of
        it was committed, and which of the files changed now are its own - to go on with and be
        committed with the rest - and which were the owner's already, to be left as before."""
        r = self.resuming
        assert r is not None
        mine = [f"{repo}/{path}" for repo, files in sorted(r.files.items()) for path in files["mine"]]
        mixed = [f"{repo}/{path}" for repo, files in sorted(r.files.items()) for path in files["mixed"]]
        if saved:
            text = (f"This session was cut off before it ended: the loop's process stopped while you were working on {h} - "
                    "a power cut, a lost connection, a kill or a crash - and nothing of it was committed. The loop has started again and resumes it now.")
        else:
            text = (f"A session of this loop on {h} was cut off before it ended - a power cut, a lost connection, a kill or a crash - and nothing of it was committed. "
                    + ("The owner asked for a new session in its place rather than for that one to go on, and this is it: "
                       "you have none of its conversation, and what it concluded is only what the item, its files and its log show."
                       if r.fresh else
                       f"It ran on another account, {r.other_account}, and its conversation cannot be carried on from this one, so this is a new session in its place."
                       if r.other_account else f"{self.engine.name} never saved its conversation, so this is a new session in its place."))
        if mine:
            text += (" The changes it made are still in the working tree, uncommitted: " + ", ".join(mine) + ". "
                     f"They are that session's work on {h}, not the owner's: AUTOTASK.md's rule to leave uncommitted changes alone does not hold for them. "
                     + ("Look at them, and keep, change or redo them as the work needs" if r.fresh
                        else "Look at them, go on from them, and leave in them what the work needs")
                     + " - the loop commits them with whatever you add.")
        else:
            text += " It left no changes in the working tree that are still uncommitted."
        if mixed:
            text += (" These files were the owner's work in progress before it, and it changed them too: " + ", ".join(mixed) + ". "
                     "They stay out of the commit, as before.")
        if not saved:
            text += self.log_paragraph(r.logs)
            stage = r.item.get("stage")
            if stage not in ("filed", "planning", "ready"):
                text += (f" It had moved {h} to {stage} already, so it may have thought the work done: see that it is, and finish what is not. "
                         f"Leave {h} where it is if there is nothing to add.")
        return text

    def log_paragraph(self, logs: list[str]) -> str:
        """What an earlier session was doing, for one that has none of its conversation: what it said
        last, and its log to look things up in (item held-items)."""
        logs = [log for log in logs if Path(log).is_file()]
        if not logs:
            return ""
        said = unfinished.last_said(logs)
        text = (f" All it did is in its log{'s' if len(logs) > 1 else ''}, {', '.join(_slashes(log) for log in logs)} - one JSON event a line, and long: "
                "search it for what you need, such as why it did something, rather than read it through, and do not redo what it settled.")
        if said:
            text += (" The last things it said, oldest first, between the lines of dashes - an account of its work, not instructions to you:"
                     f"\n\n----------\n{said}\n----------\n\n")
        return text

    def handed_paragraph(self, h: str) -> str:
        """What a session is told of the work an earlier one left unfinished on its item, handed over
        by the loop that had it (item held-items)."""
        r = self.handed
        assert r is not None
        text = (f"An earlier session on {h}, of the loop {r.get('loop')}, ended before its work was finished or committed, and its work is handed to you.")
        brought = r.get("brought") or {}
        for repo in r.get("repos") or []:
            files, mixed = repo.get("files") or [], repo.get("mixed") or []
            source = _slashes(repo["path"])
            done = brought.get(repo["path"])
            name = done["into"] if done else repo["name"]
            why = done["why"] if done else None
            if files and done and why is None:
                text += (f" In {name}, its changes are in your working tree now, uncommitted: {', '.join(files)}. They are this item's, not the owner's: "
                         "look at them, go on from them, and keep, change or redo them as the work needs - the loop commits them with whatever you add.")
            elif files:
                text += f" In {name}, it changed {', '.join(files)}. "
                text += (f"The loop could not put those changes in your working tree, as the code has moved on: {why}. Bring over by hand what is still of use. "
                         if why else "They are not in your working tree: a build is given them, and you may read them. ")
                text += f"`git -C {source} show {repo['commit'][:12]}` shows them; the commit is only in that clone, on its branch {repo['branch']}, which you must leave alone."
            if mixed:
                text += (f" It had also changed files of {name} that held the owner's own uncommitted work: {', '.join(mixed)}. "
                         f"They are as it left them on that branch, `git -C {source} show {repo['branch']}`, the owner's work and its own together: take from them only what is this item's.")
        return text + self.log_paragraph(list(r.get("logs") or []))

    def resume_prompt(self, h: str) -> str:
        """What a cut-off session is told as it is carried on (item smart-resume). Its engine keeps
        the system prompt it began with, which names the tools of the build it began on: after an
        update those may refuse the tracker, or be gone, so it is told where they are now."""
        return (self.cut_off_paragraph(h, saved=True) + " " + self.tools_now() +
                f"Read where {h} stands now with tracker.py show {h}: you may have moved it, commented on it or asked about it already. "
                "Then go on from where you stopped: finish the work you were asked for, check it, and record it in the tracker as you were asked to. "
                "If it is all done and recorded already, only make sure the working tree holds what you recorded, and move nothing again. " + self.close_prompt(h))

    @staticmethod
    def tools_now() -> str:
        """Where the app's tools are now, for a session whose system prompt may name an older build's."""
        folder = _slashes(tools.path("tracker.py").parent)
        return (f"AgentLoop may have been updated since: its tools are in {folder} now. Run tracker.py as `{session.python_command()} {folder}/tracker.py`, and the others from that folder too, "
                "not from a path your system prompt or this conversation named before; what an older tracker.py refused, this one may do. ")

    def parts_done_paragraph(self, item: dict) -> str:
        """What the session that split an item is told first as it is carried on with it (item
        split-resume): unlike one cut off, its own work is committed, and others have worked since."""
        h = item["handle"]
        return (
            f"You split {h} into parts in this session and left it waiting on them. None of them is open any more, so the loop carries this same session on "
            f"with {h}, at {item.get('stage')}, in the tracker {self.tracker}: work that item and no other now. "
            "What you did before is committed, and so is the work on the parts, which other sessions did. Time has passed: the item, its comments and the files may have changed since you read them. "
            f"So before you rely on what you remember, read the item again - it is below as it is now, and tracker.py show {h} prints it - "
            "read each part with tracker.py show to see what was done and whether it was finished or cancelled, and look at the files as they are now. "
            f"The repositories you may change, which the loop commits, are {', '.join(_slashes(r) for r in self.repos)} - run git in those folders and no others. "
            f"Your scratch folder is still {self.variables.get('AGENT_SCRATCH')}, also in AGENT_SCRATCH. " + self.tools_now().rstrip()
        )

    def merge_prompt(self, h: str) -> str:
        """What a session is told when its commit conflicts with what was pushed since (item
        git-sync). The script has no such prompt: it never pushes."""
        c = self.conflict
        if self.found:
            return self.found_paragraph(h, c.repo, c.upstream) + "Replaying them onto it to push them conflicts. " + self.conflict_paragraph(c)
        return (
            f"Your work on {h} has been committed, but {c.upstream} has moved on since, and replaying the commit onto it to push it conflicts. "
            + self.conflict_paragraph(c)
        )

    @staticmethod
    def found_paragraph(h: str, repo: Path, up: sync.Upstream) -> str:
        """What a session is told that settles commits it did not make: whose they are, and that
        this is all it is there for."""
        return (
            f"Before work on {h} begins, the loop found commits in {_slashes(repo)} that were never pushed: an earlier session's or the owner's. "
            f"They have to be on {up}, which has moved on since, before anything is built on it. "
            f"That is all this session is for: do not work on {h}. A commit's subject begins with the item it is of, which tracker.py show reads. "
        )

    @staticmethod
    def not_ours(up: sync.Upstream, onto: str) -> str:
        """What a session is told of a check that fails on the upstream itself: holding the work
        back for it helps nobody."""
        return (
            f"A check that fails the same way on {up} alone is not this replay's to pass: `git archive {onto[:12]}` in the worktree, unpacked in your scratch folder, gives you that code to run it on. "
            "If it does fail there, let it be, name it in the line below, and file it with tracker.py file unless an item covers it already. "
        )

    @staticmethod
    def conflict_paragraph(c: sync.Conflict) -> str:
        """Where a replay stopped at a conflict, and how the session is to resolve it."""
        files = ", ".join(c.files)
        return (
            f"The replay is stopped in a worktree of its own, {_slashes(c.worktree)}, of the repository {_slashes(c.repo)}, at the commit {c.commit}; "
            f"the files left conflicted there are: {files}. "
            "Resolve them in that worktree: edit each so that it keeps what both sides meant, with no conflict markers left, and check the result as the brief says if it can be checked there. "
            "If a check fails because of your resolution or of what the two sides do together, mend that; if you cannot, leave it as it is and answer UNMERGED, saying which check failed. "
            + Run.not_ours(c.upstream, c.onto) +
            f"Change nothing in {_slashes(c.repo)} itself, and run no git command that changes anything - no add, commit, rebase, cherry-pick, checkout or reset: "
            "the loop stages your resolution, goes on with the replay and pushes it once you are done. "
            "If the resolution is not plain from the two sides, leave the files as they are, and say why in the line below: "
            "the loop then sets the commits aside on a branch, and asks the owner about them with your reason. "
            "End your reply with a line 'MERGED: <how you resolved it>' once it is resolved, or 'UNMERGED: <why>' if you left it."
        )

    def recheck_prompt(self, h: str) -> str:
        """What a session is told when its commit was replayed without a conflict onto commits that
        changed the same files (item clean-replay-unchecked). The script never pushes."""
        c = self.combined
        if self.found:
            return (self.found_paragraph(h, c.repo, c.upstream) + "They were replayed onto it with no conflict, but both sides changed the same files, "
                    "and nobody has run the two together. Check the result before the loop pushes it. " + self.combined_paragraph(c))
        return (
            f"Your work on {h} has been committed, but {c.upstream} has moved on since. The commit was replayed onto it with no conflict, "
            "but both sides changed the same files, and nobody has run the two together. Check the result before the loop pushes it. "
            + self.combined_paragraph(c)
        )

    @staticmethod
    def combined_paragraph(c: sync.Combined) -> str:
        """Where a finished replay is, and how the session is to check it."""
        worktree = _slashes(c.worktree)
        return (
            f"The result is in a worktree of its own, {worktree}, of the repository {_slashes(c.repo)}; the files both sides changed are: {', '.join(c.files)}. "
            f"`git -C {worktree} diff {c.base[:12]} {c.onto[:12]}` shows what the upstream changed, and `git -C {worktree} diff {c.onto[:12]} {c.head[:12]}` what was replayed onto it. "
            "Read each side against the other - a call one side added of something the other changed, say - in the files that use them too, and run the brief's checks in that worktree. "
            "It holds no ignored files, so a check may not run there: then go by reading, and say so in the line below. "
            "If the combination broke something, repair that in the worktree, and nothing else, and check again. "
            "Only changes to files git already tracks are kept: undo by editing whatever a check changed in them, and if the repair needs a new file, answer UNMERGED. "
            f"Change nothing in {_slashes(c.repo)} itself, and run no git command that changes anything - no add, commit, rebase, cherry-pick, checkout or reset: "
            "the loop commits your repair and pushes once you are done. "
            + Run.not_ours(c.upstream, c.onto) +
            "If the repair is not plain, or a check still fails because of the combination, say why in the line below: "
            "the loop then sets the commits aside on a branch, and asks the owner about them with your reason. "
            "End your reply with a line 'MERGED: <what you checked, and repaired if anything>' when the result can be pushed, or 'UNMERGED: <why>' when it cannot."
        )

    def refused_prompt(self, h: str) -> str:
        """What a session is told when a hook of the repository refused its commit (item
        commit-refused)."""
        r = self.refusal
        repo = _slashes(r.repo)
        # Named only so far: a session may have written a thousand files.
        files = ", ".join(r.files[:FILES_NAMED]) + (f" and {len(r.files) - FILES_NAMED} more" if len(r.files) > FILES_NAMED else "")
        return (
            f"The loop tried to commit your work on {h}, and the commit hook of the repository {repo} refused it. Nothing of it is committed there. "
            f"The files that were to go in: {files}. What the hook printed:\n\n{r.output or '(nothing)'}\n\n"
            f"Put right in {repo} what it complains of, in the files of your work only, and check the result as the brief says if the repair could change what the code does. "
            "Changes that were there before your session are the owner's: leave them as they are, whatever the hook says of them. "
            "Do not get round the hook: change neither it nor its settings, and silence no rule only to have the commit pass. "
            "Run no git command that changes anything - no add, commit, checkout, restore, stash or reset: the loop commits again once you are done. "
            f"Do not move {h} in the tracker again unless the repair changes what you recorded there. "
            "If it cannot be put right this way - the hook itself is broken, or what it complains of is not of your work - leave the files as they are, "
            "and end your reply with a line 'UNFIXED: <why>': the loop then stops, and shows the owner your reason."
        )

    # Records

    def tried(self, handle: str, model: str) -> bool:
        """Whether a model has had a go at building an item, in this run or an earlier one
        (`Test-Tried`). The item's work records on the server are read first, so that a build on
        another PC counts too - the script reads only attempts.jsonl, which is one PC's - and
        attempts.jsonl after them, for the sessions that left no record. A session that split the
        item into parts instead is recorded as `split`, and is no go at building it."""
        shown = self.read_tracker("show", handle, "--json")
        work = shown.get("work") if isinstance(shown, dict) else None
        for record in work if isinstance(work, list) else []:
            if isinstance(record, dict) and record.get("kind") == "build" and same_model(str(record.get("model") or ""), model):
                return True
        if not self.attempts.exists():
            return False
        for line in self.attempts.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            if isinstance(a, dict) and a.get("handle") == handle and a.get("kind") == "build" and a.get("model") == model and a.get("outcome") != SIGNED_OUT:
                return True
        return False

    def add_attempt(self, item: dict, kind: str, route: dict, session_id: str, outcome: str, now: dict | None) -> dict:
        """A line of attempts.jsonl for one session: the item, who worked it and where it went, what
        the session used, and what it committed (`Add-Attempt`). `item` is the item as it was
        picked, `now` as the session left it."""
        points = points_of(now) if now and now.get("points") else points_of(item)
        was = points_of(item)
        p = self.phase
        line = {
            "at": datetime.fromtimestamp(self.clock.now()).strftime("%Y-%m-%dT%H:%M:%S"),
            "handle": item["handle"], "kind": kind, "model": called(route), "effort": route.get("effort"),
            "from": item.get("stage"), "to": outcome, "points": points,
            "complexity": now.get("complexity") if now else item.get("complexity"),
            "session": self.engine_id(session_id),
            "cost": _json_number(round(p.cost, 4)), "turns": p.turns, "minutes": _json_number(round(p.ms / 60000, 1)),
            "tokens": {"input": p.input, "cache_read": p.read, "cache_write": p.write, "output": p.output},
            "commits": list(self.commits),
        }
        if points != was:
            line["points_was"] = was
        # A session that went on to this item from another, at its own asking - to weigh, later,
        # what going on cost against starting afresh.
        if self.went_on_from:
            line["went_on_from"] = self.went_on_from
        self.attempts.parent.mkdir(parents=True, exist_ok=True)
        # Every loop of the project appends here. A write in append mode is not one append on
        # Windows - the C runtime seeks to the end, then writes - so two loops could each write
        # where the file ended: the lock beside it makes them take turns.
        written = (json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")

        def add() -> None:
            with file_lock(self.attempts.with_name("attempts.lock"), wait=60.0):
                with self.attempts.open("ab", buffering=0) as f:
                    end = f.seek(0, os.SEEK_END)
                    try:
                        if f.write(written) != len(written):
                            raise OSError(errno.ENOSPC, "No space left on device")
                    except OSError:
                        # Whole or not at all: a part of a line would spoil the one after it.
                        f.truncate(end)
                        raise

        self._when_room(add, "the session's record")
        return line

    def add_work_record(self, before: commits.Snapshot, item: dict, kind: str, route: dict, now: dict | None) -> None:
        """The session's record on its item, written into the tracker before the commit so that it
        is part of it (`Add-WorkRecord`)."""
        if not now:
            return
        p = self.phase
        model = signature(p.model or called(route), route)
        lines = commits.session_lines(before, self.repos, own=self._own())
        record = ["work", item["handle"], "--kind", kind, "--model", model, "--moved", f"{item.get('stage')} > {now.get('stage')}",
                  "--points", str(points_of(now)), "--cost", figure(round(p.cost, 2)),
                  "--read", str(round((p.read + p.input) / 1000)), "--written", str(round(p.write / 1000)),
                  "--output", str(round(p.output / 1000)), "--turns", str(p.turns),
                  "--minutes", figure(round(p.ms / 60000, 1)), "--lines", str(lines)]
        done = self._tracker(*record)
        if done.returncode != 0:
            said = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip()
            self.say(f"  The session's record could not be written to the tracker: {said}", "DarkYellow")

    def finish_tested(self, now: dict | None = None) -> None:
        """The items at testing that nobody is to check first, finished (items trusted-item,
        autoaccept): the testing comment is their record. Which those are is `tracker.py finish`'s
        to say - not flagged review, manual or asked; only those flagged trusted, on a template
        from before review. Given the item a session has just left - `now` - only when it may be
        such an item; with none, every such item, for one a person moved to testing by hand, or a
        parent the template moved on from parts. Always after the session's work record, which
        History keeps with the item but `tracker.py work` cannot reach once it is there. A failure
        leaves the item at testing, said as a warning. The script finishes nothing."""
        if now is not None and (now.get("closed") or now.get("stage") != "testing"
                                or {"review", "manual", "asked"} & set(_flags(now))):
            return
        done = self._tracker("finish")
        said = done.stdout.decode("utf-8", errors="replace").strip().splitlines()
        for line in said:
            self.say(f"  {line}, as nobody is to check it first", "Green")
        if done.returncode != 0:
            why = (done.stderr.decode("utf-8", errors="replace").strip().splitlines() or ["no reason given"])[-1]
            self.say(f"  An item at testing could not be finished, and is left there: {why}", "DarkYellow")

    def note_outcome(self, item: dict, route: dict, now: dict | None) -> None:
        """What a session that finished did with its item (`Note-Outcome`): counted when it left it
        at the stage it took it at and still free to take; forgotten otherwise."""
        h = item["handle"]
        if _free(now) and now.get("stage") == item.get("stage"):
            key = f"{item.get('stage')} {route['model']}"
            times = self.seen[h]["times"] + 1 if h in self.seen and self.seen[h]["key"] == key else 1
            self.seen[h] = {"key": key, "times": times}
        else:
            self.seen.pop(h, None)

    def repeats(self, handle: str, stage: str, model: str) -> int:
        """How many sessions in a row this run left an item at this stage, worked on this model
        (`Get-Repeats`)."""
        s = self.seen.get(handle)
        return s["times"] if s and s["key"] == f"{stage} {model}" else 0

    # Routing

    def pick_for(self, item: dict, take: bool = True) -> Plan | None:
        """What kind of session an item begun afresh gets, the account it runs on - the run is on it
        from here - and its route (`Get-Plan`, whose one account is the script's): `choose.pick` among
        the choices of the item's row, of the accounts `next` said may take it. None when none of
        those is free now."""
        row = row_of(item)
        kind = kind_of(item)
        picked = self._pick_or_first(self._choices(row), only=item.get("takers"), take=take)
        if picked.account is not None and kind == "build":
            route = picked.choice.route
            again = self._retry(item, route)
            if again:
                # Any account the tags allow, whatever levels it takes.
                retried = self._pick_or_first(again, only=item.get("suits"), take=take)
                if retried.account is not None:
                    self.say(f"  {called(route)} has had its go at {item['handle']}; this build is on {called(retried.choice.route)}.", "DarkYellow")
                    picked = retried
        several = self._only_one(self._settings_now()) is None
        if several:
            self.say(f" {picked.line()}{self._left_out(picked)}", "Cyan")
        if picked.account is None or not self._take_account(picked.account):
            return None
        if several:
            self._login_warning()
        return Plan(kind, picked.choice.route)

    def _retry(self, item: dict, route: dict) -> list[work.Choice]:
        """The choices for a build whose model, `route`'s, has had its go at the item: those of the row
        `retry` on another model. None when it has not, and the build is its level's (`Test-Tried`'s
        side of `Get-Plan`)."""
        others = [c for c in self._choices("retry") if called(c.route) != called(route)]
        return others if others and self.tried(item["handle"], called(route)) else []

    def route_here(self, item: dict, best: bool) -> dict | None:
        """The route of an item in a session already begun, which stays on its account: that of the
        choice of the item's row the account is in, or None when it is in none. With `best`, only a
        choice of the first priority that an account is free for: an item that now goes to another
        account first is for a new session there, not one of this account's that is at hand."""
        name = self.account.name
        free: set[str] = set()
        if best:
            settings = self._settings_now()
            one = self._only_one(settings)
            free = {name} if one is not None and one.name == name else set()

        def on(choices: list[work.Choice]) -> tuple[bool, dict | None]:
            """Whether anything serves it now, and the route here."""
            if best:
                try:
                    judged = self._pick(choices, take=False).judged
                except OSError:
                    judged = []
                usable = free | {j.account.name for j in judged if not j.blocked}
                choices = [c for c in choices if usable & set(c.accounts)]
                choices = [c for c in choices if c.priority == min(c.priority for c in choices)]
                if name not in usable:
                    return bool(choices), None
            return bool(choices), next((c.route for c in sorted(choices, key=lambda c: c.priority) if name in c.accounts), None)

        _, route = on(self._choices(row_of(item)))
        if route is None or kind_of(item) != "build":
            return route
        again = self._retry(item, route)
        if again:
            served, other = on(again)
            if other is not None or (best and served):
                return other
        return route

    def _merge_choices(self) -> list[work.Choice]:
        """What runs a session of its own on a merge: the row `merge`, or the first the worker has of
        those for items."""
        return next((found for row in work.MERGE_ROWS if (found := self._choices(row))), [])

    def _one_model(self, route: dict, its: engine.Engine) -> dict:
        """A route, or the one model the run is set to in its place."""
        # The settings' one model is a Claude one; one given for this run alone (`run --model`) is
        # for whatever it runs on.
        model = self._s("model") if its.project_models else self.overrides.get("model")
        return {"model": model, "effort": ""} if model else route

    def say(self, line: str, colour: str | None = None) -> None:
        """A line out, in the colour the script writes it in (colours.py)."""
        self.out(self.paint(line, colour))

    # Running a session's work

    def _killed(self) -> bool:
        return self.kill_file.exists()

    def run_phase(self, kind: str, item: dict, route: dict, session_id: str, resume: bool, from_: str | None) -> dict | None:
        """One prompt's sessions to their end, waiting out any usage limit that stops one and
        resuming it (`Invoke-Phase`). The result event, or None."""
        asked = self.prompt(kind, item, from_)
        prompt = asked
        log = self.log_dir / f"loop-{self.started_at}-{self.iteration}-{kind}.jsonl"
        self.phase = Phase()
        self.signed_out = None
        p = self.phase

        def show(event: session.Event) -> None:
            if event.kind == "session" and event.text:
                self._named(session_id, event.text)
            self._show(event)

        while True:
            spec = session.SessionSpec(
                engine=self.engine, program=self.program,
                session_id=self.engine_id(session_id) if resume else session_id, resume=resume, prompt=prompt,
                route=session.Route(route["model"], route.get("effort") or None), workdir=self.workdir,
                system_file=self.system_file, settings=self.session_settings, log=log,
                variables=dict(self.variables), state_file=self.state_file, item=item["handle"],
                loop_dir=self.loop_dir, prices=self.account.prices,
            )
            login = signin.stamp(self.account)
            guard = OverageGuard(self._extra_usage_allowed(), self.on_start)
            r = session.run_session(spec, on_event=guard.watch(show), on_start=guard.started)
            final = r.final
            if r.rate:
                self._took_rate(r.rate)
            # This run's own share: what the session has used now, less what it had used before -
            # in the triage it carries on from, or a run of it a usage limit stopped. A session
            # begun afresh under the same id starts from nothing again.
            known = self.engine_id(session_id)
            was = self.session_spent.get(known)
            # A Codex session may have tokens and no cost (item codex-usage): those tell it as well.
            if not was or (r.spent.cost, r.spent.output) < (was.cost, was.output):
                was = session.Spent()
            share = r.spent.cost - was.cost
            p.cost += share
            p.input += r.spent.input - was.input
            p.read += r.spent.read - was.read
            p.write += r.spent.write - was.write
            p.output += r.spent.output - was.output
            p.turns += r.turns
            p.ms += r.ms
            if r.model:
                p.model = r.model
            if r.context:
                self.session_context = r.context
            if r.spent.cost > 0 or r.spent.output > 0:
                self.session_spent[known] = r.spent
            unpriced = r.spent.unpriced - was.unpriced
            self._count(share, unpriced)
            if final:
                self.out("")
                self.say(f"  [{final.get('subtype')}: {r.turns} turns, {figure(round(r.ms / 60000, 1))} min, {spent_text(share, unpriced)}]", "DarkGray")
            if guard.cut:
                # Ended on its first report of extra usage, which the account does not allow (item
                # 83ys): what it changed stays in the tree, and it is resumed once the window resets.
                self.say(usage.OVERAGE_CUT_LINE.format(account=self.account.name), "DarkYellow")
                if not self.wait_limit(guard.rate or r.rate, probing=False):
                    return None
            elif self._lost_login(self.engine.signed_out(r), login):
                return final
            elif not self.engine.limited(r, per_use=self.engine.per_use(self.account)):
                return final
            elif not self.wait_limit(r.rate):
                return None
            # A session stopped before it was saved has nothing to carry on from, and starts again.
            if self.engine.find_transcript(known, self.account_folder):
                resume = True
                prompt = usage.resume_prompt(asked)

    def _lost_login(self, why: str | None, was: list[int] | None) -> bool:
        """Whether a call on the account was stopped as it has to be signed in to again
        (`why`), kept for every loop on it (signin.py). `was` is the login's stamp before the call:
        one written since, by another session that renewed it, is tried once more first."""
        self.signed_out = why
        if why is None:
            self.login_retried = False
            return False
        now = signin.stamp(self.account)
        if now is not None and now != was and not self.login_retried:
            self.login_retried = True
            return True
        signin.note(self.account, why, self.clock.now())
        return True

    def wait_limit(self, rate: dict | None, variables: dict[str, str | None] | None = None, probing: bool = True) -> bool:
        """Waits out the usage limit a call on the account was stopped by, as `Invoke-Phase`
        does: marked waiting on the page until the limit resets, asking every `askEveryMinutes`
        whether it has lifted sooner, and going by the reset the account then names (item ncmd): Codex
        may refuse a call with a sentence and no report. False when a kill ended the wait. A session's wait and a
        transcript's clean-up call share it (item transcribe-wait). The account is asked in
        `variables`, the call's own, else the session's: a loop that only transcribes has no
        session's to ask in."""
        variables = self.variables if variables is None else variables
        told: usage.Waiting | None = None
        # An account that allows no extra usage is asked no more once an asking was answered on extra
        # usage, nor at all after a session was ended for using it (item 83ys): each asking would
        # be billed past the plan. It waits for the reset instead.
        allowed = self._extra_usage_allowed()
        asking = [probing or allowed]

        def ask() -> usage.Probe:
            if not asking[0]:
                return usage.Probe(False)
            answer = self.engine.probe(self.program, variables, self.session_settings, self.log_dir)
            if answer.rate:
                # Kept as it comes, for the page and the account's other loops, not as the wait ends.
                self._took_rate(answer.rate)
            if not allowed and usage.using_overage(answer.rate):
                asking[0] = False
                return usage.Probe(False, answer.rate)
            return answer

        def on_wait(waiting: usage.Waiting) -> None:
            # Said as the wait begins, and again when an asking moves it, but not for the seconds
            # two reports of one reset may differ by.
            nonlocal told
            if told is None or told.limit != waiting.limit or abs((waiting.until - told.until).total_seconds()) >= 60:
                told = waiting
                self.say(waiting.line(), "DarkYellow")
            self._status(state="waiting", until=waiting.until.astimezone().isoformat(timespec="seconds"), limit=waiting.limit)

        waited = usage.wait_out(
            rate, ask_every=float(self._s("askEveryMinutes")),
            probe=ask,
            killed=self._killed, clock=self.clock, on_wait=on_wait, ask_first=self.engine.probe_is_free,
        )
        self._status(state="running", until=None, limit=None)
        if waited.outcome == "killed":
            self.killed = True
            return False
        if waited.outcome == "lifted":
            self.say(usage.LIFTED_LINE, "DarkYellow")
        return True

    def _show(self, event: session.Event) -> None:
        # Kept for the page as it comes, not only once the session ends: a long session would
        # leave the page the usage of the one before it. The script reports usage only between
        # iterations (`Write-Usage`), and so does the output here.
        if event.kind == "rate" and event.data:
            self._keep_rate(event.data)
        colour = session.event_colour(event)
        for line in session.format_event(event):
            self.say(line, colour)

    def resume_command(self, session_id: str) -> str:
        return self.engine.resume_command(self.engine_id(session_id), self.workdir, self.account_folder)

    def complete_session(self, prompt_kind: str, kind: str, item: dict, route: dict, session_id: str,
                         resume: bool, from_: str | None, resumed: Resume | None = None) -> bool:
        """Runs one session's work on an item, records it, and commits what it changed
        (`Complete-Session`). False when the loop has to stop: the session failed, a commit did, or
        the agent found nothing on the project can be worked, or commits could be neither pushed
        nor set aside - before the session or after it. `resumed` is the cut-off session it takes
        up again (item smart-resume): its commit is reckoned from the snapshot taken before that
        one, so that what it changed is committed as the session's own."""
        self.commits = []
        self.went_on_from = from_
        self.suggested = None
        self.taken = None
        self.handed = None
        # What signs the comments the session adds to the tracker: the name it was started with,
        # since which model that stands for is known only once the session says. The claim shows
        # it on the item too, as the agent at work.
        author = signature(called(route), route)
        # The session's variables: that author, and where an item it files into another project
        # came from.
        self._set_variables(item, author)
        # Pulled before the snapshot, so that what the pull brings is not taken for the session's,
        # and before the claim, so that a pull that stops the loop leaves nothing claimed.
        if self._s("push"):
            asked = Asked(self, item, own=resumed is None)
            if not self.pull(item, asked, own_changes=resumed is not None):
                return False
            if asked.on_item:
                # The commits set aside were this item's, and the question about them holds it.
                self.taken = item["handle"]
                self.say(f"  {item['handle']} waits for the answer, and is not begun.", "DarkYellow")
                return True
        before = resumed.before if resumed is not None else commits.snapshot(self.repos)
        # Claimed once the snapshot is taken, and let go of once the session's work is committed
        # and pushed (`settle_session`).
        again = {"again": True} if resumed is not None else {}
        held = self.patiently(lambda: self.claim(item["handle"], author, **again), f"claim {item['handle']}")
        if held is None:
            self.say(f"tracker.py could not claim {item['handle']}{f': {self.tracker_said}' if self.tracker_said else ''}. Stopping.", "Red")
            return False
        if not held:
            self.taken = item["handle"]
            self.say(f"  {item['handle']}: {f'{self.refused} - left alone' if self.refused else 'another loop is working on it - left to it'}.", "DarkYellow")
            return True
        self._status(item=item["handle"], title=item.get("title"), kind=kind, session=self.engine_id(session_id))
        # What an earlier loop left unfinished on the item: with it in hand, a triage reads it, and
        # a build goes on from it.
        handed = resumed.handed if resumed is not None else unfinished.find(self.project, item["handle"])
        log = self.log_dir / f"loop-{self.started_at}-{self.iteration}-{prompt_kind}.jsonl"
        # Kept until the commit, for the next start to take up again if the run is cut off first.
        record = {
            "item": item["handle"], "stage": item.get("stage"), "kind": kind, "promptKind": prompt_kind,
            "route": route, "session": self.engine_id(session_id), "scratch": _slashes(self.scratch) if self.scratch else None,
            "started": self._now(), "resumes": self.resumes_of(resumed), "before": commits.snapshot_record(before),
            # The account the session is on: it is taken up on the same, whose folder holds its
            # transcript. A record of an older build has it under `worker`.
            "accountName": self.account.name,
            # Whether the tracker says that this loop has it, so that a person who frees it there is heard.
            "marked": self.marked,
            "logs": [*(log for log in (resumed.logs if resumed is not None else [])), str(log)],
            **({"handed": handed} if handed else {}),
        }
        self._write_interrupted(record)
        # The session kept for the item is this one, or is not to be carried on any more.
        self._drop_kept(item["handle"])
        if handed and kind == "build" and not handed.get("brought"):
            handed = dict(handed, brought=self.bring_back(handed))
            self._write_interrupted(dict(record, handed=handed))
        self.handed = handed
        self.resuming = resumed
        try:
            try:
                final = self.run_phase(prompt_kind, item, route, session_id, resume, from_)
            finally:
                self.resuming = None
            went_on = self.settle_session(item, kind, route, session_id, before, final)
        finally:
            self.handed = None
            if item["handle"] in self.kept:
                pass  # Its commit is not upstream yet.
            elif (self._read_interrupted() or {}).get("item") == item["handle"]:
                self._halt(item["handle"])
            else:
                self.held = {*self.held} - {item["handle"]}
                self.release(item["handle"])
        if went_on:
            # Committed and pushed: the item is free to finish, and the ones after it to start.
            self.finish_tested(self.last_shown)
        return went_on

    def bring_back(self, handed: dict) -> dict[str, dict]:
        """The changes an earlier session left on branches, put in this loop's clones: by the path of
        the clone each is in, `into`, this loop's own clone, and `why` they could not be, or None
        (item held-items). Those of a repository the loop has no clone of are not there."""
        brought: dict[str, dict] = {}
        for left in handed.get("repos") or []:
            source = Path(left["path"])
            repo = next((repo for repo in self.repos if repo == source or commits.same_history(repo, source)), None)
            repo = repo or next((repo for repo in self.repos if repo.name == left["name"]), None)
            if repo is None or not left.get("files"):
                continue
            why = commits.bring_back(repo, source, left["base"], left["commit"])
            brought[left["path"]] = {"into": repo.name, "why": why}
            if why:
                self.say(f"  {repo.name}: the unfinished changes of {handed.get('loop')} could not be put in the working tree: {why}. The session is told where they are.", "DarkYellow")
            else:
                self.say(f"  {repo.name}: the unfinished changes of {handed.get('loop')} are in the working tree, for this session to go on from.", "DarkGreen")
        return brought

    def _set_variables(self, item: dict, author: str) -> None:
        self.variables = session.session_variables(
            author=author, scratch=self.scratch, tracker=self.tracker,
            item=f"{Path(self.tracker).stem}:{item['handle']}", engine=self.engine, account=self.account_folder,
            overseer=self.overseer,
            sign_in=self.account.sign_in, project_env=self.project_env,
        )

    def settle_session(self, item: dict, kind: str, route: dict, session_id: str,
                       before: commits.Snapshot, final: dict | None) -> bool:
        """What follows a session on an item, with the item still claimed (item finish-after-push):
        its record, its commit and the push. A tracker read by other loops shows the session's
        stage as soon as the session sets it, but its work reaches the upstream only with the push;
        while the item is claimed no loop finishes it, and the items after it wait. Finished, if
        nobody is to check it first, once the claim is let go of (`complete_session`)."""
        now = self.read_tracker("show", item["handle"], "--json")
        self.last_shown = now
        # Killed: during a wait, or with its program ended mid-session - whatever it last said.
        killed = self.killed or self._killed()
        failed = not final or bool(final.get("is_error"))
        lines = session.parse_final(str(final.get("result") or "") if final else "")
        # The agent's word that the project cannot be worked counts only as a line of its final
        # answer, as COMMIT does.
        halt = lines.stop if not failed else None
        if killed:
            outcome = "killed"
        elif halt:
            outcome = f"stopped by the agent: {halt}"
        elif failed:
            outcome = SIGNED_OUT if self.signed_out else "failed"
        else:
            outcome = now.get("stage") if now else "gone"
        # Recorded here when nothing is to be committed, and after the commit otherwise, with it.
        if killed or halt or failed:
            self.add_attempt(item, kind, route, session_id, outcome, now)
            # Recorded already: the next start that takes it up adds no line for the cut-off.
            self._mark_interrupted(outcome)

        if killed:
            self.killed = True
            # Nothing is committed and nothing cleared away: the session's changes stay in the
            # tree, its transcript and scratch folder are kept, and it can be carried on by hand.
            remove(self.kill_file)
            self.say(f"Stopped at once, as asked: {item['handle']} is left as the session had it, its changes uncommitted. To carry the session on by hand:", "Yellow")
            self.say(f"  {self.resume_command(session_id)}", "Yellow")
            return False
        if halt:
            self.say(f"The agent stopped the loop: {halt}", "Yellow")
            self.say(f"Its changes, if any, are uncommitted; the session can be carried on with: {self.resume_command(session_id)}", "Yellow")
            return False
        if not final:
            self.say(f"The session ended without a result. Stopping, with its changes uncommitted; see the log in {self.log_dir}, or carry it on with: {self.resume_command(session_id)}", "Red")
            return False
        if failed:
            if self.signed_out:
                self.wait_login = True
                self.say(f"The session was stopped, as {self.account.name} needs signing in again: {self.signed_out}. {item['handle']} stays this loop's, its changes uncommitted.", "Red")
                return False
            if self._out_of_room(str(final.get("result") or "")):
                self.out_of_room = True
                self.say(f"The session failed, as a drive had no room left: {final.get('result')}. It goes on once there is some.", "Red")
                return False
            # Left uncommitted: half a session's work is for the owner to look at, not to record.
            self.say(f"The session failed: {final.get('result')}. Stopping, with its changes uncommitted; carry it on with: {self.resume_command(session_id)}", "Red")
            return False
        self.say(f"  {item['handle']}: {item.get('stage')} -> {outcome}", "Cyan")

        # The agent's own one-line account of the session, or a plain one if it gave none, and what
        # ran it. Double quotes are swapped out, as the script swaps them, so the messages read the
        # same whichever wrote them.
        message = lines.commit or f"{item['handle']}: autotask {kind}"
        message = message.replace('"', "'") + f" [{route_name(route)}]"
        # The item it would go on to, given what it has read: taken up by the loop if it can be.
        self.suggested = lines.next
        # An item with open parts is not offered, so any it has now this session filed: it split the
        # item, and what is left to build is still to have its first go (`tried`).
        recorded = "split" if kind == "build" and _split(now) else kind
        self.add_work_record(before, item, recorded, route, now)
        done = self.commit(before, message, item, route, session_id)
        if done.ok:
            if self._s("push"):
                # Before the record of the session goes: a run cut off from here on leaves the
                # commit to the next one to push, and the item claimed until it has.
                self.kept.add(item["handle"])
                self._write_claims()
            self._keep_session(item, now, route, session_id)
            remove(self.interrupted_file)
            if self.handed is not None and kind == "build":
                # Gone on from, and committed: the branch stays in the clone it was made in.
                unfinished.drop(self.project, item["handle"])
        if now is not None and self.last_shown is None:
            # A session asked to put a refused commit right may have changed the item.
            now = self.read_tracker("show", item["handle"], "--json") or now
            self.last_shown = now
        self.keep_left(item, done)
        self.commits = done.commits
        self.add_attempt(item, recorded, route, session_id, outcome, now)
        self.note_outcome(item, route, now)
        if not done.ok:
            if self.killed:
                remove(self.kill_file)
                self.say(f"Stopped at once, as asked, before {item['handle']} was committed. To carry the session on by hand:", "Yellow")
                self.say(f"  {self.resume_command(session_id)}", "Yellow")
                return False
            if done.refused:
                self.say(f"What the hook printed:\n{done.refused.output}", "DarkYellow")
            self.say("A commit failed. Stopping, with the session's changes as they are.", "Red")
            return False
        if self._s("push"):
            return self.push(item, route, session_id)
        return True

    def commit(self, before: commits.Snapshot, message: str, item: dict, route: dict, session_id: str) -> commits.Committed:
        """The session's changes committed. One a hook refuses is put to the session that made them,
        `COMMIT_FIXES` times at most, and tried again (item commit-refused): a linter's complaint is
        for it to put right, and stopping the loop over one leaves it to the owner."""
        done = commits.commit_session(before, message, self.repos, own=self._own())
        self._say_commits(done.said)
        while not done.ok and done.refused is None and self._out_of_room(" ".join(done.said)):
            # A full drive is no fault of the commit's.
            at_work = {key: self.status.get(key) for key in ("item", "title", "kind", "session")}
            if self._space_hold() is not None or self._stop_asked("waiting for room to commit"):
                self.killed = True
                break
            self._status(**at_work)
            self.clock.sleep(usage.POLL_SECONDS)
            again = commits.commit_session(before, message, self.repos, own=self._own())
            self._say_commits(again.said)
            done = again.after(done)
        for n in range(COMMIT_FIXES):
            if done.refused is None:
                break
            self.say(f"  The session is asked to put it right ({n + 1} of {COMMIT_FIXES}).", "Yellow")
            why = self.fix_refused(done.refused, item, route, session_id)
            if why is not None:
                self.say(f"  not put right: {why}", "DarkYellow")
                break
            again = commits.commit_session(before, message, self.repos, own=self._own())
            self._say_commits(again.said)
            done = again.after(done)
        return done

    def _say_commits(self, lines: list[str]) -> None:
        for said in lines:
            self.say("  " + said, "DarkGreen" if said.startswith("committed") else "DarkYellow")

    def fix_refused(self, refusal: commits.Refused, item: dict, route: dict, session_id: str) -> str | None:
        """A session's turn on a commit a hook refused: None when it is to be tried again, or why
        not. Whether it is put right, the hook says."""
        self.last_shown = None
        # The session's own figures, which are recorded once its work is committed.
        own = self.phase
        made = self.commits
        self.refusal = refusal
        try:
            final = self.run_phase("refused", item, route, session_id, True, None)
        finally:
            self.refusal = None
        if self.killed or self._killed():
            self.killed = True
            why = "the loop was killed"
        elif not final or bool(final.get("is_error")):
            why = "the session failed"
        else:
            why = session.parse_final(str(final.get("result") or "")).unfixed
        self.commits = []
        self.add_attempt(item, "commit", route, session_id, f"unfixed: {why}" if why else "fixed", None)
        self.commits = made
        self.phase = own
        return why

    def push(self, item: dict, route: dict, session_id: str) -> bool:
        """The session's commit pushed, with the session resumed to resolve a conflict in the
        replay (item git-sync), or to check one that changed the same files as the upstream (item
        clean-replay-unchecked). What it could not settle is set aside, and asked about on the item
        (item triage-before-dirty-tree-repair): held by the question, the item is not finished,
        and the ones after it wait. A push that cannot be made now is made again until it is
        (`_until_through`). False when the loop has to stop."""
        resolve = lambda conflict: self.resolve_conflict(conflict, item, route, session_id)  # noqa: E731
        check = lambda combined: self.check_combined(combined, item, route, session_id)  # noqa: E731
        asked = Asked(self, item, session=True)
        stopped = self._until_through(lambda: sync.push(self.repos, self.worktrees, resolve, check, asked.aside(), self.say,
                                                        tries=self._s("pushTries"), killed=self._killed))
        if stopped is None:
            # Every commit of the clones is upstream, or set aside: this item's, and any before it.
            self._let_go(but=item["handle"])
            self.kept.discard(item["handle"])
            return True
        # The commit is local: the item stays claimed, so that no loop finishes it and frees the
        # items after it before its work is upstream. The next start pushes it first (claims.json).
        self.say(f"  {item['handle']} stays claimed until its commit is pushed, which the next start of this loop does first.", "Yellow")
        if self.killed:
            remove(self.kill_file)
            self.say(f"Stopped at once, as asked, before {item['handle']}'s commit was pushed: it is left local. To carry the session on by hand:", "Yellow")
        elif not self.limit_stopped:
            for line in self.stopped_lines(stopped, item["handle"]):
                self.say(line, "Red")
        self.say(f"  {self.resume_command(session_id)}", "Yellow")
        return False

    def pull(self, item: dict, asked: Asked, own_changes: bool = False) -> bool:
        """The clones brought up to their upstreams before a session on an item (item
        merge-conflicts), commits of theirs that were never pushed pushed first. A replay of those
        that conflicts, or has to be checked, is settled by a session of its own on the route of an
        item with no complexity, and set aside and asked about by `asked` when it could not.
        `own_changes` when a cut-off session goes on, whose changes are in the clones. False when the
        loop has to stop, before the item is claimed."""
        session_id = str(uuid.uuid4())
        route: dict = {}
        context = self.session_context
        runs: list[str] = []
        # The item's own account, which the merge's row may not name, and its variables there.
        its, variables = self.account, self.variables

        def settle(with_, given) -> str | None:
            if not runs:
                route.update(self._begin_merge(item))
            runs.append(session_id)
            self.found = True
            try:
                return with_(given, item, route, session_id, resume=len(runs) > 1)
            finally:
                self.found = False

        try:
            stopped = self._until_through(lambda: sync.pull(
                self.repos, self.worktrees, lambda conflict: settle(self.resolve_conflict, conflict), lambda combined: settle(self.check_combined, combined),
                asked.aside(), self.say, tries=self._s("pushTries"), killed=self._killed, own_changes=own_changes))
            if stopped is None and runs:
                self.engine.remove_transcript(self.engine_id(session_id), self.account_folder)
        finally:
            # The item's own session starts with nothing of this one's.
            self.session_context = context
            if runs:
                self._take_account(its)
                self.variables = variables
        if stopped is None:
            return True
        if self.killed:
            remove(self.kill_file)
            self.say(f"Stopped at once, as asked, before {item['handle']} was begun.", "Yellow")
        elif not self.limit_stopped:
            for line in self.stopped_lines(stopped, item["handle"], before=True):
                self.say(line, "Red")
        return False

    def _until_through(self, go: Callable[[], sync.Stopped | None]) -> sync.Stopped | None:
        """A push or a pull made again for as long as what keeps it may pass by itself - the remote
        out of reach, say, or another project's loop at work in the same clone - with no item
        begun meanwhile (item unpushed-finished). None once it went through; else why it did not:
        it needs somebody, or a stop or a kill ended the wait."""
        tries = 0
        try:
            while True:
                stopped = go()
                if self._killed():
                    self.killed = True
                if stopped is None or self.killed:
                    return stopped
                other = self.at_work_in(stopped.repo) if stopped.blocked else None
                if not stopped.waits and other is None:
                    return stopped
                minutes = PUSH_PAUSES[min(tries, len(PUSH_PAUSES) - 1)]
                tries += 1
                why = f"{stopped.repo.name}: {stopped.why}" + (f" - {other} is at work there" if other else "")
                self.say(f"  {why}. Trying again in {minutes} minute{'' if minutes == 1 else 's'}; no item is begun until it works.", "DarkYellow")
                self._status(pushProblem=why)
                for _ in range(int(minutes * 60 / usage.POLL_SECONDS)):
                    if self._stop_asked("waiting to push or pull"):
                        # Asked while it waited, as at an account's limit: no fault of the loop's.
                        self.limit_stopped = True
                        return stopped
                    self.clock.sleep(usage.POLL_SECONDS)
        finally:
            if self.status.get("pushProblem"):
                self._status(pushProblem=None)

    def at_work_in(self, repo: Path) -> str | None:
        """The loop of another project that has an item in hand in this repository now: what is
        uncommitted there may be its session's, which commits it."""
        for other in self.machine.settings.loops:
            folder = loop_dir(other.project, other.name)
            if other.name == self.loop.name or repo not in [config.expand(path).resolve() for path in other.repos.values()]:
                continue
            if lock_held(lock_path(other.project, other.name)) and (read_record(folder / "status.json") or {}).get("item"):
                return other.name
        return None

    def _let_go(self, but: str | None = None) -> None:
        """The items kept claimed for their commits, let go of: those are upstream, or set aside."""
        for handle in sorted(self.kept - {but}):
            self.kept.discard(handle)
            self.release(handle)

    def _begin_merge(self, item: dict) -> dict:
        """The run on the account of a merge's own session, with its variables, and its route: picked
        as an item's is; where none is free, the one the run is on if it may, else the first, for the
        session to wait out its limit itself."""
        choices = self._merge_choices()
        picked = self._pick_or_first(choices, take=False)
        account, choice = picked.account, picked.choice
        if account is None:
            choice = next((c for c in choices if self.account.name in c.accounts), choices[0])
            name = self.account.name if self.account.name in choice.accounts else choice.accounts[0]
            account = self._settings_now().account(name) or self.account
        self._take_account(account)
        self._set_variables(item, signature(called(choice.route), choice.route))
        return choice.route

    def _settle_unsent(self) -> int | None:
        """Before anything else, the commits the last run could not push (item unpushed-finished):
        pushed now, or set aside, and only then are their items let go of, and finished if nobody is
        to check them first. None to go on; else the run's exit."""
        if not self.kept:
            return None
        if self._s("push"):
            handle = sorted(self.kept)[0]
            self.say(f" {', '.join(sorted(self.kept))}: the last run of this loop left the commit unpushed. It is pushed first.", "Yellow")
            item = self.read_tracker("show", handle, "--json") or {"handle": handle}
            choices = self._merge_choices()
            route = choices[0].route if choices else {"model": "", "effort": ""}
            self.scratch = self.scratch_of(str(uuid.uuid4()))
            self.scratch.mkdir(parents=True, exist_ok=True)
            self.went_on_from = None
            self.commits = []
            self._set_variables(item, signature(called(route), route))
            if not self.pull(item, Asked(self, item)):
                return 0 if self._stopped_cleanly() else 1
            shutil.rmtree(self.scratch, ignore_errors=True)
            if any(sync.ahead(repo) for repo in self.repos):
                # Another project's loop is about to push them, with its own.
                return None
        self._let_go()
        self.finish_tested()
        return None

    @staticmethod
    def stopped_lines(stopped: sync.Stopped, handle: str, before: bool = False) -> list[str]:
        """What the owner is told when a push stops the loop (item push-conflict), or a pull
        before a session (`before`, item merge-conflicts): which repository, which files, why, and
        what to do. The script has no such message: it never pushes."""
        repo = _slashes(stopped.repo)
        if stopped.blocked:
            return [
                f"Stopping: {stopped.repo.name} could not be {'pulled' if before else 'pushed'} - {stopped.why}. "
                f"Nothing was changed, and {f'{handle} is not begun' if before else 'the commit is left local'}.",
                f"In {repo}, commit those changes, or put them away with git stash -u, then start the loop again.",
            ]
        if not stopped.files and not stopped.checked:
            return [
                f"Stopping: {stopped.repo.name} could not be {'pulled' if before else 'pushed'} - {stopped.why}. "
                f"{f'{handle} is not begun' if before else 'The commit is left local'}.",
                f"Put that right in {repo}, then start the loop again: it goes on from there.",
            ]
        if stopped.checked:
            files = ", ".join(stopped.files)
            what = f"its commits were replayed onto {stopped.upstream} with no conflict left, but both sides changed {files}, and the result did not pass its check: {stopped.why}."
        else:
            files = ", ".join(stopped.files)
            what = f"replaying {stopped.commit} onto {stopped.upstream} conflicts in {files}, and it was not resolved: {stopped.why}."
            fix = f"resolve {files}"
        if before:
            left = f"The commits are left local, and {handle} is not begun."
            # The session that tried it had none of the work to do.
            carry = " Then start the loop again."
        else:
            left = f"The commit is left local, and {handle} where the session left it."
            carry = " Or carry the session on with:"
        if stopped.checked:
            return [
                f"Stopping: {stopped.repo.name} could not be pushed - {what} {left}",
                f"To finish it by hand, in {repo}: stash any changes of your own, git pull --rebase, repair what the two sides broke together, "
                f"check it as the brief says, commit the repair, then git push.{carry}",
            ]
        return [
            f"Stopping: {stopped.repo.name} could not be pushed - {what} {left}",
            f"To finish it by hand, in {repo}: stash any changes of your own, git pull --rebase, {fix}, check the result as the brief says, "
            f"git add the files and git rebase --continue, then git push.{carry}",
        ]

    def resolve_conflict(self, conflict: sync.Conflict, item: dict, route: dict, session_id: str, resume: bool = True) -> str | None:
        """The session that made a commit, resumed to resolve the conflict replaying it - or one
        begun for it, without `resume`: None once it did, or why not."""
        self.say(f"  {conflict.repo.name}: replaying {conflict.commit} onto {conflict.upstream} conflicts in {', '.join(conflict.files)}; the session resolves it.", "Yellow")
        self.conflict = conflict
        try:
            return self.merge_phase("merge", item, route, session_id, "merged", "unmerged", resume)
        finally:
            self.conflict = None

    def check_combined(self, combined: sync.Combined, item: dict, route: dict, session_id: str, resume: bool = True) -> str | None:
        """The session that made a commit, resumed to check its replay, which git finished but both
        sides of which changed the same files (item clean-replay-unchecked) - or one begun for it,
        without `resume`: None when it can be pushed, or why not."""
        self.say(f"  {combined.repo.name}: replayed onto {combined.upstream} with no conflict left, but both sides changed {', '.join(combined.files)}; the session checks the result.", "Yellow")
        self.combined = combined
        try:
            return self.merge_phase("recheck", item, route, session_id, "checked", "unchecked", resume)
        finally:
            self.combined = None

    def merge_phase(self, kind: str, item: dict, route: dict, session_id: str,
                    passed: str, refused: str, resume: bool = True) -> str | None:
        """A session's turn on a replay, and its answer: None when it said MERGED and left the clones
        alone, or why not. `passed` and `refused` are what its line of attempts.jsonl says."""
        # The session may change the item: what complete_session read of it is stale.
        self.last_shown = None
        before = {repo: commits.changed(repo) for repo in self.repos}
        made = self.commits
        final = self.run_phase(kind, item, route, session_id, resume, None)
        killed = self.killed or self._killed()
        failed = not final or bool(final.get("is_error"))
        lines = session.parse_final(str(final.get("result") or "") if final else "")
        if killed:
            self.killed = True
            why = "the loop was killed"
        elif failed:
            why = "the session failed"
        elif lines.unmerged:
            why = lines.unmerged
        elif not lines.merged:
            why = "the session said neither MERGED nor UNMERGED"
        elif {repo: commits.changed(repo) for repo in self.repos} != before:
            why = "the session changed files in the clone itself"
        else:
            why = None
        now = self.read_tracker("show", item["handle"], "--json")
        # The merge's own line: what it cost, and what came of it. Its commits are the session's,
        # recorded with it already.
        self.commits = []
        self.add_attempt(item, "merge", route, session_id, f"{refused}: {why}" if why else passed, now)
        self.commits = made
        if why is None:
            self.say(f"  {passed}: {lines.merged}", "Cyan")
        return why

    def invoke_item(self, item: dict, kind: str, route: dict, session_id: str, from_: str | None,
                    resumed: Resume | None = None, parted: bool = False) -> bool:
        """One item's work in a session, and the build a triage that leaves the item ready may go
        straight on to (`Invoke-Item`). True when the loop can go on. `resumed` is the cut-off
        session this one takes up again (item smart-resume); `parted` is that it is the session that
        split the item, carried on now that its parts are done (item split-resume)."""
        if resumed is not None:
            done = self.complete_session(resumed.prompt_kind, kind, item, route, session_id, resumed.resume, None, resumed)
        elif parted:
            done = self.complete_session("parts", kind, item, route, session_id, True, None)
        else:
            done = self.complete_session(kind, kind, item, route, session_id, bool(from_), from_)
        if not done:
            return False
        if self.taken:
            if resumed is not None:
                # Another loop has the item now: the cut-off session is not taken up.
                if not self.give_up_interrupted(item["handle"], f"{self.refused or 'another loop is working on it'}", item, theirs=True):
                    self.limit_stopped = True
                    return False
            return True
        # A triage that leaves its item ready at a complexity worth the larger model, or small, goes
        # on to build it, resumed on the same model, at the item's own effort if that is higher: the
        # conversation so far is still in the cache, and what it read for the plan is what the build
        # needs. An item rated for a higher model is left to a new session (item
        # same-session-model-effort; the script builds it at the triage's model and effort).
        # The item as complete_session has just read it: nothing since has changed it, unless a merge
        # session ran, which forgets it.
        now = self.last_shown if self.last_shown and self.last_shown.get("handle") == item["handle"] else None
        now = now or self.read_tracker("show", item["handle"], "--json")
        small = bool(now) and points_of(now) <= self._s("buildInTriageUpTo")
        # Only an item the queue would offer now: one the triage left waiting on another item, or
        # held for a person, is not built in the same session either (`Invoke-Item` builds it
        # regardless; the queue's rule is the one kept here).
        if (kind == "triage" and _free(now) and now.get("stage") == "ready"
                and (now.get("complexity") in self._s("buildAfterTriage") or small)):
            # Unlike its tags, which row the level it gave the item is, and who runs that first, is held
            # to, as the settings are now: one account can triage what others build.
            planned = self.route_here(now, best=True)
            if planned is None:
                whose = list(dict.fromkeys(name for c in self._choices(row_of(now)) for name in c.accounts))
                others = [name for name in whose if name != self.account.name]
                self.say(f"  {item['handle']} is at level {now.get('complexity')}, which "
                         + (f"is for {', '.join(others or whose)}{' first' if others != whose else ''}: its build is left to a new session, not this one on {self.account.name}." if whose
                            else f"{self.worker.name} does not take: its build is left to another loop."), "Cyan")
                return True
            build_route = carried_route(route, planned)
            if build_route is None:
                self.say(f"  {item['handle']} is for {route_name(planned)}: its build is left to a new session, not this one on {route_name(route)}.", "Cyan")
                return True
            # Past the account's own limit, the build waits until it resets or going on is approved.
            if self._pause(between=False) is not None:
                self.limit_stopped = True
                self.say(f"The triage of {item['handle']} is committed. To build it by hand in the same session:", "Yellow")
                self.say(f"  {self.resume_command(session_id)}", "Yellow")
                return False
            # A kill asked for during the triage stops the loop before the build: the triage is
            # committed, and the build can be begun by hand in the same session.
            if self._killed():
                self.killed = True
                remove(self.kill_file)
                self.say(f"Stopped at once, as asked, after the triage of {item['handle']}. To build it by hand in the same session:", "Yellow")
                self.say(f"  {self.resume_command(session_id)}", "Yellow")
                return False
            # What waits to be transcribed is heard before the build, as before any pick: other
            # loops may not be able to transcribe, and wait on this one for it (item voice102).
            # A voice message the item itself was given meanwhile is what was said about it, which
            # the session has not read: it is heard with the rest, and the item is not built in this
            # session but offered again by the queue.
            if self.transcribing():
                looked = self.read_next()
                self.hear(looked)
                if self._killed():
                    self.killed = True
                    remove(self.kill_file)
                    self.say(f"Stopped at once, as asked, after the triage of {item['handle']}. To build it by hand in the same session:", "Yellow")
                    self.say(f"  {self.resume_command(session_id)}", "Yellow")
                    return False
                if looked and item["handle"] in (looked.get("unheard") or []):
                    self.say(f"  {item['handle']} was given a voice message during its triage: it is not built in this session.", "DarkYellow")
                    return True
            self.out("")
            raised = f", now on {route_name(build_route)}" if build_route != route else ""
            self.say(f"  build, in the same session{raised}", "Cyan")
            asked = self.suggested
            if not self.complete_session("continue", "build", now, build_route, session_id, True, None):
                return False
            # The build's own word on what comes next, or else the triage's.
            if not self.suggested:
                self.suggested = asked
        return True

    def next_in_session(self, route: dict, chained: int) -> tuple[dict, dict] | None:
        """Whether the session, begun on `route`, may go on to the item it asked for, and if so the
        item and the route it goes on with (`Get-NextInSession`, which keeps the session's). An item
        at ready is held to the route its complexity gives it, as a triage's build is
        (`carried_route`); one still to be triaged or discussed has none yet."""
        asked = self.suggested
        if not asked:
            return None
        why = None
        nxt = None
        if chained + 1 >= self._s("chainUpTo"):
            why = f"this session has worked {self._s('chainUpTo')} items"
        elif self.session_context > self._s("chainContextUpTo"):
            why = f"its context is {round(self.session_context / 1000)}k tokens"
        elif self.stop_file.exists() or self.kill_file.exists():
            why = "a stop was asked for"
        elif self._over() is not None:
            why = f"{self.account.name} is past one of its usage limits"
        elif (held := self._refused()) is not None:
            why = f"{self.account.name} is {held[0]}"
        if not why:
            # Heard first, as before any pick (item voice102).
            nxt = self.hear(self.read_next("--prefer", asked), "--prefer", asked)
            if asked in ((nxt or {}).get("tagged") or []):
                by = (nxt.get("taggedBy") or {}).get(asked) or ["tags"]
                why = f"its {' and '.join(REASONS[what] for what in by)} {'keeps' if by == ['level'] else 'keep'} it from {self.account.name}"
            elif not nxt or nxt.get("signal") or not nxt.get("preferred"):
                why = "it is not free to take now"
            elif nxt.get("stage") == "ready" and not nxt.get("discuss") and self.tried(nxt["handle"], called(route)):
                why = f"{called(route)} has had its go at building it"
            elif self.repeats(nxt["handle"], nxt.get("stage"), route["model"]) >= self._s("repeatUpTo"):
                why = f"sessions of this run have left it at {nxt.get('stage')} {self._s('repeatUpTo')} times"
            elif (planned := self.route_here(nxt, best=True)) is None:
                why = f"{self.account.name} is not the first to run it now"
            elif kind_of(nxt) == "build":
                carried = carried_route(route, planned)
                if carried is None:
                    why = f"it is for {route_name(planned)}, and this session is on {route_name(route)}"
                else:
                    route = carried
        if why:
            self.say(f"  The session asked to go on to {asked}; not in this session: {why}.", "DarkGray")
            return None
        return nxt, route

    def usage_line(self) -> None:
        account = self._account_name()
        line = usage.usage_line(self.last_rate, account)
        if not line and self.engine.per_use(self.account):
            line = usage.per_use_line(account)
        if line:
            self.say("  " + line, "DarkCyan")

    # Voice messages (item voice-loop). The script has none.

    def assigned_only(self) -> bool:
        """Whether this loop takes only the items for its worker's account (item assigned-only). One
        that only transcribes takes no item, and is asked to transcribe: it goes on as it is."""
        return self.worker.assigned_only and not self.transcribe_only()

    def transcribing(self) -> bool:
        # A voice message is assigned to no one: a loop that takes only what is assigned to its
        # account leaves them to the others, and so does one whose worker does not take the work.
        return (not self.assigned_only() and str((self._s("transcribe") or {}).get("engine") or "off") != "off"
                and bool(self._choices("voice")))

    def _files(self) -> bool:
        """Whether this loop files quick-add requests, as `transcribing` is for voice messages."""
        return not self.assigned_only() and bool(self._choices("file"))

    def _ready(self, row: str) -> bool:
        """Whether a call of the loop's own on a row may be made now. With several accounts and none
        of the row's free, it is left for a later look rather than waited for with the loop's items;
        on the loop's only one, or one that is free, it is made, and waits out a limit itself."""
        settings = self._settings_now()
        one = self._only_one(settings)
        choices = self._choices(row, settings)
        if one is None or not any(one.name in c.accounts for c in choices):
            if self._pick_or_first(choices, take=False).account is None:
                if row not in self.told_waiting:
                    self.told_waiting.add(row)
                    self.say(f"  None of the accounts that {'transcribe' if row == 'voice' else 'file requests'} is free now; that work waits for one.", "DarkGray")
                return False
        self.told_waiting.discard(row)
        return True

    @contextlib.contextmanager
    def _on_row(self, row: str) -> Iterator[dict]:
        """The run on the account a call of its own on a row is made on, its route given, and then
        back on the one it was on, whose session may be at work."""
        was, program = self.account, self.program
        choices = self._choices(row)
        picked = self._pick_or_first(choices, take=False)
        choice = picked.choice or choices[0]
        try:
            account = picked.account or self._settings_now().account(choice.accounts[0])
            if account is not None:
                self._take_account(account, system=False)
            yield choice.route
        finally:
            self.account, self.program = was, program
            self._show_account()

    def transcribe_only(self) -> bool:
        """Whether this loop only transcribes (item transcribe-only)."""
        return bool(self.settings.get("transcribeOnly"))

    def _other_transcribes_only(self, other) -> bool:
        # The other loop's settings as this machine's file gives them, without its project's
        # definition, which is not read for this.
        try:
            return bool(config.loop_settings(self.machine, other).get("transcribeOnly"))
        except config.ConfigError:
            return False

    # Rules (item tracker-rules). The script has none.

    def spawn_due(self, answer: dict | None) -> dict | None:
        """next's answer, once the rules it names, due or needed, are spawned into the open items - asked again
        after them, so that what they made can be taken. Each is pressed once a look. One no longer
        to be spawned is passed over quietly: another loop was first, or has just taken an item that a
        needed rule waits for, or this machine's clock is ahead. One
        that fails otherwise is said, and not tried again this run, so that a broken rule neither
        stops the loop nor is reported at every look. Apart from `hear`, which a loop that takes only
        its account's items leaves to others: a rule costs nothing, so every loop spawns it. A dry
        run writes nothing."""
        due = [r for r in (answer or {}).get("rules") or [] if r not in self.rules_failed]
        spawned = False
        for rule in due if self.status else []:
            if self._killed():
                break
            said = self.read_tracker("spawn", rule)
            if said and said.get("spawned"):
                spawned = True
                self.say(f"  The rule {rule} spawned {said.get('handle') or 'its item'} into the open items.", "Cyan")
            elif not said or said.get("refused") != "not due yet":
                self.rules_failed.add(rule)
                why = f"the tracker refused: {said.get('refused')}" if said else "tracker.py could not press its button"
                self.say(f"  The rule {rule} could not be spawned - {why}. It is tried again next run.", "DarkYellow")
        return (self.read_next() or answer) if spawned else answer

    def hear(self, answer: dict | None, *args: str) -> dict | None:
        """next's answer, once the voice messages of the items it names as unheard are transcribed
        - asked again after them, with the same `args`, so that the items they held are free to
        take. With transcription off they stay held, for a loop that transcribes. An item whose
        transcription failed is not tried again this run. A loop that takes only its account's items
        files no request and hears nothing, as neither is assigned to anyone; nor does one whose worker
        has no `file` or no `voice` row. A round that wrote
        nothing ends it: what is left cannot be heard now."""
        if self.assigned_only():
            return answer
        # A quick-add request is filed first, one a look: what it files may be the item to take.
        if (self._requests(answer) and self.status and not self._killed() and self._files() and self._ready("file")
                and self.quick_add()):
            answer = self.read_next(*args) or answer
        for _ in range(3):
            # A kill in a wait for a usage limit ends the hearing: nothing more is called.
            if not answer or not self.transcribing() or self._killed():
                return answer
            waiting = self._unheard(answer)
            if not waiting or not self._ready("voice") or not self.transcribe(waiting):
                return answer
            answer = self.read_next(*args)
        return answer

    def _unheard(self, answer: dict | None) -> list[str]:
        """The items next names with voice messages this run has not failed on."""
        return [h for h in (answer or {}).get("unheard") or [] if h not in self.unheard_failed]

    def _requests(self, answer: dict | None) -> list[str]:
        """The quick-add requests next names that this run has neither failed on nor left."""
        return [a for a in (answer or {}).get("inbox") or [] if a not in self.inbox_failed and a not in self.inbox_left]

    def _voice_failed(self, handle: str, why: str) -> None:
        self.unheard_failed[handle] = why
        self.say(f"  {handle}: its voice message could not be transcribed - {why}. It is left held until the next run.", "DarkYellow")
        self._status(voiceProblem=f"{handle}: {why}")

    def transcribe(self, handles: list[str]) -> bool:
        """The sounds on those items transcribed and cleaned up, each written under its recording,
        with a work record of kind voice on its item. True when one was written.

        Each item is claimed while its sounds are transcribed - with --hold-only, which leaves who
        it is for as it was - and let go of after, so that no other loop works or transcribes it
        meanwhile (item voice-tweaks). One another loop has claimed is left to it, and is not a
        failure: it is transcribed once it is free, by whichever loop sees it first. Nothing is
        moved or committed."""
        folder = self.loop_dir / "voice"
        folder.mkdir(parents=True, exist_ok=True)
        done = _run_tracker(self.tracker, {**self.tracker_env, "AGENT_SCRATCH": _slashes(folder)}, "sounds", "--fetch")
        try:
            sounds = json.loads(done.stdout.decode("utf-8", errors="replace")) if done.returncode == 0 else None
        except ValueError:
            sounds = None
        if not isinstance(sounds, list):
            self.say("  tracker.py could not list the voice messages to transcribe; they wait for the next look.", "DarkYellow")
            return False
        wrote = False
        people: list[dict] | None = None
        setting = dict(self._s("transcribe"))
        # The item claimed for its sounds, and those that could not be: `sounds` lists an item's
        # sounds one after another, so each is claimed once and let go of before the next.
        holding: str | None = None
        passed: set[str] = set()
        try:
            for sound in sounds:
                h = str(sound.get("handle") or "")
                if h not in handles or h in self.unheard_failed or h in passed:
                    continue
                if h != holding:
                    if holding:
                        self.release(holding)
                        holding = None
                    got = self.claim(h, f"transcribing ({setting.get('engine')})", hold_only=True)
                    if not got:
                        passed.add(h)
                        why = "another loop is working on it" if got is False else "tracker.py could not claim it"
                        self.say(f"  {h}: its voice messages are not transcribed now - {why}.", "DarkGray")
                        continue
                    holding = h
                if not sound.get("file"):
                    self._voice_failed(h, f"the server has no recording {sound.get('path')}")
                    continue
                self.say(f"  {h}: transcribing the voice message of {sound.get('author') or 'someone'} with {setting.get('engine')}", "Cyan")
                try:
                    heard = voice.transcribe(Path(str(sound["file"])), setting)
                except voice.VoiceError as error:
                    self._voice_failed(h, str(error))
                    continue
                except OSError as error:
                    self._voice_failed(h, f"the engine could not be run ({type(error).__name__})")
                    continue
                if not str(heard.get("text") or "").strip():
                    self._voice_failed(h, "the engine heard no words in it")
                    continue
                if people is None:
                    listed = self.read_tracker("people")
                    people = listed if isinstance(listed, list) else []
                cleaned = self._clean_up(sound, heard, people)
                if cleaned is None:
                    # Killed while waiting out a usage limit: the sound is heard in a later run.
                    return wrote
                if isinstance(cleaned, str):
                    self._voice_failed(h, cleaned)
                    continue
                text, route, r = cleaned
                words = folder / f"heard-{uuid.uuid4().hex}.md"
                words.write_bytes(voice.transcript_text(text).encode("utf-8"))
                try:
                    written = self._tracker("heard", h, str(sound.get("at") or ""), str(sound.get("path") or ""), f"@{_slashes(words)}")
                finally:
                    remove(words)
                if written.returncode != 0:
                    said = written.stderr.decode("utf-8", errors="replace").strip().splitlines()
                    self._voice_failed(h, f"tracker.py would not write it: {said[-1] if said else 'no reason given'}")
                    continue
                wrote = True
                self._voice_record(h, heard, text, route, r)
        finally:
            if holding:
                self.release(holding)
            # The recordings fetched are of no more use: one not heard is fetched again next time.
            for left in (folder / "tracker-sounds").rglob("*"):
                if left.is_file():
                    remove(left)
        return wrote

    def _voice_record(self, handle: str, heard: dict, text: str, route: dict, r: session.SessionResult) -> None:
        """A transcription said in the output, counted in the run's cost, and recorded on its item
        as a work record of kind voice, so that what it cost shows in Stats."""
        cost = r.spent.cost
        self._count(cost, r.spent.unpriced)
        language = heard.get("language") or "language not said"
        self.say(f"  {handle}: voice message transcribed ({language}), {len(text)} characters, cleaned up on "
                 f"{route_name(route)} for {spent_text(cost, r.spent.unpriced)}.", "Green")
        record = self._tracker("work", handle, "--kind", "voice", "--model", signature(r.model or called(route), route),
                               "--cost", figure(round(cost, 2)), "--read", str(round((r.spent.read + r.spent.input) / 1000)),
                               "--written", str(round(r.spent.write / 1000)), "--output", str(round(r.spent.output / 1000)),
                               "--turns", str(r.turns), "--minutes", figure(round(r.ms / 60000, 1)))
        if record.returncode != 0:
            said = (record.stdout + record.stderr).decode("utf-8", errors="replace").strip()
            self.say(f"  The transcription's record could not be written to the tracker: {said}", "DarkYellow")

    def _clean_up(self, sound: dict, heard: dict, people: list[dict]) -> tuple[str, dict, session.SessionResult] | str | None:
        """The one-turn call on the voice route that makes a transcript clear English: its text,
        the route and what it used; why not, when it failed; None when a kill ended the wait for a
        usage limit that stopped it."""
        h = str(sound.get("handle"))
        shown = self.read_tracker("show", h, "--json")
        if not shown:
            return f"tracker.py could not show {h}"
        at = _moment(sound.get("at"))
        comments = shown.get("comments") or []
        mine = next((i for i, c in enumerate(comments) if at is not None and _moment(c.get("at")) == at), None)
        if mine is None:
            return "the comment that holds it is gone"
        prompt = voice.cleanup_prompt(
            description=self.project_def.description, handle=h, title=str(shown.get("title") or ""),
            before=comments[:mine], comment=str(comments[mine].get("body") or ""), people=people, heard=heard,
            author=str(sound.get("author") or comments[mine].get("author") or "someone"))
        # A usage limit is waited out as a session's is, and the call made again after it, with
        # the item still claimed: given up on, the loop would hear its own claim and release as a
        # change, and try again about once a minute (item transcribe-wait).
        with self._on_row("voice") as route:
            r = self._one_turn(prompt, route, self.loop_dir / "voice", h, f"  {h}: its voice message waits")
            program = self.engine.name
        if r is None or isinstance(r, str):
            return r if r is None else f"{program} could not be run for the cleanup ({r})"
        final = r.final
        text = str((final or {}).get("result") or "").strip()
        if not final or final.get("is_error") or not text:
            return f"the cleanup call failed ({(final or {}).get('subtype') or 'no result'})"
        return text, route, r

    def _one_turn(self, prompt: str, route: dict, folder: Path, item: str, waits: str) -> session.SessionResult | str | None:
        """A one-turn call with no tools on a route: what it gave; the exception type, when its
        program could not be run; None when a kill ended the wait for a usage limit that stopped
        it. A usage limit is waited out as a session's is, and the call made again after it. `item` is
        what the call's OVERSEER_ITEM names, `waits` what the output says while it waits."""
        variables = session.session_variables(
            author=signature(called(route), route), scratch=folder, tracker=self.tracker,
            item=f"{Path(self.tracker).stem}:{item}", engine=self.engine, account=self.account_folder,
            overseer=self.overseer,
            sign_in=self.account.sign_in, project_env=self.project_env)
        while True:
            spec = session.SessionSpec(
                engine=self.engine, program=self.program, session_id=str(uuid.uuid4()), resume=False, prompt=prompt,
                route=session.Route(route["model"], route.get("effort") or None), workdir=folder,
                system_file=None, settings=None, log=self.log_dir / f"loop-{self.started_at}-voice.jsonl",
                variables=variables, one_turn=True, loop_dir=self.loop_dir, prices=self.account.prices)
            login = signin.stamp(self.account)
            try:
                r = session.run_session(spec, on_start=self.on_start)
            except OSError as error:
                return type(error).__name__
            finally:
                # Nothing to carry on from: the call is over once it has answered. The spec has the
                # id the program gave it, if it named it itself.
                with contextlib.suppress(OSError):
                    self.engine.remove_transcript(spec.session_id, self.account_folder)
            if r.rate:
                self._took_rate(r.rate)
            if (self._lost_login(self.engine.signed_out(r), login)
                    or not self.engine.limited(r, per_use=self.engine.per_use(self.account))):
                return r
            self.say(f"{waits} - {self.account.name} is at a usage limit.", "DarkYellow")
            if not self.wait_limit(r.rate, variables):
                return None

    # Quick-add requests (item quick-add). The script has none.

    def _inbox(self, folder: Path, fetch: bool) -> dict | None:
        done = _run_tracker(self.tracker, {**self.tracker_env, "AGENT_SCRATCH": _slashes(folder)},
                            "inbox", *(["--fetch"] if fetch else []))
        try:
            answer = json.loads(done.stdout.decode("utf-8", errors="replace")) if done.returncode == 0 else None
        except ValueError:
            answer = None
        return answer if isinstance(answer, dict) and isinstance(answer.get("requests"), list) else None

    def _request_failed(self, added: str, why: str) -> None:
        self.inbox_failed[added] = why
        self.say(f"  The quick-add request of {added} was not filed - {why}. It is tried again next run.", "DarkYellow")
        self._status(quickAddProblem=f"{added}: {why}")

    @staticmethod
    def _said(done: subprocess.CompletedProcess) -> str:
        said = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        return said[-1] if said else "no reason given"

    def quick_add(self) -> bool:
        """One quick-add request dealt with - the oldest this run has not failed on - and True when
        the tracker was changed by it. A request with a recording is transcribed first, as a
        comment's voice message is, and the transcript written into it (`inbox-heard`), so that a
        filing that fails is not paid for again; a loop that does not transcribe leaves it to one
        that does. Then a one-turn call on the `file` route works out the item, its answer is
        checked (`voice.parse_filing`), and `tracker.py take` files it and takes the request off
        the list. A request empty for a day is dropped. One that fails is said, by the check or
        the exception type alone, and left where it is for the next run. Nothing is committed.
        Before anything is paid for, the request is claimed (`inbox-claim`), and one another loop
        holds, or its writer holds for editing (item quick-add-hold), is passed over; claims.json
        names it while this loop has it, and it is let go of again unless it was taken off the list
        (item quick-add-claim-race)."""
        folder = self.loop_dir / "quick-add"
        folder.mkdir(parents=True, exist_ok=True)
        try:
            return self._quick_add(folder)
        finally:
            # The recordings fetched are of no more use: one not heard is fetched again next time.
            for left in (folder / "tracker-sounds").rglob("*"):
                if left.is_file():
                    remove(left)

    def _claim_request(self, added: str) -> bool | str:
        """Marks a quick-add request as the one this loop is filing, before anything is paid for
        it (item quick-add-claim-race): loops sharing one key and account cannot be told apart by
        it, so the template's claim button on the request decides - of two pressing at once, one
        is refused. True when it is this loop's; False when another loop has it or its writer holds
        it for editing, which is said here; and why not when tracker.py could not say. A template
        without the button answers it claimed, and the loop files it as before, said once."""
        said = self.read_tracker("inbox-claim", added)
        if not said:
            return "tracker.py could not claim it"
        if not said.get("claimed"):
            # The words are the template's (tracker.py's HELD_FOR_EDITING). One held is neither failed nor left:
            # it is taken once its writer releases it.
            held = said.get("refused") == "held for editing"
            self.say(f"  The quick-add request of {added} is {'held for editing' if held else 'being filed by another loop'}: "
                     "passed over.", "DarkGray")
            return False
        if said.get("unclaimable"):
            if not getattr(self, "said_unclaimable", False):
                self.said_unclaimable = True
                self.say("  The tracker's template has no claim button on quick-add requests: two loops may file one twice.",
                         "DarkYellow")
            return True
        self.requests_claimed.add(added)
        self._write_claims()
        return True

    def _release_request(self, added: str) -> None:
        """Lets go of a request this loop claimed and did not take off the list. One that cannot
        be let go of now is left in claims.json, for the next start to try again."""
        if added not in self.requests_claimed:
            return
        if self._tracker("inbox-release", added).returncode == 0:
            self.requests_claimed.discard(added)
            self._write_claims()
        else:
            self.say(f"  The quick-add request of {added} could not be released; the next start of this loop tries again.",
                     "DarkYellow")

    def _request_gone(self, added: str) -> None:
        """A request this loop held taken off the list - filed, dropped or taken back: its claim
        went with it."""
        if added in self.requests_claimed:
            self.requests_claimed.discard(added)
            self._write_claims()

    def _quick_add(self, folder: Path) -> bool:
        listed = self._inbox(folder, fetch=self.transcribing())
        if listed is None:
            self.say("  tracker.py could not list the quick-add requests; they wait for the next look.", "DarkYellow")
            return False
        for request in listed["requests"]:
            added = str(request.get("added") or "")
            if not added or added in self.inbox_failed or added in self.inbox_left:
                continue
            # Another loop is filing it.
            if request.get("claimed"):
                continue
            sounds = request.get("sounds") or []
            if sounds and not self.transcribing() and not request.get("empty"):
                if added not in self.inbox_left:
                    self.inbox_left.add(added)
                    self.say(f"  The quick-add request of {added} holds a recording: left for a loop that transcribes.", "DarkGray")
                continue
            claim = self._claim_request(added)
            if claim is False:
                continue
            if isinstance(claim, str):
                self._request_failed(added, claim)
                continue
            gone = False
            try:
                done = self._work_request(request, listed, folder)
                gone = done is True
                return bool(done)
            finally:
                if gone:
                    self._request_gone(added)
                else:
                    # A failure, a kill ending a wait, or an exception: free for another loop, or
                    # for this one's next run.
                    self._release_request(added)
        return False

    def _work_request(self, request: dict, listed: dict, folder: Path) -> bool | str:
        """One request this loop holds, dropped or transcribed and filed: True when it is off the
        list, "changed" when the tracker was changed but the request is still there, False when
        nothing was changed."""
        added = str(request.get("added") or "")
        if request.get("empty"):
            done = self._tracker("inbox-drop", added)
            if done.returncode != 0:
                self._request_failed(added, f"tracker.py would not drop it: {self._said(done)}")
                return False
            self.say(f"  The quick-add request of {added} said nothing for a day: dropped.", "DarkGray")
            return True
        heard: list[tuple[dict, str, dict, session.SessionResult]] = []
        # A transcript written into it changes the tracker, whatever comes of the filing.
        changed: bool | str = False
        if request.get("sounds"):
            got = self._hear_request(request, folder, heard)
            changed = "changed" if heard else False
            if got is None:
                return changed
            if isinstance(got, str):
                self._request_failed(added, got)
                # What was written into it is kept: the request is changed all the same.
                return changed
            listed = self._inbox(folder, fetch=False)
            request = next((q for q in (listed or {}).get("requests") or [] if q.get("added") == added), None)
            if request is None:
                self.say(f"  The quick-add request of {added} is gone since it was transcribed.", "DarkYellow")
                return True
        filed = self._file_request(request, listed, folder, heard)
        if filed is None:
            return changed
        if isinstance(filed, str):
            self._request_failed(added, filed)
            return changed
        return True

    def _hear_request(self, request: dict, folder: Path, heard: list) -> str | None | bool:
        """The recordings in a request transcribed, cleaned up and written into it, each appended to
        `heard` as (heard, text, route, result). True when all were; why not, when one failed; None
        when a kill ended a wait for a usage limit."""
        setting = dict(self._s("transcribe"))
        added = str(request.get("added"))
        author = str(request.get("owner") or "someone")
        people: list[dict] | None = None
        for sound in request.get("sounds") or []:
            if not sound.get("file"):
                return f"the server has no recording {sound.get('path')}"
            self.say(f"  The quick-add request of {added}: transcribing its recording with {setting.get('engine')}", "Cyan")
            try:
                words = voice.transcribe(Path(str(sound["file"])), setting)
            except voice.VoiceError as error:
                return str(error)
            except OSError as error:
                return f"the engine could not be run ({type(error).__name__})"
            if not str(words.get("text") or "").strip():
                return "the engine heard no words in its recording"
            if people is None:
                listed = self.read_tracker("people")
                people = listed if isinstance(listed, list) else []
            prompt = voice.request_cleanup_prompt(description=self.project_def.description, people=people,
                                                  heard=words, author=author, text=str(request.get("text") or ""))
            with self._on_row("voice") as route:
                r = self._one_turn(prompt, route, folder, "quick-add", f"  The quick-add request of {added} waits")
                program = self.engine.name
            if r is None:
                return None
            if isinstance(r, str):
                return f"{program} could not be run for the cleanup ({r})"
            text = str((r.final or {}).get("result") or "").strip()
            if not r.final or r.final.get("is_error") or not text:
                return f"the cleanup call failed ({(r.final or {}).get('subtype') or 'no result'})"
            transcript = folder / f"heard-{uuid.uuid4().hex}.md"
            transcript.write_bytes(voice.transcript_text(text).encode("utf-8"))
            try:
                written = self._tracker("inbox-heard", added, str(sound.get("path") or ""), f"@{_slashes(transcript)}")
            finally:
                remove(transcript)
            if written.returncode != 0:
                return f"tracker.py would not write its transcript: {self._said(written)}"
            heard.append((words, text, route, r))
        return True

    def _file_request(self, request: dict, listed: dict | None, folder: Path, heard: list) -> str | None | bool:
        """The filing call for a request, its answer checked and filed by take: True once filed;
        why not, when it failed; None when a kill ended a wait for a usage limit."""
        added = str(request.get("added"))
        items = (listed or {}).get("items") or []
        labels = self.read_tracker("tag", "--json")
        if not isinstance(labels, dict):
            return "tracker.py could not list the project's tags"
        milestones = (listed or {}).get("milestones") or {}
        prompt = voice.filing_prompt(description=self.project_def.description, labels=labels, items=items,
                                     milestones=milestones, text=str(request.get("text") or ""),
                                     author=str(request.get("owner") or "someone"))
        with self._on_row("file") as route:
            self.say(f"  The quick-add request of {added}: working out its item on {route_name(route)}", "Cyan")
            r = self._one_turn(prompt, route, folder, "quick-add", f"  The quick-add request of {added} waits")
            program = self.engine.name
        if r is None:
            return None
        if isinstance(r, str):
            return f"{program} could not be run for the filing ({r})"
        self._count(r.spent.cost, r.spent.unpriced)
        answer = str((r.final or {}).get("result") or "")
        if not r.final or r.final.get("is_error") or not answer.strip():
            return f"the filing call failed ({(r.final or {}).get('subtype') or 'no result'})"
        try:
            item = voice.parse_filing(answer, taken=set((listed or {}).get("taken") or []), labels=set(labels),
                                      milestones=set(milestones), open_items={str(i.get("handle")) for i in items})
        except ValueError as error:
            return f"the filing call answered badly: {error}"
        args = ["take", added, item["handle"], item["title"]]
        if item["labels"]:
            args += ["--labels", ",".join(item["labels"])]
        if item["milestones"]:
            args += ["--milestones", ",".join(item["milestones"])]
        if item["parent"]:
            args += ["--parent", item["parent"]]
        if item["after"]:
            args += ["--after", ",".join(item["after"])]
        done = self._tracker(*args)
        if done.returncode != 0:
            return f"tracker.py would not file it: {self._said(done)}"
        try:
            took = json.loads(done.stdout.decode("utf-8", errors="replace"))
        except ValueError:
            took = {"handle": item["handle"], "filed": True}
        handle = str(took.get("handle") or item["handle"])
        if not took.get("filed"):
            self.say(f"  The quick-add request of {added} was filed already, as {handle}: taken off the list.", "DarkGray")
            return True
        self.say(f"  The quick-add request of {added} is filed as {handle}: {item['title']}", "Green")
        for words, text, voice_route, result in heard:
            self._voice_record(handle, words, text, voice_route, result)
        self._record_call(handle, "file", route, r)
        return True

    def _count(self, cost: float, unpriced: int = 0) -> None:
        self.run_cost += cost
        self.run_unpriced += unpriced
        self._status(cost=round(self.run_cost, 4), unpriced=self.run_unpriced)

    def _record_call(self, handle: str, kind: str, route: dict, r: session.SessionResult) -> None:
        """A one-turn call recorded on an item as a work record of its kind, so what it cost shows in
        Stats - as _voice_record records a clean-up."""
        record = self._tracker("work", handle, "--kind", kind, "--model", signature(r.model or called(route), route),
                               "--cost", figure(round(r.spent.cost, 2)), "--read", str(round((r.spent.read + r.spent.input) / 1000)),
                               "--written", str(round(r.spent.write / 1000)), "--output", str(round(r.spent.output / 1000)),
                               "--turns", str(r.turns), "--minutes", figure(round(r.ms / 60000, 1)))
        if record.returncode != 0:
            said = (record.stdout + record.stderr).decode("utf-8", errors="replace").strip()
            self.say(f"  The {kind} call's record could not be written to the tracker: {said}", "DarkYellow")

    # The whole run

    def _prepare(self) -> None:
        if self.definition_note:
            self.say(f" {self.definition_note}", "DarkYellow")
        self.loop_dir.mkdir(parents=True, exist_ok=True)
        # A replay's worktree a run that died, or was killed, left.
        sync.discard_all(self.repos, self.worktrees)
        self._write_system()

    def _write_system(self) -> None:
        # AUTOTASK.md and what the project is, copied once, so the whole run works to one version
        # of them, with this machine's folders in them - and again only when the run takes a
        # changed definition (item doc-change). What the project is is the definition's one
        # description; its tracker's is not asked for (item doc-read).
        folders, places = self.placed.folders, self.placed.places
        described = self.project_def.description.replace("\r\n", "\n")
        session.write_system_file(
            self.system_file, session.autotask(self.engine), described,
            # The project's tools, fetched from its tracker when it lists any (item tools-fetch).
            where=session.where_you_are(self.engine, self.project_def.files, folders, places, self.project_def.about,
                                        project_env=setup.env_dir(self.project) if self.project_env is not None else None,
                                        brewfile=brew.brewfile(self.workdir) if brew.enabled() else None),
            values=session.placeholders(self.project_def.files, folders, places),
            uses=session.builds_on(self._uses(), folders, places),
        )
        self.engine.write_settings(self.session_settings)

    def _uses(self) -> list[dict]:
        """What the projects this one uses say of themselves (item uses), read once for each
        version of the definition: a change to one of them reaches a run when it starts, or when
        its own definition changes."""
        wanted = self.project_def.raw.get("uses") or []
        if not wanted:
            return []
        if getattr(self, "uses_read_for", None) != self.project_def.version:
            self.uses_found = definition.read_uses(str(self.overseer["server"]), config.expand(self.overseer["keyFile"]),
                                                   self.loop.tracker, wanted, self.loop_dir)
            self.uses_read_for = self.project_def.version
            for use in self.uses_found:
                if use["problem"]:
                    self.say(f" {use['name']}, which {self.project} uses: {use['problem']}.", "DarkYellow")
        return self.uses_found

    def run(self) -> int:
        """The main loop. 0 when it ended as a loop ends - the queue empty, a stop asked for, its
        items worked - and 1 when it stopped on something the owner has to look at."""
        with run_lock(self.project, self.lock_file, self.lock_wait) as lock:
            self._beside_others(lock.others)
            self.lock = lock
            self.status = {}
            self._status(loop=self.loop.name, project=self.project, worker=self.worker.name, accountName=self.account.name, state="running", pid=os.getpid(),
                         started=self._now(), item=None, title=None, kind=None, session=None, cost=0.0, unpriced=0,
                         usage=None, usageResets=None, until=None, limit=None, ended=None, exit=None, killed=False, error=None,
                         heldWhy=None, transcribe=self.transcribing(), transcribeOnly=self.transcribe_only(),
                         assignedOnly=self.assigned_only(), unassigned=0, tagged=0, taggedBy=[], awaiting=[], awaitingBy=[],
                         unheard=0, voiceProblem=None, quickAddProblem=None,
                         leftFiles=None, heldFor=None, heldDo=None, loginWarning=None, pushProblem=None)
            code = 1
            error = None
            try:
                # No session of this loop's is at work while it holds the lock and has begun none.
                self._end_left("an earlier session", *self._scratch_homes())
                # What a run that died, or was ended by force, still held: let go of first.
                for handle in release_left(self.loop_dir):
                    self.say(f" Released {handle}, which the last run of this loop left claimed.", "DarkYellow")
                self.kept = unsent_left(self.loop_dir)
                self.held = {handle for handle in held_left(self.loop_dir) if handle == halted_item(self.loop_dir)}
                self.claimed |= self.kept | self.held
                self._prepare()
                # A stop or a kill asked of a loop that has since ended is not one asked of this one.
                for left in (self.stop_file, self.kill_file, self.state_file):
                    remove(left)
                code = self._loop()
                return code
            except BaseException as raised:
                # Its type only: the message is in the output, and may name paths.
                error = type(raised).__name__
                if self.scratch:
                    self._end_left("the session", self.scratch)
                raise
            finally:
                # Each session lets go of its item as it ends; this is for an error between the two.
                for handle in sorted(self.claimed - self.kept - self.held):
                    self.release(handle)
                # Nor is a commit still to be pushed worked on while the loop is stopped.
                for handle in sorted(self.kept):
                    self._halt(handle)
                remove(self.state_file)
                self._leave_choice()
                self._status(state="stopped" if code == 0 and not error else "failed", ended=self._now(),
                             exit=None if error else code, error=error, killed=self.killed, until=None, limit=None, awaiting=[],
                             item=None, title=None, kind=None, session=None, endedBy=self._ended_by(code, error))

    def _beside_others(self, others: list[str]) -> None:
        """Refuses a start beside another loop of the project that commits in a repository this one
        does."""
        for name in others:
            other = self.machine.settings.loop(name)
            if other is None:
                continue
            # A loop that only transcribes never writes to its repositories, so it shares them
            # freely - whichever of the two it is (item transcribe-only).
            if self.transcribe_only() or self._other_transcribes_only(other):
                continue
            shared = [top for top in config.tops(other, self.project_def) if top in self.repos]
            if shared:
                raise LoopError(f"The loop {name} is working {self.project} in {_slashes(shared[0])}, as this one would: "
                                "each loop of a project needs clones of its own.")

    def _nameless(self) -> int | None:
        """1 when a repository could not be committed to for want of a name and email: said before
        a session's work is spent, not at its commit (item commit-refused)."""
        nameless = commits.nameless(self.repos)
        for repo in nameless:
            self.say(f"Stopping: git has no name and email to commit with in {repo}. Set them, and start the loop again:", "Red")
            self.say(f'  git -C "{repo}" config user.name "<name>"', "Yellow")
            self.say(f'  git -C "{repo}" config user.email "<email>"', "Yellow")
        return 1 if nameless else None

    def _loop(self) -> int:
        self.started_at = datetime.fromtimestamp(self.clock.now()).strftime("%Y%m%d-%H%M%S")
        if self.setup_only:
            return self._setup_alone()
        self.say(f" Starting the agent loop on {self.project}. To stop it once the item at work is done, make the file {self.stop_file} - or at once, {self.kill_file}", "Cyan")
        self.say(f" {build.describe()}", "DarkGray")
        if self.transcribe_only():
            status = self._transcribe_only()
            if self.moving_to and status == 0:
                self._hand_over()
            self.say("Loop finished; it only transcribed.", "Green")
            self.usage_line()
            return status
        status = 0
        while True:
            # The script's mutex, had again once the loop of the project that had it has ended.
            if self.lock:
                self.lock.retake()
            # Before the kill and stop files are looked at, so that one asked for meanwhile holds.
            self._update_program()
            if self.kill_file.exists():
                remove(self.kill_file)
                self.ended_by = "kill"
                self.say("Stopped at once, as asked, between items.", "Yellow")
                break
            if self.stop_file.exists():
                remove(self.stop_file)
                self.ended_by = "stop"
                self.say("Stopping as asked.", "Green")
                break
            # Between items, never in a session: a loop in Auto start moves to a newer build, the
            # item it was working finished and committed (item autoloops-update).
            if self.iteration > 0 and self._auto_start() and self._move_to_newer():
                break
            # A changed definition, before the next session: read again after a session, and
            # waited on from the first while one is still to be accepted (item doc-change).
            ended = self._definition(read=self.iteration > 0)
            if ended is None:
                # The Brewfile's tools first, so that a setup script may use them: in the container
                # node, say, comes only from a Brewfile (item docker-image-size).
                ended = self._brew()
            if ended is None:
                # The project's tools, set up before its first session and whenever the accepted
                # definition's setup script changes (item project-setup).
                ended = self._setup()
            if ended is None and self.iteration == 0:
                ended = self._nameless()
            if ended is None:
                ended = self._pause()
            if ended is None:
                ended = self._login_hold()
            if ended is None:
                ended = self._space_hold()
            if ended is None and self.iteration == 0:
                self._clear_scratch()
                ended = self._settle_unsent()
            # A session the run before cut off is taken up before anything else: its files are
            # its own, not ones left too long (item smart-resume).
            resumed = self.take_interrupted() if ended is None else None
            if ended is None and self.wait_ended:
                ended = 0
            if ended is None and resumed is None:
                ended = self._left_hold()
            if ended is not None:
                status = ended
                break
            self.iteration += 1
            self.say("----------------------------------------", "Yellow")
            self.say(f" Iteration {self.iteration}...", "Yellow")
            self.say("----------------------------------------", "Yellow")

            # The session that split the item, where it is carried on with it.
            parted: dict | None = None
            if resumed is not None:
                # The cut-off session first, before an item at testing it may have left there is
                # finished without its changes, or a pick: it is the work in hand.
                item, kind, route = resumed.item, resumed.kind, resumed.route
            else:
                # Items at testing are finished first, so that a parent they bring to testing
                # is too; then voice messages are transcribed, so that the items they held can be taken.
                self.finish_tested()
                self._look_over_kept()
                item = self.hear(self.spawn_due(self.patiently(self.read_next, "say what comes next")))
                self._clear_seat()
                if not item:
                    self.say(f"tracker.py could not say what comes next{f': {self.tracker_said}' if self.tracker_said else ''}. Stopping.", "Red")
                    status = 1
                    break
                if item.get("signal"):
                    self.say(item["signal"], "Green")
                    if self.assigned_only():
                        left = len(item.get("unassigned") or [])
                        self.say(f" {self.worker.name} takes only the items assigned to its account, {item.get('me')}, and none is free to take"
                                 + (f"; {left} for no one {'is' if left == 1 else 'are'} left to other loops." if left else "."), "Cyan")
                    self._say_tagged(item)
                    awaiting = self._awaiting(item)
                    if not self._auto_start() and not awaiting:
                        self.ended_by = "empty"
                        break
                    item = self._idle(awaiting)
                    if not item:
                        break
                    self._update_program()
                    # A wait can be long, and the definition may have changed in it.
                    ended = self._definition(read=True)
                    if ended is not None:
                        status = ended
                        break
                    self._begin_again()
                    if self._only_one(self._settings_now()) is not None:
                        self._note_choice(busy=True)
                # A kill while a voice message waited out a usage limit: no item is taken after it.
                if self._killed():
                    remove(self.kill_file)
                    self.ended_by = "kill"
                    self.say("Stopped at once, as asked, between items.", "Yellow")
                    break

                if self._short():
                    # Filled since the look, as in a long idle wait: held for at the top.
                    self.iteration -= 1
                    continue
                plan, parted = self.take_kept(item)
                if plan is None:
                    # Every account it is for blocked since the look: looked at again, and waited
                    # for at the top where no other is free.
                    self.iteration -= 1
                    self.clock.sleep(COOLDOWN)
                    continue
                kind, route = plan.kind, plan.route
                # Picked again at the stage sessions on the same model left it at, an item would get
                # the same session again - once more is allowed, as a session may say what the next
                # should finish.
                times = self.repeats(item["handle"], item.get("stage"), route["model"])
                if times >= self._s("repeatUpTo"):
                    self.say(f"{item['handle']} is still at {item.get('stage')} after {times} sessions on {called(route)} left it there. Stopping, for the owner to look.", "Red")
                    status = 1
                    break

            self.say(f" {item['handle']} - {item.get('title')}", "Cyan")
            self.say(f"  {kind}, at {item.get('stage')}, complexity {item.get('complexity')}: {route_name(route)}", "Cyan")

            if resumed is not None:
                session_id, self.scratch = resumed.session, resumed.scratch
            elif parted is not None:
                session_id, self.scratch = parted["session"], Path(parted["scratch"])
            else:
                session_id = str(uuid.uuid4())
                self.scratch = self.scratch_of(session_id)
            self.scratch.mkdir(parents=True, exist_ok=True)
            self.before_pick = self.account.name
            self.session_context = parted["context"] if parted is not None else 0
            from_ = None
            chained = 0
            stopping = False
            # The route of the item in hand; `route` stays the one the session began on, so that an
            # effort raised for one item is not carried to the next.
            on = route
            while True:
                if not self.invoke_item(item, kind, on, session_id, from_, resumed, parted is not None):
                    stopping = True
                    break
                resumed = parted = None
                # Going on, in the same session, to the item it asked for - on the model it has,
                # since another could not carry its cache.
                going = self.next_in_session(route, chained)
                if not going:
                    break
                self.iteration += 1
                chained += 1
                from_ = item["handle"]
                item, on = going
                kind = kind_of(item)
                self.out("")
                self.say(f" {item['handle']} - {item.get('title')}", "Cyan")
                self.say(f"  {kind}, at {item.get('stage')}, in the same session, as it asked, on {route_name(on)} (item {self.iteration})", "Cyan")
            # Not between a triage and its build, which may share what the first one started.
            self._end_left("the session", self.scratch)
            if stopping and self.out_of_room:
                # Its session is taken up again at the top, once there is room.
                self.out_of_room = False
                self.clock.sleep(COOLDOWN)
                continue
            if stopping and self.wait_login:
                # The same, on another account or once a person has signed in.
                self.wait_login = False
                self.clock.sleep(COOLDOWN)
                continue
            if stopping:
                status = 0 if self._stopped_cleanly() else 1
                break
            self._leave_session(session_id)
            self.usage_line()
            # A brief pause between clean iterations.
            self.clock.sleep(COOLDOWN)

        if self.moving_to and status == 0:
            self._hand_over()
        self.say(f"Loop finished; its sessions came to {spent_text(self.run_cost, self.run_unpriced)}.", "Green")
        self.usage_line()
        return status

    def _newer(self) -> str | None:
        """The newer build this run should move to, or None (build.newer_build). A run in a terminal
        is told of it once, and goes on: only one the runner started can be started again unseen."""
        try:
            newer = build.newer_build()
        except OSError:
            return None
        if not newer:
            return None
        if not self.managed:
            if newer != self.told_newer:
                self.told_newer = newer
                self.say(f" A newer build, {newer}, is in place: this run goes on as it is, and its next start is on it.", "DarkYellow")
            return None
        return newer

    def _move_to_newer(self) -> bool:
        """Whether the run ends here to move to a newer build: it says so, and the end of `_loop`
        hands its start over (`_hand_over`). Ended so, with "update", a loop whose handover failed
        is one `serve` starting starts again (runner.COME_BACK_AFTER)."""
        newer = self._newer()
        if not newer:
            return False
        self.moving_to = newer
        self.ended_by = "update"
        self.say(f" A newer build, {newer}, is in place: ending here, to start again on it.", "Green")
        return True

    def _hand_over(self) -> None:
        """Starts `agentloop start <loop> --after <this pid>` on the new build, detached as the
        runner starts a loop, so that it outlives this run: it waits for this run to end and let go
        of its lock and output, then starts the loop, and the page says it moved. What it prints
        goes to handover.log beside the loop's output."""
        # runner imports this module, so it is imported only here.
        from agentloop import runner

        why = f"moved to build {self.moving_to}"
        argv = [*runner.app_command(), "start", self.loop.name, "--after", str(os.getpid()), "--why", why]
        try:
            with open(self.loop_dir / "handover.log", "wb") as out, open(os.devnull, "rb") as nothing:
                for options in runner._detached():
                    try:
                        subprocess.Popen(argv, stdin=nothing, stdout=out, stderr=subprocess.STDOUT,
                                         cwd=self.loop_dir, close_fds=True, **options)
                    except OSError:
                        # A job that does not allow breaking away refuses the start: the next way.
                        continue
                    self.say(f" Handed the start over to build {self.moving_to}: the loop starts again on it once this run has ended.", "Green")
                    return
        except OSError:
            pass
        self.say(" The start could not be handed over to the new build: serve starts the loop again as it starts, or start it by hand.", "DarkYellow")

    def _auto_start(self) -> bool:
        """Whether the loop waits for work when the queue is empty, rather than ending. Read from
        the settings each time, since the page's toggle reaches a loop already running; settings
        that cannot be read just now leave it as it was."""
        try:
            machine = config.load_machine()
            found = machine.settings.loop(self.loop.name)
            if found is not None:
                current = config.loop_settings(machine, found)
                self.settings["autoStart"] = current["autoStart"]
                self.settings["autoStartMinutes"] = current["autoStartMinutes"]
        except (config.ConfigError, OSError):
            pass
        return bool(self._s("autoStart"))

    def _say_tagged(self, answer: dict) -> None:
        held = len(answer.get("tagged") or [])
        if held:
            by = kept_reasons((answer.get("taggedBy") or {}).values())
            kept = f"{'its' if held == 1 else 'their'} {' and '.join(REASONS[what] for what in by)}"
            said = " and ".join({"tags": "this loop's accountTags", "level": f"the table of what {self.worker.name}'s work runs on"}[what] for what in by)
            one = self._only_one(self._settings_now())
            self.say(f" {'1 item is' if held == 1 else f'{held} items are'} free, but "
                     + (f"kept by {kept} from {one.name if one else 'every account free now'}, as {said} say{'s' if by == ['level'] else ''}." if by
                        else "no account is free now."), "Cyan")

    def _idle(self, awaiting: list[str] | None = None) -> dict | None:
        """Waits, spending no session, until `tracker.py next` offers an item, and returns it; None
        when a stop, a kill or the toggle turned off ends the wait. New items, and the owner's
        answers to items flagged asked, are what free it. A failed
        look is tried again at the next: a server away for a moment is no reason to end a loop that
        has nothing to do. The script has nothing like this; it ends on the signal.

        It looks every `autoStartMinutes`, and also once the tracker has changed and then been
        still for `SETTLE_SECONDS`, heard through the server's watch stream (item instant-auto):
        a burst of edits is one look, and an item is not triaged while the owner is still writing
        it. The set times stay, for a stream that cannot be heard, and for an item freed by one in
        another project's tracker, which this one's stream does not tell of.

        `awaiting` names the blocked accounts the items left are for, by their tags and the work they are (`_awaiting`):
        it looks as soon as one is free too, and, with Auto start off, ends once none is awaited."""

        def wait() -> float:
            seconds = float(self._s("autoStartMinutes")) * 60
            at = self.clock.now() + seconds
            self._status(state="idle", until=datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds"), limit=None)
            return at

        self.say(f" {'Nothing to work now' if awaiting else 'Nothing to work'}: looking again every {figure(self._s('autoStartMinutes'))} minutes, and as the tracker changes.", "Cyan")
        self._status(item=None, title=None, kind=None, session=None, watching=False)
        # Waiting for work does not count as being at work on the account (choose.py).
        self._note_choice(busy=False)
        look_at = wait()
        failing = False
        heard: list[str] = []
        # On the bench before the stream is opened: the sit is then the version it opens on, not a
        # change that would make this loop look again. Another idle loop's sit or leave is a change
        # it hears - one look, which writes nothing, so loops cannot set each other off.
        self.bench("sit")
        watcher = self._watcher(heard.append)
        # The count of changes looked at, and the one heard last with when it was first seen.
        looked, counted, since = 0, 0, self.clock.now()
        try:
            while True:
                if self.kill_file.exists():
                    remove(self.kill_file)
                    self.ended_by = "kill"
                    self.say("Stopped at once, as asked, while idle.", "Yellow")
                    return None
                if self.stop_file.exists():
                    remove(self.stop_file)
                    self.ended_by = "stop"
                    self.say("Stopping as asked.", "Green")
                    return None
                if not self._auto_start() and not awaiting:
                    self.ended_by = "autoOff"
                    self.say("Auto-start was turned off. Stopping.", "Green")
                    return None
                if self.update_looked is None or self.clock.now() - self.update_looked >= UPDATE_SECONDS:
                    self.update_looked = self.clock.now()
                    if self._move_to_newer():
                        return None
                while heard:
                    self.say(heard.pop(0), "DarkYellow")
                if bool(self.status.get("watching")) != watcher.watching:
                    self._status(watching=watcher.watching)
                if watcher.changes != counted:
                    counted, since = watcher.changes, self.clock.now()
                if counted != looked and self.clock.now() - since >= SETTLE_SECONDS:
                    look_at = self.clock.now()
                # Not after a look that failed, which would then be made again at every turn.
                if awaiting and not failing and self._newly_free():
                    look_at = self.clock.now()
                if self.clock.now() >= look_at:
                    looked = counted
                    if self.lock:
                        self.lock.retake()
                    # What changed may be an item a person moved to testing.
                    self.finish_tested()
                    item = self.hear(self.spawn_due(self.read_next()))
                    if item and not item.get("signal"):
                        self._status(state="running", until=None, watching=False, awaiting=[], awaitingBy=[])
                        return item
                    if item:
                        was, awaiting = awaiting, self._awaiting(item)
                        if was and not awaiting and not self._auto_start():
                            self.ended_by = "empty"
                            self.say(item["signal"], "Green")
                            return None
                    if not item and not failing:
                        self.say("tracker.py could not say what comes next. Trying again at the next look.", "DarkYellow")
                    failing = not item
                    look_at = wait()
                self.clock.sleep(usage.POLL_SECONDS)
        finally:
            watcher.stop()
            self.watcher = None
            self._status(watching=False)
            # Off the bench however the wait ends: work found, a stop, a kill, the toggle, an error.
            self.bench("leave")

    def _transcribe_only(self) -> int:
        """The run of a loop that only transcribes (item transcribe-only): `hear` at once, and then
        as `_idle` looks - every `autoStartMinutes`, and once the tracker has changed and settled -
        whatever `autoStart` says, until a stop or a kill, or a newer build to move to. What `next`
        offers is never taken: no item is planned, claimed for work or committed, and nothing in the
        repositories is touched, so no setup script, Brewfile or definition to accept is waited on.
        It takes no seat on the bench, which says who waits for work. Its accounts' limits still hold
        it, since each transcript's clean-up call is on the voice route, and a usage limit that
        stops that call is waited out in it (`wait_limit`). 0 however it ends; a look
        that fails is tried again at the next."""
        self.say(f" Transcribing only: voice messages on {self.project}'s items are transcribed as they come, "
                 f"and no item is taken into work. Looking every {figure(self._s('autoStartMinutes'))} minutes, "
                 "and as the tracker changes.", "Cyan")
        self._status(item=None, title=None, kind=None, session=None, watching=False)
        # A seat a run of this loop left in a wait for work, before it was set to only transcribe.
        self._clear_seat()
        heard: list[str] = []
        watcher = self._watcher(heard.append)
        look_at = self.clock.now()
        failing = False
        looked, counted, since = 0, 0, self.clock.now()
        try:
            while True:
                if self.kill_file.exists():
                    remove(self.kill_file)
                    self.ended_by = "kill"
                    self.say("Stopped at once, as asked.", "Yellow")
                    return 0
                if self.stop_file.exists():
                    remove(self.stop_file)
                    self.ended_by = "stop"
                    self.say("Stopping as asked.", "Green")
                    return 0
                if self.update_looked is None or self.clock.now() - self.update_looked >= UPDATE_SECONDS:
                    self.update_looked = self.clock.now()
                    if self._move_to_newer():
                        return 0
                while heard:
                    self.say(heard.pop(0), "DarkYellow")
                if bool(self.status.get("watching")) != watcher.watching:
                    self._status(watching=watcher.watching)
                if watcher.changes != counted:
                    counted, since = watcher.changes, self.clock.now()
                if counted != looked and self.clock.now() - since >= SETTLE_SECONDS:
                    look_at = self.clock.now()
                if self.clock.now() >= look_at:
                    looked = counted
                    if self.lock:
                        self.lock.retake()
                    self._pause()
                    if self.ended_by in ("stop", "kill"):
                        # Asked while paused at an account's limit.
                        return 0
                    self._status(state="running", until=None)
                    answer = self.hear(self.spawn_due(self.read_next()))
                    if not answer and not failing:
                        self.say("tracker.py could not say what waits to be transcribed. Trying again at the next look.", "DarkYellow")
                    failing = not answer
                    look_at = self.clock.now() + float(self._s("autoStartMinutes")) * 60
                    self._status(state="idle", until=datetime.fromtimestamp(look_at).astimezone().isoformat(timespec="seconds"),
                                 limit=None)
                self.clock.sleep(usage.POLL_SECONDS)
        finally:
            watcher.stop()
            self.watcher = None
            self._status(watching=False)

    def seat(self) -> str:
        """The loop's seat on the bench, as `tracker.py bench --loop` takes it: the machine and the
        loop. tracker.py puts the account the key signs in as before it, so that each loop anywhere
        has one seat."""
        return f"{socket.gethostname()}/{self.loop.name}"

    def bench(self, action: str) -> bool:
        """`tracker.py bench sit` or `leave`, for the seat. Only for the page, so a failure is
        said once a run and never stops the loop."""
        done = self._tracker("bench", action, "--loop", self.seat())
        if done.returncode == 0:
            return True
        if not self.bench_failed:
            self.bench_failed = True
            self.say(" The loop's seat on the tracker's bench could not be written; it waits all the same.", "DarkYellow")
        return False

    def _clear_seat(self) -> None:
        """Once a run, as it first reads the tracker: the seat a run of this loop that was killed
        in its wait left behind, given up, since no `finally` of that run did."""
        if not self.bench_cleared:
            self.bench_cleared = True
            self.bench("leave")

    def _watcher(self, say: Callable[[str], None]) -> watch.Watcher:
        """The stream of the tracker the loop works, opened for one wait, on the server and with
        the key tracker.py is given."""
        self.watcher = watch.Watcher(str(self.overseer["server"]), config.expand(self.overseer["keyFile"]), self.tracker, say)
        self.watcher.start()
        return self.watcher

    def _begin_again(self) -> None:
        """After a wait, as a run begun now would: its items counted from the first, nothing held
        against an item from before the wait, which the owner may have sent back since. The logs
        are named by the run's start and the item's number, so that has to move on too."""
        self.started_at = datetime.fromtimestamp(self.clock.now()).strftime("%Y%m%d-%H%M%S")
        self.iteration = 1
        self.seen = {}
        self.say("----------------------------------------", "Yellow")
        self.say(f" Work has come up. Iteration 1...", "Yellow")
        self.say("----------------------------------------", "Yellow")

    # A changed definition (item doc-change). The script has nothing like it: its projects are
    # files on the PC it runs on, read once.

    def _accept_mode(self) -> str:
        """acceptDefinition, read from the settings each time as `_auto_start` reads its toggle, so
        that a change on the page reaches a loop already running."""
        try:
            machine = config.load_machine()
            found = machine.settings.loop(self.loop.name)
            if found is not None:
                return config.accept_mode(machine, found)
        except (config.ConfigError, OSError):
            pass
        return self.settings.get("acceptDefinition", "auto")

    # The project's setup script (item project-setup). The script has nothing like it: its machine
    # had the tools already.

    def _setup_mode(self) -> str:
        """setup, read from the settings each time, as `_accept_mode` reads acceptDefinition."""
        try:
            machine = config.load_machine()
            found = machine.settings.loop(self.loop.name)
            if found is not None:
                return config.setup_mode(machine, found)
        except (config.ConfigError, OSError):
            pass
        return self.settings.get("setup", "auto")

    def _setup(self) -> int | None:
        """Before a session: the setup script the accepted definition names for this system, run
        when it has not run for this script, or last failed, or was asked to run again; and what it
        left for the sessions, read. None to go on; 1 when it failed, with the end of its output
        said, for the person to put right before the loop starts again."""
        tool = config.setup_tool(self.project_def.raw)
        if tool is None or self.project_def.files is None or self._setup_mode() == "off":
            if self.project_env is not None:
                self.project_env = None
                self._write_system()
            return None
        script = self.project_def.files / "tools" / tool["file"]
        try:
            if setup.due(self.project, tool, self.repos):
                self.say(f" Setting up {self.project}'s tools: {tool['file']}, in {_slashes(setup.env_dir(self.project))}.", "Cyan")
                self._status(state="setting-up")
                found = setup.run(self.project, script, tool, lambda line: self.say(f"  {line}", "DarkGray"),
                                  on_start=self._setup_started, repos=self.repos)
                self.say(f" {self.project} is set up.", "Green")
                self._status(state="running")
            elif self.project_env is None:
                found = setup.session_env(self.project)
            else:
                return None
        except (setup.SetupError, OSError) as error:
            # An OSError is the project's folder or its record not written: its type only, for
            # its message names paths.
            if isinstance(error, OSError):
                error = f"its folder could not be written ({type(error).__name__})"
            self.say(f" {self.project}'s setup failed: {error}. No session runs until it succeeds: put it right, then "
                     f"start the loop again, or use Rerun setup on the page (agentloop setup {self.loop.name} --again).", "Red")
            return 1
        finally:
            remove(self.state_file)
        self.project_env = found
        self._write_system()
        return None

    def _setup_alone(self) -> int:
        """A run that sets the project up and ends: 0 when it is set up, or has nothing to set up."""
        tool = config.setup_tool(self.project_def.raw)
        if tool is None:
            self.say(f" {self.project}'s definition names no setup script for this system: nothing to set up.", "Green")
            return 0
        if self._setup_mode() == "off":
            self.say(f" The loop {self.loop.name} has setup off: its machine has the tools already. Nothing was run.", "Yellow")
            return 0
        if self.again:
            setup.forget(self.project)
        elif not setup.due(self.project, tool, self.repos):
            self.say(f" {self.project} is set up already, by this {tool['file']}.", "Green")
            return 0
        # As before a session: the Brewfile's tools are there before the script that may use them.
        return self._brew() or self._setup() or 0

    def _brew(self) -> int | None:
        """Before a session, where Homebrew is on (item brew-tools): what the first repository's
        Brewfile lists and is not installed yet, installed. None to go on; 1 when brew failed."""
        file = brew.brewfile(self.workdir)
        if not brew.enabled() or not file.is_file():
            return None
        try:
            if brew.satisfied(file):
                return None
            self.say(f" Installing what {_slashes(file)} lists, with Homebrew.", "Cyan")
            self._status(state="setting-up")
            brew.install(file, lambda line: self.say(f"  {line}", "DarkGray"), on_start=self._setup_started)
            self.say(f" {self.project}'s Brewfile is installed.", "Green")
            self._status(state="running")
        except (brew.BrewError, OSError) as error:
            if isinstance(error, OSError):
                error = type(error).__name__
            self.say(f" Installing {self.project}'s Brewfile failed: {error}. No session runs until it succeeds: put "
                     "the Brewfile right, then start the loop again.", "Red")
            return 1
        finally:
            remove(self.state_file)
        return None

    def _update_program(self) -> None:
        """Before an item: a newer version of the program this loop's sessions run on, when it is
        time to look for one and no session is on it (cliupdate.py). It keeps no loop from going on."""
        if self.stop_file.exists() or self.kill_file.exists():
            return
        cliupdate.update(self.program, self.engine.program, lambda line: self.say(f" {line}", "DarkGray"),
                         on_start=self._setup_started, stopped=self.kill_file.exists)

    def _setup_started(self, process: subprocess.Popen | None) -> None:
        """running.json for the setup script, as for a session's claude, so that a kill ends it at once.
        None once a command of an update has ended, whose pid may soon be another program's."""
        write_json(self.state_file, {"pid": os.getpid(), "child": process.pid if process else None, "session": None, "item": None, "resume": None})

    def _stop_asked(self, where: str) -> bool:
        """A stop or a kill asked while the loop waits on something other than a session."""
        if self.kill_file.exists():
            remove(self.kill_file)
            self.ended_by = "kill"
            self.say(f"Stopped at once, as asked, while {where}.", "Yellow")
            return True
        if self.stop_file.exists():
            remove(self.stop_file)
            self.ended_by = "stop"
            self.say("Stopping as asked.", "Green")
            return True
        return False

    def _definition(self, read: bool) -> int | None:
        """Between sessions, a loop on a tracker: with `read`, whether its definition has changed -
        a 304 from the server while the document has not - and, when it has, the change settled
        (`definition.settle`). Under "auto" the run goes on with the new definition; under "ask",
        or with a change already waiting from before, it runs no session until the change is
        accepted. None to go on; else the run's exit, as `_loop` ends with it. A server that
        cannot be reached is no change: the run goes on with what it has, and says so once."""
        tracker = self.loop.tracker
        if read:
            server, key = str(self.overseer["server"]), config.expand(self.overseer["keyFile"])
            raw = None
            try:
                changed, tag = definition.source_tag(server, key, tracker, self.definition_tag)
                if changed or tag is None:
                    raw = definition.fetch(server, key, tracker)
                    # Its tools fetched with it, before it is kept (item tools-fetch).
                    settled = definition.settle(self.loop_dir, tracker, raw, self._accept_mode(),
                                                definition.file_getter(server, key, tracker))
            except definition.Unreachable as why:
                raw = None
                if not self.definition_away:
                    self.say(f" {self.project}'s definition could not be read ({why}); going on with the one this run has.", "DarkYellow")
                self.definition_away = True
            except config.ConfigError as error:
                self.say(f"{error}. Stopping, for the definition to be put right on the server.", "Red")
                return 1
            else:
                self.definition_away = False
                self.definition_tag = tag
            if raw is not None:
                if settled in ("changed", "first") and definition.version(raw) != self.project_def.version:
                    self.say(f" {self.project}'s definition has changed, and this run goes on with the new one (acceptDefinition is auto). "
                             f"agentloop show-definition {self.loop.name} shows what changed.", "DarkYellow")
                    return self._take(raw)
        if definition.pending(self.loop_dir, tracker) is not None:
            return self._hold()
        return None

    def _hold(self) -> int | None:
        """Runs no session while a changed definition waits to be accepted - on the page, or with
        `agentloop accept` - then goes on with it. A stop or a kill still ends the wait."""
        self.say(f" {self.project}'s definition has changed since this loop accepted it. No session runs until the change is accepted, "
                 f"on the page or with agentloop accept {self.loop.name}; agentloop show-definition {self.loop.name} shows what changed.", "Yellow")
        self._status(state="held", heldFor=None, item=None, title=None, kind=None, session=None, until=None, limit=None)
        while True:
            if self._stop_asked("held"):
                return 0
            if definition.pending(self.loop_dir, self.loop.tracker) is None:
                held = definition.kept(self.loop_dir, self.loop.tracker)
                if held is None:
                    self.say("The definition this loop accepted is gone from its folder. Stopping.", "Red")
                    return 1
                self.say(" The change was accepted; going on with it.", "Green")
                return self._take(held["definition"])
            self.clock.sleep(usage.POLL_SECONDS)

    # A session cut off before its commit (item smart-resume)

    def _read_interrupted(self) -> dict | None:
        return read_record(self.interrupted_file)

    def _write_interrupted(self, record: dict) -> None:
        self._when_room(lambda: write_json(self.interrupted_file, record), "which session is at work")

    def _mark_interrupted(self, outcome: str) -> None:
        """The record of the session at work, noted as ended without its commit and with its line
        in attempts.jsonl written already."""
        record = self._read_interrupted()
        if record is not None:
            self._write_interrupted(dict(record, ended=outcome))

    @staticmethod
    def resumes_of(resumed: Resume | None) -> int:
        return resumed.resumes if resumed is not None else 0

    def take_interrupted(self) -> Resume | None:
        """The session the last run left in interrupted.json, cut off - its process ended under it,
        killed, failed or stopped by the agent - before its commit, to be taken up before any item
        is picked: carried on under its own id when its engine saved it on this account and no
        person asked for a new session instead (`mark_fresh`, item start-afresh), else begun again
        on its item, its changes said to be the item's and given what the first one said and its log.
        Either way its commit is reckoned from the snapshot taken before the cut-off session, so
        what it changed is committed as the session's own and not left as the owner's.

        None when there is none, or the loop does not go on with it: the item closed, freed in the
        tracker or worked by another loop, taken up `resumeUpTo` times already - which does not
        count against a new session a person asked for - or, where a new session is needed, held for
        a person. Its changes are then put on a branch, out of the working tree (`give_up_interrupted`).
        A tracker that cannot be read is waited for: the item is this loop's, and no other is begun
        before it (item held-items). A stop or a kill ends that wait, and sets `wait_ended`. The
        script has nothing like it: it never knows a session was cut off."""
        self.wait_ended = False
        record = self._read_interrupted()
        if record is None:
            if self.interrupted_file.exists():
                self.say(" interrupted.json could not be read, and is let go of.", "DarkYellow")
                remove(self.interrupted_file)
            return None
        try:
            handle = str(record["item"])
            kind = str(record["kind"])
            route = dict(record["route"])
            old_session = str(record["session"])
            before = commits.snapshot_from(record["before"])
            # Empty for a session on Codex's own default.
            if not isinstance(route.get("model"), str):
                raise ValueError("no model")
        except (KeyError, TypeError, ValueError):
            self.say(" interrupted.json does not say which session was cut off, and is let go of.", "DarkYellow")
            remove(self.interrupted_file)
            return None
        fresh = bool(record.get("fresh"))
        # On the account it ran on, unless that one may not be used now: a new session on another, given
        # the first one's work, rather than wait for it. A new session needs no transcript, and is
        # picked for as any is.
        ran_on = str(record.get("accountName") or record.get("worker") or "")
        blocked = None if fresh or not ran_on else self._go_back(ran_on, f"the cut-off session on {handle}")
        now = self._show_waiting(handle)
        if now is None:
            return None
        picked = dict(now, handle=handle, stage=record.get("stage") or now.get("stage"))
        # The cut-off session's own line in attempts.jsonl, which its run never wrote; a session
        # that ended killed or failed has one already.
        if not record.get("ended"):
            self.phase = Phase()
            self.commits = []
            self.went_on_from = None
            self.add_attempt(picked, kind, route, old_session, "interrupted", now)
            record["ended"] = "killed" if record.get("killed") else "interrupted"
            self._write_interrupted(record)
        files = commits.since(before, self.repos, own=self._own())
        # A new session a person asked for is counted from the start again.
        resumes = 0 if fresh else takes_of(record)

        def not_taken(why: str, **how) -> None:
            if not self.give_up_interrupted(handle, why, now, files, **how):
                self.wait_ended = True

        if now.get("gone"):
            return not_taken("the item is no longer in the tracker", theirs=True)
        if now.get("closed"):
            return not_taken("it is closed", theirs=True)
        has = self._who_has(handle, now)
        if has is not None:
            return not_taken(f"the loop {has} is working on it" if has else "another loop is working on it", theirs=True)
        if record.get("marked") and str(now.get("working")).lower() != "true":
            return not_taken("the item was freed in the tracker", theirs=True, hand_over=True)
        if not fresh and resumes >= int(self._s("resumeUpTo")):
            return not_taken(f"it has been taken up {resumes} {'time' if resumes == 1 else 'times'} already (resumeUpTo)", hand_over=True, ask=True)
        now = dict(now, discuss="discuss" in _flags(now))
        logs = [str(log) for log in record.get("logs") or []]
        handed = record.get("handed") if isinstance(record.get("handed"), dict) else None
        scratch = Path(record["scratch"]) if record.get("scratch") else self.scratch_of(old_session)
        if not fresh and blocked is None and self.engine.find_transcript(old_session, self.account_folder):
            # The same session carried on, whatever has become of its item since: it is finishing
            # what it began, and its prompt says to move nothing again if it is done.
            self.say(f" {handle}: its session was cut off before its commit ({record.get('ended')}, begun {record.get('started')}); carrying it on.", "Yellow")
            return Resume(picked, kind, route, old_session, "resume", True, before, scratch, files, resumes + 1, logs=logs, handed=handed)
        # Nothing to carry on, or not wanted: a new session on the item, and never on one now held
        # for a person, or waiting for another.
        because = ("a new session was asked for in its place" if fresh
                   else f"it ran on {ran_on}, which {blocked}" if blocked
                   else f"{self.engine.name} never saved its session")
        done = now.get("stage") not in ("filed", "planning", "ready") and not now.get("discuss")
        # One its own session moved on to testing is seen to its commit; at any other stage, the
        # item waits for something.
        if not _free(now) or done and now.get("stage") != "testing":
            return not_taken(f"{because}, and the item is at {now.get('stage')}"
                             f"{', flagged ' + ', '.join(_flags(now)) if _flags(now) else ''} now, where no new session may take it", hand_over=True)
        # Planned as the queue would plan it - or, at testing, as it was when the first one took it.
        planned = dict(now, stage=record.get("stage") or "ready") if done else now
        while (plan := self.pick_for(planned)) is None:
            if not self._choices(row_of(planned)):
                return not_taken(f"{because}, and {self.worker.name} takes no such item now", hand_over=True)
            if self._wait_for_any((row_of(planned),)) is not None:
                self.wait_ended = True
                return None
            self.clock.sleep(COOLDOWN)
        elsewhere = ran_on if not fresh and ran_on and ran_on != self.account.name else None
        new_session = str(uuid.uuid4())
        self.say(f" {handle}: its session was cut off before its commit ({record.get('ended')}), and {because}; a new session takes it up.", "Yellow")
        # The mark, if any, stays until the new session writes a record of its own.
        return Resume(now, plan.kind, plan.route, new_session, plan.kind, False, before,
                      self.scratch_of(new_session), files, resumes + 1, fresh, logs, elsewhere, handed)

    def _go_back(self, name: str, what: str) -> str | None:
        """The run on the account a session ran on, to carry it on there, or why not, as the end of a
        sentence about the account. The loop's only one is waited on before, and gone back to
        whatever its limits."""
        settings = self._settings_now()
        account = settings.account(name)
        if account is None or name not in (settings.worker(self.worker.name) or self.worker).accounts:
            return f"is not one of {self.worker.name}'s accounts now"
        one = self._only_one(settings)
        if one is None or one.name != name:
            picked = self._pick_or_first([work.Choice(account.engine, [name], {})], take=False)
            if picked.account is None:
                return "is not free"
        if name != self.account.name:
            if not self._take_account(account):
                return "cannot be used here"
            self.say(f" Back on {name}, which {what} ran on.", "Cyan")
        self._note_choice(busy=True)
        return None

    def _show_waiting(self, handle: str) -> dict | None:
        """The item of a cut-off session as the tracker has it now, asked for until it answers: no
        other is begun meanwhile. `gone` when there is no such item any more. None when a stop or a
        kill ended the wait, and `wait_ended` is set."""
        tries = 0
        try:
            while True:
                now = self.read_tracker("show", handle, "--json")
                if now is not None:
                    return now
                if self.tracker_said.startswith("no item, topic or feature"):
                    return {"handle": handle, "gone": True}
                pause = TRACKER_PAUSES[min(tries, len(TRACKER_PAUSES) - 1)]
                tries += 1
                if tries == 1:
                    self.say(f" A session on {handle} was cut off before its commit, and the tracker cannot be read now{f': {self.tracker_said}' if self.tracker_said else ''}. "
                             "It is asked again until it can; no other item is begun before it.", "DarkYellow")
                    self._status(state="held", heldFor="tracker", heldWhy=f"waiting for the tracker, to go on with {handle}")
                for _ in range(max(1, int(pause / usage.POLL_SECONDS))):
                    if self._stop_asked("waiting for the tracker"):
                        self.wait_ended = True
                        return None
                    self.clock.sleep(usage.POLL_SECONDS)
        finally:
            if self.status.get("heldFor") == "tracker":
                self._status(state="running", heldFor=None, heldWhy=None)

    def _who_has(self, handle: str, now: dict) -> str | None:
        """The loop other than this that has the item now, "" when it is not known which, or None:
        as the tracker says, or, where its template does not name the loop, as the other loops of
        this machine say themselves."""
        if str(now.get("working")).lower() != "true":
            return None
        by = str(now.get("loop") or "")
        if by:
            return None if by == self._name() else by
        for path in sorted(self.loop_dir.parent.glob("*/claims.json")):
            if path.parent != self.loop_dir and handle in held_left(path.parent):
                return path.parent.name
        return None

    def give_up_interrupted(self, handle: str, why: str, item: dict | None, files: dict | None = None, *,
                            theirs: bool = False, hand_over: bool = False, ask: bool = False) -> bool:
        """A cut-off session the loop does not go on with (item held-items): its changes put on a
        branch, out of the working tree, so that the next item begins on a clean one; the item let
        go of, unless it is another's (`theirs`); and with `hand_over` the work kept for whichever
        loop takes the item next. With `ask` the item is flagged asked too, for a person to say what
        becomes of it. False when a stop ended the wait for the branch to be made."""
        record = self._read_interrupted() or {"item": handle}
        told = False
        while True:
            try:
                asides = unfinished.put_aside(self.project, self._name() or "a loop", dict(record, item=handle), why, hand_over=hand_over, own=self._own())
                break
            except (commits.NotSetAside, Held, OSError) as error:
                if isinstance(error, OSError) and not disk.is_full(error):
                    raise
                if not told:
                    told = True
                    self.say(f" The unfinished changes on {handle} could not be put on a branch: {error}. Trying again until they are; no item is begun before.", "Red")
                    self._status(state="held", heldFor="aside", heldWhy=f"the unfinished changes on {handle} cannot be put on a branch: {error}")
                for _ in range(max(1, int(60 / usage.POLL_SECONDS))):
                    if self._stop_asked("putting unfinished changes on a branch"):
                        return False
                    self.clock.sleep(usage.POLL_SECONDS)
        if told:
            self._status(state="running", heldFor=None, heldWhy=None)
        names = unfinished.files_of(asides)
        self.say(f" The session cut off on {handle} is not taken up: {why}."
                 + (f" Its changes are on {unfinished_places(asides)}: {', '.join(names)}." if names else " It left no changes."), "DarkYellow")
        stuck = [f"{aside.repo.name}/{path}" for aside in asides for path in aside.stuck]
        if stuck:
            self.say(f" These could not be taken out of the working tree, as a program has them open: {', '.join(stuck)}.", "Red")
        remove(self.interrupted_file)
        self.held = {*self.held} - {handle}
        open_ = item is not None and not item.get("closed") and not item.get("gone")
        # Before the item is let go of, so that no loop takes it in between. Nothing is said after a
        # question, whose answer by a click has to be on the last comment.
        if open_ and ask and self._ask_unfinished(handle, why, asides):
            pass
        elif open_ and names and "asked" not in _flags(item):
            self._note(handle, "cut-off.md", unfinished_note(self._name() or "a loop", why, asides, hand_over), "The unfinished work")
        if theirs and handle in self.claimed:
            self.claimed.discard(handle)
            self._write_claims()
        elif not theirs:
            self.claimed.add(handle)
            self.release(handle)
        return True

    def _note(self, handle: str, name: str, text: str, what: str, *command: str) -> bool:
        """A comment on an item, or with `command` another of tracker.py's that takes a text."""
        folder = self.scratch or self.loop_dir
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_text(text, encoding="utf-8")
        args = (*(command or ("note",)), handle, f"@{_slashes(path)}")
        done = self.tracker_for(handle, *args) if command else self._tracker(*args)
        if done.returncode != 0:
            said = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip().splitlines()
            self.say(f"  {what} could not be noted on {handle}: {said[-1] if said else 'no reason given'}", "DarkYellow")
        return done.returncode == 0

    def _ask_unfinished(self, handle: str, why: str, asides: list[commits.Aside]) -> bool:
        """The item of a session cut off too many times, flagged for a person to say what becomes of it."""
        text = "\n".join([
            f"**This item's sessions keep ending before their commit.** {why[0].upper()}{why[1:]}, so the loop {self._name() or ''} goes on with other items. ".rstrip(),
            "", unfinished_lines(asides) or "The last one left no changes.", "",
            "**What should happen?**", "",
            "- ( ) Go on from that work (recommended): the next session on this item is given it, on this machine",
            "- ( ) Start again: the next session leaves that work out",
            "- ( ) Nothing for now: I will change the item first", "",
            "For the session that reads the answer: the loop has put the earlier changes in your working tree if it could, and says so. "
            "**Go on** needs nothing else. **Start again:** take those changes out of the working tree first. "
            "**Nothing for now:** change nothing, and ask here what is to change, unless the item says it by now.",
        ])
        return self._note(handle, "cut-off.md", text, "The question", "ask-unpushed")

    # The session that split an item, kept until its parts are done (item split-resume)

    def _kept_sessions(self) -> dict[str, dict]:
        """The sessions kept, by the handle of the item each is kept for. One whose record does not
        say what carrying it on takes is left out."""
        def whole(r) -> bool:
            return (isinstance(r, dict) and all(isinstance(r.get(key), str) and r[key] for key in ("session", "scratch", "accountName"))
                    and r.get("engine") in engine.ENGINES and isinstance(r.get("route"), dict) and isinstance(r["route"].get("model"), str)
                    and all(isinstance(r.get(key), (int, float)) for key in ("context", "at", "sessions")))

        def named(r):
            # A record of an older build has its account's name under `worker`.
            return {"accountName": r.get("worker"), **r} if isinstance(r, dict) else r

        return {handle: r for handle, given in (read_record(kept_sessions_path(self.loop_dir)) or {}).items() if whole(r := named(given))}

    def _write_kept(self, records: dict[str, dict]) -> None:
        path = kept_sessions_path(self.loop_dir)
        if records:
            self._when_room(lambda: write_json(path, records), "which sessions are kept")
        else:
            remove(path)

    def _keep_session(self, item: dict, now: dict | None, route: dict, session_id: str) -> None:
        """Notes a session whose item it leaves waiting on open parts of its own, so that it is kept
        and carried on once they are done. Before the record of the session at work goes, so that a run
        cut off in between leaves one of the two."""
        if not now or now.get("stage") not in ("planning", "ready") or not _split(now):
            return
        name = self.engine_id(session_id)
        spent = self.session_spent.get(name)
        self._write_kept({**self._kept_sessions(), item["handle"]: {
            "session": name, "accountName": self.account.name, "engine": self.engine.name, "account": self.account_folder, "route": route,
            "scratch": _slashes(self.scratch), "context": self.session_context, "at": self.clock.now(),
            # The sessions that have worked the item, this one's record included, which was written
            # after `now` was read: more of them later are another's, which this one knows nothing of.
            "sessions": _sessions_on(now) + 1,
            # What it has used, so that a later run counts only what it uses from there on.
            "spent": asdict(spent) if spent else None,
        }})

    def _leave_session(self, session_id: str) -> None:
        """What a session that ended well leaves behind, cleared (`Clear-Session`) - unless an item is
        waiting on its parts for it, when both its transcript and its scratch folder are kept."""
        name = self.engine_id(session_id)
        records = self._kept_sessions()
        waiting = [handle for handle, r in records.items() if r["session"] == name]
        if not waiting:
            session.clear_session(self.engine, name, self.scratch, self.account_folder)
            return
        # It may have gone on to other items since it was noted.
        spent = self.session_spent.get(name)
        for handle in waiting:
            records[handle].update(context=self.session_context, **({"spent": asdict(spent)} if spent else {}))
        self._write_kept(records)
        self.say(f"  The session is kept, to go on with {' and '.join(waiting)} once the parts are done.", "DarkGray")

    def _drop_kept(self, handle: str) -> None:
        """No session is kept for the item any more. The one that was is cleared, on the account it ran
        on, unless it is kept for another item too or is the one at work - or cut off - now."""
        records = self._kept_sessions()
        dropped = records.pop(handle, None)
        if dropped is None:
            return
        self._write_kept(records)
        at_work = (self._read_interrupted() or {}).get("session")
        if dropped["session"] == at_work or any(r["session"] == dropped["session"] for r in records.values()):
            return
        try:
            session.clear_session(engine.ENGINES[dropped["engine"]], dropped["session"], Path(dropped["scratch"]), dropped.get("account"))
        except OSError as error:
            # Only a file left behind: no reason to end the loop.
            self.say(f"  What the session kept for {handle} left could not all be cleared ({type(error).__name__}).", "DarkYellow")

    def _kept_too_old(self, record: dict) -> bool:
        return self.clock.now() - record["at"] > SCRATCH_DAYS * 86400

    def _worked_since(self, handle: str, record: dict) -> str | None:
        """Why the session kept for an item is of no more use, as the tracker has the item now, or
        None - also when the tracker cannot be read just now."""
        now = self.read_tracker("show", handle, "--json")
        if now is None:
            return "the item is no longer in the tracker" if self.tracker_said.startswith("no item, topic or feature") else None
        if now.get("closed"):
            return "the item is closed"
        if now.get("stage") in ("testing", "parts"):
            return f"the item is at {now['stage']}"
        if self._who_has(handle, now) is not None:
            return "another loop is working on the item"
        if _sessions_on(now) > record["sessions"]:
            return "another session has worked on the item since"
        return None

    def _look_over_kept(self) -> None:
        """Clears the sessions kept for items that will not come back to them."""
        for handle, record in self._kept_sessions().items():
            why = f"it is older than {SCRATCH_DAYS} days" if self._kept_too_old(record) else self._worked_since(handle, record)
            if why:
                self.say(f" The session kept for {handle} is let go of: {why}.", "DarkGray")
                self._drop_kept(handle)

    def take_kept(self, item: dict) -> tuple[Plan | None, dict | None]:
        """The plan for an item picked, and the record of the session that split it when that one is to
        be carried on with it, now that its parts are done: back on the account it ran on, and on the
        route `carried_route` gives it. None for a new session, as for any item, which is
        said with why where one had been kept; that one is cleared as the new one begins. No plan
        when no account the item is for is free (`pick_for`)."""
        handle = item["handle"]
        record = self._kept_sessions().get(handle)
        if record is None:
            return self.pick_for(item), None
        why = self._not_carried(item, record)
        if why is None:
            planned = self.route_here(item, best=False)
            route = carried_route(record["route"], planned) if planned is not None else None
            if planned is None:
                why = f"{self.account.name}, which it ran on, does not take the item now"
            elif route is None:
                why = f"the item is for {route_name(planned)}, and it was on {route_name(record['route'])}"
        if why is not None:
            plan = self.pick_for(item)
            if plan is not None:
                self.say(f" {handle}: the session that split it is not carried on, as {why}; a new session takes the item.", "Cyan")
            return plan, None
        self.say(f" {handle}: its parts are done; carrying on the session that split it.", "Cyan")
        if isinstance(record.get("spent"), dict):
            with contextlib.suppress(TypeError):
                self.session_spent.setdefault(record["session"], session.Spent(**record["spent"]))
        return Plan(kind_of(item), route), record

    def _not_carried(self, item: dict, record: dict) -> str | None:
        """Why the session kept for an item cannot be carried on with it, or None, with the run then on
        the account the session ran on. No account is waited for."""
        if self._kept_too_old(record):
            return f"it is older than {SCRATCH_DAYS} days"
        if record["context"] > self._s("chainContextUpTo"):
            return f"its context is {round(record['context'] / 1000)}k tokens"
        why = self._worked_since(item["handle"], record)
        if why:
            return why
        name = record["accountName"]
        takers = item.get("takers")
        if takers is not None and name not in takers:
            return f"it ran on {name}, which may not take the item now"
        on = self._settings_now().account(name)
        if on is not None and engine.of(on).name != record["engine"]:
            return f"it ran on {record['engine']}, and {name} is on {engine.of(on).name} now"
        if on is not None and not engine.of(on).find_transcript(record["session"], engine.of(on).account(on)):
            return f"{engine.of(on).name} has no transcript of it any more"
        blocked = self._go_back(name, f"the session that split {item['handle']}")
        return f"it ran on {name}, which {blocked}" if blocked else None

    # Room on the drives (item held-items)

    def scratch_of(self, session_id: str) -> Path:
        """A session's scratch folder: in the loop's own, or under `scratchDir`, which may be on a
        drive with more room."""
        return self._scratch_home() / session_id

    def _scratch_home(self) -> Path:
        placed = self._s("scratchDir")
        return config.expand(placed) / self.project / (self._name() or "loop") if placed else self.loop_dir / "scratch"

    def _scratch_homes(self) -> set[Path]:
        # Its own folder too: `scratchDir` may have been set since.
        return {self._scratch_home(), self.loop_dir / "scratch"}

    def _end_left(self, whose: str, *folders: Path) -> None:
        """Ends what a session with one of these scratch folders left running (item 9g45)."""
        # runner imports this module, so it is imported only here.
        from agentloop import runner

        ended = runner.end_left(*folders)
        if ended:
            self.say(f"  Ended what {whose} left running: {', '.join(f'{name} ({pid})' for name, pid in ended)}", "DarkYellow")

    def _clear_scratch(self) -> None:
        """The scratch folders of sessions that ended without their commit, once nobody has looked
        at them for `SCRATCH_DAYS`: a film or a build in one can be gigabytes. Never the one of the
        session to be taken up, nor of one kept for its item, which goes with it (`_drop_kept`)."""
        scratches = [(self._read_interrupted() or {}).get("scratch"), *(r["scratch"] for r in self._kept_sessions().values())]
        kept = {Path(scratch).name for scratch in scratches if scratch}
        old = self.clock.now() - SCRATCH_DAYS * 86400
        for home in self._scratch_homes():
            for folder in home.iterdir() if home.is_dir() else ():
                try:
                    uuid.UUID(folder.name)
                    last = max([folder.stat().st_mtime, *(entry.stat().st_mtime for entry in folder.iterdir())])
                except (ValueError, OSError):
                    continue
                if folder.name not in kept and last < old:
                    shutil.rmtree(folder, ignore_errors=True)

    def _drives(self) -> list[Path]:
        # The system's own temporary folder too: a session's tests and builds write there.
        return [self.loop_dir, self._scratch_home(), *self.repos, Path(tempfile.gettempdir())]

    def _short(self) -> list[tuple[str, float]]:
        return disk.short(self._drives(), float(self._s("minFreeGB")))

    def _out_of_room(self, said: str) -> bool:
        """Whether something failed for want of room: it says so, or a drive has next to none now."""
        return disk.says_full(said) or bool(disk.short(self._drives(), ROOM_GONE))

    def _space_hold(self) -> int | None:
        """Begins no item, and takes up no session, while a drive the loop writes to is short of
        room (`minFreeGB`): one that fills up in the middle of a session costs the session. None to
        go on; 0 when a stop or a kill ended the wait."""
        short = self._short()
        if not short:
            return None
        said = None
        while short:
            why = " and ".join(f"{drive} has {free} GB free" for drive, free in short)
            if said is None:
                self.say(f" {why}: too little to begin on (minFreeGB). The loop goes on by itself once there is room.", "Yellow")
            if why != said:
                said = why
                self._status(state="held", heldFor="space", heldWhy=f"waiting for room on the drive: {why}", item=None, title=None, kind=None,
                             session=None, until=None, limit=None)
            if self._stop_asked("waiting for room on the drive"):
                return 0
            self.clock.sleep(usage.POLL_SECONDS)
            short = self._short()
        self.say(" There is room again; going on.", "Green")
        self._status(state="running", heldFor=None, heldWhy=None)
        return None

    # An account to be signed in to again (item signed-out)

    def _login_lost(self) -> str | None:
        return signin.lost(self._settings_now(), self._account_now(), self.clock.now())

    def _login_hold(self) -> int | None:
        """Begins no session while the loop's only account has to be signed in to again, and goes on by
        itself once it is; with several, the pick passes one over, and `_wait_for_any` waits. None
        to go on; 0 when a stop or a kill ended the wait. A login that works but cannot be renewed is
        only told of."""
        settings = self._settings_now()
        if self.iteration == 0:
            for name in (settings.worker(self.worker.name) or self.worker).accounts:
                if (account := settings.account(name)) is not None:
                    signin.try_again(account)
        if self._only_one(settings) is None:
            return None
        why = self._login_lost()
        if why:
            account = self._account_now()
            how = signin.how(account)
            self.say(f" {account.name} needs signing in again: {why}. No session runs until it is; the loop goes on by itself then. Sign in with:", "Red")
            self.say(f"  {how}", "Yellow")
            self._status(state="held", heldFor="login", heldWhy=f"{account.name} needs signing in again: {why}", heldDo=how,
                         item=None, title=None, kind=None, session=None, until=None, limit=None)
            while self._login_lost():
                if self._stop_asked("waiting for a sign-in"):
                    return 0
                self.clock.sleep(usage.POLL_SECONDS)
            self.say(f" {account.name} is signed in again; going on.", "Green")
            self._status(state="running", heldFor=None, heldWhy=None, heldDo=None)
        self._login_warning()
        return None

    def _login_warning(self) -> None:
        account = self._account_now()
        warning = signin.warning(account)
        if warning != self.status.get("loginWarning"):
            if warning:
                self.say(f" {account.name}: {warning}, with: {signin.how(account)}", "Yellow")
            self._status(loginWarning=warning)

    # Files left uncommitted (item leftfiles)

    def _own(self) -> commits.Own:
        """The loop's own files, committed with a session whenever they are changed (item ryvw):
        the Brewfile, on any machine, since it is the loop's whether brew runs here or not."""
        return {self.workdir: {brew.BREWFILE}}

    def _read_left(self) -> commits.LeftRecord:
        try:
            record = json.loads(self.left_file.read_bytes().decode("utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(record, dict):
            return {}
        # The loop's own files are never left now; a record an older build wrote may still name
        # them, and would hold the loop for a file the next session commits.
        for repo, paths in self._own().items():
            if isinstance(record.get(repo.name), dict):
                kept = {path: value for path, value in record[repo.name].items() if path not in paths}
                if kept:
                    record[repo.name] = kept
                else:
                    del record[repo.name]
        return record

    def _still(self) -> dict[str, set[str]]:
        """What is changed in each repository now, by its name, as the record keeps them."""
        return {repo.name: set(files) for repo, files in commits.snapshot(self.repos).items()}

    def _write_left(self, record: commits.LeftRecord) -> None:
        if record:
            write_json(self.left_file, record)
        else:
            remove(self.left_file)
        self._status(leftFiles=commits.left_list(record) or None)

    def keep_left(self, item: dict, done: commits.Committed) -> None:
        """After a session's commit: the files it left uncommitted, changed before it and again,
        counted in the record and named on the page and on its item - where people look, not only
        in the log. A file changed before it and not touched is said once a run, and holds nothing
        up: it is only the owner's work in progress. The script only prints them."""
        for repo, paths in done.untouched.items():
            new = [path for path in paths if (repo, path) not in self.told_untouched]
            if new:
                self.told_untouched.update((repo, path) for path in new)
                self.say(f"  Changed before this session and not by it, left for the owner in {repo}: {', '.join(new)}", "DarkGray")
        record = commits.track_left(self._read_left(), done.left, self._still(), self._now())
        self._write_left(record)
        if done.left:
            self.note_left(item, done.left, record)

    def note_left(self, item: dict, left: dict[str, list[str]], record: commits.LeftRecord) -> None:
        """A comment on the session's item naming the files it changed that are in no commit."""
        lines = []
        for repo, paths in sorted(left.items()):
            for path in paths:
                times = record.get(repo, {}).get(path, {}).get("sessions") or 1
                lines.append(f"- `{repo}/{path}` - left {times} {'session' if times == 1 else 'sessions'} in a row")
        text = ("**Left uncommitted.** These files had changes in the working tree before this session, and the "
                "session changed them again, so the commit after it left them out: what the session did to them "
                "is in no commit.\n\n" + "\n".join(lines) + "\n\n"
                f"Commit them, or stash them. Once one has been left {self._s('leftSessions')} sessions in a row, or "
                f"for {figure(self._s('leftHours'))} hours, the loop takes no item until they are.")
        folder = self.scratch or self.loop_dir
        folder.mkdir(parents=True, exist_ok=True)
        note = folder / "left-uncommitted.md"
        note.write_text(text, encoding="utf-8")
        done = self._tracker("note", item["handle"], f"@{_slashes(note)}")
        if done.returncode != 0:
            said = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip().splitlines()
            self.say(f"  The files left uncommitted could not be noted on {item['handle']}: {said[-1] if said else 'no reason given'}", "DarkYellow")

    def _left_hold(self) -> int | None:
        """Takes no item while a file has been left uncommitted - changed before a session and
        again - `leftSessions` sessions in a row or `leftHours` hours (item leftfiles), until the
        owner commits or stashes it; looked at again every few seconds. None to go on; 0 when a
        stop or a kill ended the wait. The script has nothing like it."""
        record = self._read_left()
        if not record:
            self._status(leftFiles=None)
            return None
        record = commits.still_left(record, self._still())
        self._write_left(record)
        late = commits.overdue(record, self._s("leftSessions"), float(self._s("leftHours")),
                               datetime.fromtimestamp(self.clock.now()).astimezone())
        if not late:
            return None
        names = ", ".join(f"{repo}/{path}" for repo, path in late)
        self.say(f" Left uncommitted for too long, changed before sessions and again by them: {names}. No item is taken until "
                 "they are committed or stashed; the loop goes on by itself once they are.", "Yellow")
        self._status(state="held", heldFor="left", item=None, title=None, kind=None, session=None, until=None, limit=None)
        while late:
            if self._stop_asked("held for files left uncommitted"):
                return 0
            self.clock.sleep(usage.POLL_SECONDS)
            record = commits.still_left(self._read_left(), self._still())
            self._write_left(record)
            late = [found for found in late if found[1] in record.get(found[0], {})]
        self.say(" The files left uncommitted are committed or stashed; going on.", "Green")
        self._status(state="running", heldFor=None)
        return None

    # The pick (items auto-worker-choice, work-pick, choose.py)

    def _settings_now(self) -> config.Settings:
        """The settings as they are now, so that an account added or changed on the page is one a
        pick sees; the run's own when they cannot be read just now."""
        try:
            return config.load_settings()
        except (config.ConfigError, OSError):
            return self.machine.settings

    def _alive_other(self, name: str, entry: dict) -> bool:
        """Whether another loop's line in auto.json is of a loop still running: its run lock held."""
        project = str(entry.get("project") or "")
        return bool(config.NAME.match(project)) and bool(config.NAME.match(name)) and lock_held(lock_path(project, name))

    def _note_choice(self, busy: bool) -> None:
        """This loop's line in auto.json, which every loop picks by, also one with a single account.
        A line that cannot be written only leaves the picks the less informed."""
        if not self.choosing:
            return
        try:
            choose.note(self.loop.name, self.project, self.tracker, self.account.name, busy, self.clock.now())
        except OSError:
            pass

    def _leave_choice(self) -> None:
        if not self.choosing:
            return
        try:
            choose.leave(self.loop.name)
        except OSError:
            pass

    def _take_account(self, account: config.Account, system: bool = True) -> bool:
        """The run on another account from its next session: its sessions' folder, sign-in and limits
        are the account's, and its last usage the one the account last reported. The tracker is
        reached as before, whichever it is. False, and the run stays on the account it has, when
        the other's engine has no program here, which a pick has looked for already. `system` is
        false for a call that has no system prompt."""
        was = self.engine
        its = engine.of(account)
        if its is not was:
            try:
                program = its.find_program(its.setting(self._settings_now()))
            except session.SessionError as error:
                self.say(f" {account.name} cannot be used ({error}); staying on {self.account.name}.", "DarkYellow")
                return False
            self.program = program
        changed = account.name != self.account.name
        self.account = account
        # An account on another engine needs that engine's guide and settings, written as the run's
        # were (item auto-select-agent-modes).
        if system and self.engine is not was and self.system_file.exists():
            self._write_system()
        if changed:
            self._show_account()
        return True

    def _show_account(self) -> None:
        """The account the run is on, and the usage it last reported, for the page."""
        if self.status.get("accountName") == self.account.name:
            return
        last = accounts.last_usage(self.account.name)
        self.last_rate = last[1] if last else None
        self._status(accountName=self.account.name, usage=usage.usage_line(self.last_rate, self.engine.account_name(self.account_folder)),
                     usageResets=usage.usage_resets(self.last_rate))

    def _left_out(self, picked: choose.Picked) -> str:
        """The end of a pick's line that names the accounts left out of it (item auto-left-out):
        empty when it is what the run last said. Asked only for a line that is printed."""
        if picked.left_out == self.told_left_out:
            return ""
        self.told_left_out = picked.left_out
        return f". {picked.left_line()}" if picked.left_out else ""

    def _wait_for_any(self, rows: tuple[str, ...]) -> int | None:
        """While every account that runs one of those rows is blocked, runs no session, as `_pause`
        does for the loop's only one, and says each with why. None to go on; 0 when a stop or a kill
        ended the wait."""
        told = None
        while True:
            picked = self._pick_or_first([c for row in rows for c in self._choices(row)], take=False)
            if picked.account is not None:
                if told is not None:
                    self._status(state="running", until=None, limit=None, over=None)
                return None
            seen = (tuple((j.account.name, j.blocked, j.until) for j in picked.judged), picked.left_out)
            if seen != told:
                told = seen
                until = usage.local(picked.until).isoformat(timespec="seconds") if picked.until else None
                if not picked.judged:
                    self.say(f" No account of {self.worker.name} can be used for this loop's work{self._left_out(picked)}. Waiting until one can.", "Yellow")
                else:
                    self.say(f" {picked.line()}{self._left_out(picked)}. Waiting until one is free.", "Yellow")
                self._status(state="paused", until=until, limit="auto", over=None, item=None, title=None, kind=None, session=None)
            if self._stop_asked("paused at a usage limit"):
                self._status(over=None)
                return 0
            self.clock.sleep(usage.POLL_SECONDS)

    def _account_now(self) -> config.Account:
        """The account as the settings say now, so that the page's Edit reaches a loop already
        running; the run's own when they do not name it."""
        return self._settings_now().account(self.account.name) or self.account

    def _extra_usage_allowed(self) -> bool:
        """Whether the account's sessions may use extra usage, billed past the plan (item 83ys)."""
        return self._account_now().extra_usage

    def _over(self) -> usage.Over | None:
        """The window the account is past its own limit in, unapproved (item h87x), its limits read
        from the settings each time."""
        return accounts.over_limit(self._account_now(), self.clock.now())

    def _refused(self) -> tuple[str, float | None] | None:
        """Why the account holds its loops, by the newest report kept under any name it has in the
        settings, and until when if known - or None (`choose.refused`). A pick judges it
        so already; this holds a loop with the one account while another loop on it
        waits out a usage limit (item pause-group-claims-during-limit-wait)."""
        account = self._account_now()
        try:
            report = choose.account_report(self._settings_now(), account)
        except OSError:
            report = accounts.last_usage(account.name)
        # An account allowed extra usage goes on past a used-up window, as it did before; a refusal
        # holds it all the same.
        return choose.refused(report, self.clock.now(), windows=not account.extra_usage)

    def _pause(self, between: bool = True) -> int | None:
        """Runs no session while the account is past one of its own limits (item h87x): until the
        window resets, or going on past it is approved - on the page, or with `agentloop
        approve-limit` - as `_hold` waits for a definition's Accept. A session already running is
        never ended for it, so one may go a little past - but for extra usage its account does not
        allow, which ends it on its first report (`OverageGuard`, item 83ys). None to go on; 0 when a stop or a kill
        ended the wait. `between` items, no item is at work; before a build, its item still is. The
        script has nothing like it.

        That is for a loop with one account, `between` items. One with several waits here only when
        every one that runs its work is blocked (`_wait_for_any`), and is picked for once the item
        is known."""
        if between:
            # Looked at while waiting for work too, which is not being at work on the account.
            busy = self.status.get("state") != "idle"
            one = self._only_one(self._settings_now())
            if one is None:
                return self._wait_for_any(self._rows())
            self._take_account(one)
            self._note_choice(busy=busy)
        over = self._over()
        held = self._refused() if over is None else None
        if over is None and held is None:
            return None
        told = None
        last = last_held = None
        while over is not None or held is not None:
            seen = (over.window, over.resets) if over is not None else held
            if seen != told:
                told = seen
                if between:
                    self._status(item=None, title=None, kind=None, session=None)
                if over is not None:
                    self.say(f" {over.line(self.account.name)}", "Yellow")
                    resets = usage.local(over.resets).isoformat(timespec="seconds") if over.resets else None
                    self._status(state="paused", until=resets, limit=over.window, held=None, over={
                        "window": over.window, "name": usage.window_name(over.window),
                        "used": over.used, "limit": over.limit, "resets": resets})
                else:
                    # Another loop on the account found it refused, or this one did before
                    # (item pause-group-claims-during-limit-wait): no item is claimed, and the
                    # account is not asked, which would be billed; its reports are read again.
                    why, until = held
                    self.say(f" {self.account.name} is {why}: no item is taken until it is usable again.", "Yellow")
                    resets = usage.local(until).isoformat(timespec="seconds") if until else None
                    self._status(state="paused", until=resets, limit="account", over=None, held=why)
            if self._stop_asked("paused at a usage limit"):
                self._status(over=None, held=None)
                return 0
            self.clock.sleep(usage.POLL_SECONDS)
            if over is not None:
                last = over
            else:
                last_held = held
            over = self._over()
            held = self._refused() if over is None else None
        if last is not None:
            approved = accounts.approvals(self.account.name).get(last.window, 0) > self.clock.now()
            why = "going on past it was approved" if approved else "it has reset"
            self.say(f" Going on: {self.account.name}'s {usage.window_name(last.window)} limit holds no more, as {why}.", "Green")
        if last_held is not None:
            self.say(f" Going on: {self.account.name} is usable again.", "Green")
        self._status(state="running", until=None, limit=None, over=None, held=None)
        return None

    def _take(self, raw: dict) -> int | None:
        """The run on a new definition: its settings, its repositories and places placed again, and
        its system prompt written again. A system the machine is not on stops the run, as
        `check_system` refuses a start; a repository or place the loop has no path for holds it,
        whatever acceptDefinition says, until the path is given in the loop's settings."""
        project = definition.project(self.loop.tracker, raw, loop_dir=self.loop_dir)
        try:
            config.check_system(project)
        except config.ConfigError as error:
            self.say(f"{error}. Stopping.", "Red")
            return 1
        told = False
        while True:
            try:
                machine = config.load_machine()
                found = machine.settings.loop(self.loop.name)
                if found is None:
                    self.say(f"The loop {self.loop.name} is gone from the settings. Stopping.", "Red")
                    return 1
                placed = config.place_repos(found, project)
                break
            except config.ConfigError as error:
                if not told:
                    self.say(f" {error}. No session runs until it is given in the loop's settings (Edit, on the page).", "Yellow")
                    self._status(state="held", item=None, title=None, kind=None, session=None, until=None, limit=None)
                    told = True
            if self._stop_asked("held"):
                return 0
            self.clock.sleep(usage.POLL_SECONDS)
        self.loop = found
        self.project_def = project
        self.settings = config.loop_settings(machine, found, project)
        self.settings.update(self.overrides)
        self.placed = placed
        self.repos = placed.tops
        self.workdir = self.repos[0]
        self._write_system()
        self._status(state="running")
        return None

    def dry(self, handle: str | None = None) -> int:
        """A start that stops where the first session would begin: the settings read, the
        repositories placed, the tracker read, the item picked - the queue's next, or `handle` -
        and routed, and the system prompt and the prompt written to `dry/` in the loop's folder.
        No session is run, nothing is committed or recorded, and the loop's lock is not taken:
        a loop of the project may be running, and its own system.md is left alone. The script
        has nothing like it; it is for checking a loop's settings, and a project's description, without
        spending a session. 0 when both were written, 1 when there was no item to write them for."""
        dry = self.loop_dir / "dry"
        self.system_file = dry / "system.md"
        self.session_settings = dry / "session-settings.json"
        dry.mkdir(parents=True, exist_ok=True)
        self._prepare()
        if handle:
            shown = self.read_tracker("show", handle, "--json")
            if not shown:
                self.say(f"tracker.py has no item {handle}.", "Red")
                return 1
            flags = [f.strip() for f in str(shown.get("flags") or "").split(",")]
            item = {"handle": shown["handle"], "stage": shown.get("stage") or "filed",
                    "complexity": shown.get("complexity") or "unassigned", "flags": shown.get("flags") or "",
                    "discuss": "discuss" in flags, "points": shown.get("points") or "1", "title": shown.get("title") or ""}
        else:
            item = self.read_next()
            if not item:
                self.say("tracker.py could not say what comes next.", "Red")
                return 1
            if item.get("signal"):
                self.say(item["signal"], "Green")
                self._say_tagged(item)
                return 1
        # The account it would run on, with nothing written of it; the first that runs it where none is
        # free now, since nothing is spent here.
        plan = self.pick_for(item, take=False)
        if plan is None:
            choices = sorted(self._choices(row_of(item)), key=lambda c: c.priority)
            if not choices:
                self.say(f"{self.worker.name} takes no such item: it has no row {row_of(item)} in its work.", "Red")
                return 1
            on = self._settings_now().account(choices[0].accounts[0])
            if on is not None:
                self._take_account(on)
            plan = Plan(kind_of(item), choices[0].route)
        session_id = str(uuid.uuid4())
        # Named in the prompt as a session's would be, but not made: no session will use it.
        self.scratch = self.scratch_of(session_id)
        self.variables = session.session_variables(
            author=signature(called(plan.route), plan.route), scratch=self.scratch, tracker=self.tracker,
            item=f"{Path(self.tracker).stem}:{item['handle']}", engine=self.engine, account=self.account_folder,
            overseer=self.overseer,
            sign_in=self.account.sign_in, project_env=self.project_env,
        )
        prompt_file = dry / "prompt.md"
        prompt_file.write_bytes(self.prompt(plan.kind, item, None).encode("utf-8"))
        self.say(f" {item['handle']} - {item.get('title')}", "Cyan")
        self.say(f"  {plan.kind}, at {item.get('stage')}, complexity {item.get('complexity')}: {route_name(plan.route)}", "Cyan")
        self.say(f"  system prompt  {self.system_file}")
        self.say(f"  prompt         {prompt_file}")
        return 0

    def _ended_by(self, code: int, error: str | None) -> str:
        """How the run ended, for its final status: "kill" or "stop" when a person asked for it,
        "autoOff" when the toggle ended its wait, "empty" when the queue ran out with Auto start
        off, "update" when it ended to move to a newer build, "error" for anything the owner has
        to look at, and "done" for any other clean end - a setup-only run, say."""
        if self.killed:
            return "kill"
        if self.ended_by in ("kill", "stop", "autoOff"):
            return self.ended_by
        if self.limit_stopped:
            # A stop or a kill asked while paused at an account's limit.
            return "stop"
        if error or code != 0:
            return "error"
        return self.ended_by or "done"

    def _stopped_cleanly(self) -> bool:
        # A kill, or a stop while paused at an account's limit, is a stop asked for; anything else is
        # for the owner to look at.
        return self.killed or self.limit_stopped


def project_tags(machine: config.Machine, loop: config.Loop) -> dict[str, str] | None:
    """The tags of a loop's tracker, each with its name, for the page to offer (item
    account-tag-rules); None when they cannot be read, as with no server or key to reach it by."""
    overseer = config.overseer_for(machine.settings, loop, loop.worker)
    key = config.expand(overseer["keyFile"]) if overseer else None
    if not overseer or not key.is_file():
        return None
    env = {"OVERSEER_URL": str(overseer["server"]).rstrip("/"), "OVERSEER_KEY_FILE": str(key.resolve())}
    done = _run_tracker(loop.tracker, env, "tag", "--json")
    try:
        said = json.loads(done.stdout.decode("utf-8", errors="replace")) if done.returncode == 0 else None
    except ValueError:
        said = None
    if not isinstance(said, dict):
        return None
    return {str(tag): str((about or {}).get("name") or tag) for tag, about in said.items()}


def find_loop(machine: config.Machine, name: str) -> config.Loop:
    loop = machine.settings.loop(name)
    if loop is None:
        known = ", ".join(l.name for l in machine.settings.loops) or "none"
        raise LoopError(f"No loop named {name}. The loops are: {known}")
    return loop
