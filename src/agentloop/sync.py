"""A loop's clones kept in step with their upstream: pulled before each session, pushed after it
(item git-sync).

The script never pushes - run-agent-loop.ps1 commits each session in the loop's own clones and
leaves the rest to the owner - so none of this is a port. With the run setting `push` on, loops on
several machines work one project from one branch:

- Before a session, `pull` fetches the branch's upstream and fast-forwards a clone that is only
  behind it, so the session starts from everyone's work. `git merge --ff-only` carries the owner's
  uncommitted changes along. A clone that has commits of its own its upstream has not - a loop that
  was stopped before its push left them, say, or the owner made them - has them pushed there and
  then, replayed first when the upstream has moved on too (item merge-conflicts).
- After the session's commit, `push` fetches again, replays the clone's own commits onto the
  upstream when it has moved on, and pushes, never with --force. A push refused because another
  loop pushed first is fetched and replayed again, `pushTries` times in all.

Neither is done until the clone's commits are upstream, or set aside (item unpushed-finished): a
session begun on a clone that could not be pulled builds on old code, and an item finished with its
commit still local is missing from every other clone, where its work is then done again. What
stands in the way is returned as a `Stopped`: `waits` when it may pass by itself - the remote out
of reach - and the loop tries again; `blocked` when uncommitted changes are in files the clone's
move would change, which only their owner can settle. Changes that are the very ones the move
brings - files copied from another clone before it pushed them - are no obstacle: they are put
back, and the move brings them again (`_clear`).

Checking a replay takes a session minutes, in which another loop may push: the replay is then of an
old upstream, and has to be done and checked again. So the loops of a machine that push to one
branch take turns (`Turn`): a loop takes the turn before it pushes, keeps it if the push is refused
while it replays and checks again, and the others wait for it before they push. Only loops on other
machines can still get in between.

The replay never runs in the clone's own working tree, which may hold the owner's uncommitted work:
a plain rebase refuses it, and --autostash would put it through a stash pop that can conflict. It
runs in a worktree of its own, detached, under the loop's folder, and the clone is moved to its
result with `git reset --keep`, which changes only the files that differ between the two commits,
and refuses, changing nothing, if one of them has local changes.

A replay that conflicts is handed to `resolve`: the loop resumes the session that made the commit,
or, before a session, runs one for it. It resolves the files in the worktree and says MERGED, or leaves them and says
UNMERGED. The replay goes on only when it said MERGED and no conflict markers are left.

A replay that git finished can still be broken: one side adds a call of a function, the other gives
it an argument more, on lines far apart. So when both sides changed a file in common, other than
the conflicted ones a session has just resolved, the result is handed to `check` before the clone
is moved to it (item clean-replay-unchecked): a session, as for a conflict, runs the project's
checks in the worktree and repairs what the combination broke. A repair is committed on top, and
never amended into the last commit, which may be the owner's. A replay with no file in common is
pushed unchecked.

Commits whose replay needs a person are set aside, and the loop goes on (item
triage-before-dirty-tree-repair, `_set_aside`): those a session could not resolve or make pass
their check. The clone's commits go to a branch of their own, pushed for every machine to reach,
the loop asks about it in the tracker, and the clone is moved to its upstream without them. In that
order: whatever fails, the commits are still in the clone or on the branch. The loop may say they
are not to be moved (`Aside.keep`): before a session it then starts from what the clone has, and
after one the loop stops.

A `Stopped` that neither waits nor is blocked stops the loop: git itself failed, the remote refuses
the push for good, or the question could not be asked. The loop tells the owner what to do (item
push-conflict).

The clone is moved only while it is still at the commit that was replayed: one made in it
meanwhile, by the owner or another loop, would otherwise drop off the branch. It is replayed again.

A fetch or push that fails on a GitHub remote in the form this machine does not sign in with,
HTTPS or SSH, has the remote switched to the other form and is tried once more (gitauth.py).

What git prints is not passed on: an error of fetch or push names the remote's URL. Its exit code
is said instead, and a push the remote refused gives the remote's reason, which names none.

Only Windows has been tried: this machine is Windows.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from agentloop import clones, commits, gitauth

# How long a fetch or a push may take before it is given up on: a remote that does not answer
# must not hold the loop for good.
NETWORK_TIMEOUT = 300

# How many times one replay may stop at a conflict and be handed to the session: one for each of
# the clone's commits it replays, at most, and a replay of more than this is not a loop's.
MAX_ROUNDS = 10

# How long a loop waits for its turn to push. A loop may hold it for a session's check, and then
# through a usage limit: past this the others go on, and may push first.
TURN_WAIT = 3600.0

# What a remote says of a push it refused only because another reached it at the same moment, and
# of one it will not take however often it is sent.
_RACED = re.compile(rb"fetch first|non-fast-forward|cannot lock ref|failed to update ref|incorrect old value")
_FORBIDDEN = re.compile(r"declined|protected|denied|prohibited|not allowed|violat", re.IGNORECASE)

# Lines git writes into a conflicted file. `=======` alone is left out: a heading in markdown can
# be underlined with it.
_MARKER = re.compile(rb"(?m)^(<{7}|>{7})( |$)")

Say = Callable[[str, "str | None"], None]


@dataclass(frozen=True)
class Upstream:
    """Where a clone's branch pulls from and pushes to: its remote and the branch there."""

    remote: str
    branch: str

    def __str__(self) -> str:
        return f"{self.remote}/{self.branch}"


@dataclass(frozen=True)
class Conflict:
    """A replay stopped at a conflict, for the session to resolve: the clone, the worktree the
    replay is stopped in, the upstream it replays onto and its commit (`onto`), the commit that
    conflicted (its short hash and subject) and the files git left conflicted."""

    repo: Path
    worktree: Path
    upstream: Upstream
    commit: str
    files: list[str]
    onto: str


# A conflict's resolution: None once the session resolved it, or why it did not.
Resolve = Callable[[Conflict], "str | None"]


@dataclass(frozen=True)
class Combined:
    """A replay git finished, for a session to check: the clone, the worktree that holds the
    result, the upstream it was replayed onto, the files both sides changed, and the commits to
    compare - `base`, where the two sides parted, `onto`, the upstream's, and `head`, the replay's."""

    repo: Path
    worktree: Path
    upstream: Upstream
    files: list[str]
    base: str
    onto: str
    head: str


# A finished replay's check: None when it holds, repaired in the worktree if need be, or why not.
Check = Callable[[Combined], "str | None"]


@dataclass(frozen=True)
class Stopped:
    """Why a clone is not at its upstream with its commits pushed (item push-conflict): the clone,
    the upstream, why it stopped, and - when it stopped at a conflict - the commit that conflicted
    and the files left conflicted, for the loop to tell the owner what to do. With `checked` it
    stopped at the check of a finished replay, and the files are those both sides changed.
    `unsettled` when git did its part and it is the commits that need somebody: they can be set
    aside, where a fault of git's or the machine's cannot. `waits` when it may pass by itself, and
    is to be tried again; `blocked` names the files whose uncommitted changes are in the way."""

    repo: Path
    upstream: Upstream
    why: str
    commit: str = ""
    files: tuple[str, ...] = ()
    checked: bool = False
    unsettled: bool = False
    waits: bool = False
    blocked: tuple[str, ...] = ()


@dataclass(frozen=True)
class Unpushed:
    """A clone's commits to be set aside, for the loop to ask about: the clone, its upstream and
    how many commits that has moved on by, where the two parted (`base`) and the clone's last
    commit (`head`), the commits between, oldest first, each its short hash and subject, the
    branch they go to and whether it could be pushed, and why they could not be, as `Stopped`
    says it."""

    repo: Path
    upstream: Upstream
    behind: int
    base: str
    head: str
    commits: tuple[tuple[str, str], ...]
    branch: str
    pushed: bool
    commit: str
    files: tuple[str, ...]
    checked: bool
    why: str


@dataclass(frozen=True)
class Aside:
    """The loop's part in setting commits aside: `keep` says why they must stay in the clone, or
    None; `ask` asks the owner about them, and is False when the question could not be written."""

    keep: Callable[[Unpushed], "str | None"]
    ask: Callable[[Unpushed], bool]


def _env() -> dict[str, str]:
    # Nobody answers a prompt for a password on an unattended run: git fails instead of waiting,
    # and so does Git Credential Manager's window.
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def _git(repo: Path, *args: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=_env(), timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, b"", b"timed out")


def _out(done: subprocess.CompletedProcess) -> str:
    return done.stdout.decode("utf-8", errors="replace").strip()


def _names(done: subprocess.CompletedProcess) -> list[str]:
    # What a git command given -z names: without it, git quotes a name that is not ASCII.
    return [name for name in done.stdout.decode("utf-8", errors="surrogateescape").split("\0") if name]


def upstream(repo: Path) -> Upstream | None:
    """The upstream of the branch a clone has checked out, or None: a detached HEAD, a branch
    without one, or one that tracks another local branch."""
    branch = _out(_git(repo, "symbolic-ref", "-q", "--short", "HEAD"))
    if not branch:
        return None
    remote = _out(_git(repo, "config", f"branch.{branch}.remote"))
    merge = _out(_git(repo, "config", f"branch.{branch}.merge"))
    if not remote or remote == "." or not merge.startswith("refs/heads/"):
        return None
    return Upstream(remote, merge[len("refs/heads/"):])


def _fetch(repo: Path, up: Upstream) -> bool:
    return _git(repo, "fetch", "-q", up.remote, timeout=NETWORK_TIMEOUT).returncode == 0


def _fetched(repo: Path, up: Upstream, say: Say) -> bool:
    # Tried again on a GitHub remote in the form this machine does not sign in with (item git-protocol).
    return _fetch(repo, up) or (gitauth.switch(repo, up.remote, say) and _fetch(repo, up))


def _push(repo: Path, up: Upstream) -> subprocess.CompletedProcess:
    return _git(repo, "push", "-q", "--porcelain", up.remote, f"HEAD:refs/heads/{up.branch}", timeout=NETWORK_TIMEOUT)


def _refusal(done: subprocess.CompletedProcess) -> bytes:
    # --porcelain marks a refused ref with `!`, and says why. The line names no address.
    return b"\n".join(line for line in done.stdout.splitlines() if line.startswith(b"!"))


def _refused(done: subprocess.CompletedProcess) -> bool:
    """Whether another push got there first: seen by git before it sent anything, or by the remote,
    which locks the branch for the one it is taking at that moment."""
    said = _refusal(done)
    return b"[rejected]" in said or _RACED.search(said) is not None


def _reason(done: subprocess.CompletedProcess) -> str:
    """The remote's own reason for refusing a push, or an empty text when it gave none."""
    found = re.search(r"\[remote rejected\] \((.*)\)", _refusal(done).decode("utf-8", errors="replace"))
    return found[1] if found else ""


def _counts(repo: Path) -> tuple[int, int]:
    """How many commits the clone has that its upstream has not, and the other way round."""
    found = _out(_git(repo, "rev-list", "--left-right", "--count", "HEAD...@{u}")).split()
    return (int(found[0]), int(found[1])) if len(found) == 2 else (0, 0)


def ahead(repo: Path) -> int:
    """How many commits the clone has that its upstream, as last fetched, has not."""
    return _counts(repo)[0] if upstream(repo) is not None else 0


# Uncommitted changes where the clone is to move

def _literal(repo: Path, *args: str) -> subprocess.CompletedProcess:
    # A name with a `*` or `[` in it is that file, and no pattern.
    return _git(repo, "--literal-pathspecs", *args)


def _blob(repo: Path, at: str) -> str:
    return _out(_git(repo, "rev-parse", "-q", "--verify", at))


def _same(repo: Path, now: str, to: str, name: str) -> bool:
    """Whether a file's uncommitted change is the very one `to` holds: what is on disk, as git
    would store it, and nothing else in the index."""
    path, wanted = repo / name, _blob(repo, f"{to}:{name}")
    if _blob(repo, f":{name}") not in ("", wanted, _blob(repo, f"{now}:{name}")):
        return False
    if not wanted:
        return not os.path.lexists(path)
    return path.is_file() and not path.is_symlink() and _out(_git(repo, "hash-object", f"--path={name}", "--", str(path))) == wanted


def _in_the_way(repo: Path, now: str, to: str, since: str | None = None) -> tuple[list[str], list[str]]:
    """The files with uncommitted changes that moving the clone from `now` to `to` would change -
    or, with `since`, that changed between it and `to`: those whose change is another than the
    move's own, and those it is the same as."""
    moved = set(_names(_git(repo, "diff", "--name-only", "--no-renames", "-z", since or now, to)))
    names = sorted(set(commits.changed(repo)) & moved) if moved else []
    same = [name for name in names if _same(repo, now, to, name)]
    return [name for name in names if name not in same], same


def _clear(repo: Path, now: str, to: str, say: Say) -> tuple[str, ...]:
    """Makes way for the clone's move from `now` to `to`: the files whose uncommitted changes keep it
    from moving, or none, and then the changes that are the move's own have been put back for it to
    bring. With one in the way nothing is touched. Called with the commit lock held."""
    blocked, same = _in_the_way(repo, now, to)
    if blocked:
        return tuple(blocked)
    for name in same:
        _literal(repo, "reset", "-q", "--", name)
        if _blob(repo, f"{now}:{name}"):
            _literal(repo, "checkout", "-q", now, "--", name)
        else:
            (repo / name).unlink(missing_ok=True)
    if same:
        say(f"  {repo.name}: uncommitted changes that are the same upstream are taken from there: {_listed(same)}.", "DarkGray")
    return ()


def _listed(names: list[str] | tuple[str, ...], most: int = 10) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _blocked(repo: Path, up: Upstream, files: tuple[str, ...]) -> Stopped:
    return Stopped(repo, up, f"uncommitted changes are in files {up} has changed too: {_listed(files)}", blocked=files)


# Whose push it is

class Turn:
    """One loop's turn to push to a branch, among the loops of this machine: a lock on a file for
    the remote's address and the branch, so that clones of one repository share it. The OS lets go
    of it for a loop that dies."""

    def __init__(self, folder: Path, repo: Path, up: Upstream, say: Say, killed: Callable[[], bool]):
        url = _out(_git(repo, "remote", "get-url", "--push", up.remote))
        key = hashlib.sha1(f"{clones.comparable(url)} {up.branch}".encode("utf-8", "surrogateescape")).hexdigest()
        self.path, self.name, self.up, self.say, self.killed = folder / f"{key}.lock", repo.name, up, say, killed
        self._held = None

    def _try(self) -> bool:
        if self._held is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = open(self.path, "a+b")
            if not commits.try_lock(handle):
                handle.close()
                return False
            self._held = handle
        return True

    def await_other(self) -> None:
        """Waits while another loop has the turn, and has it after: what is replayed now would only
        be replayed again after its push. Not taken when it is free, as a replay can take long."""
        if self._held is not None:
            return
        if self._try():
            self.end()
        else:
            self.take()

    def take(self) -> None:
        """Takes the turn, waiting `TURN_WAIT` for it at most: after that the push goes ahead without."""
        if self._try():
            return
        self.say(f"  {self.name}: another loop is pushing to {self.up}; waiting for it to be done.", "DarkGray")
        until = time.monotonic() + TURN_WAIT
        while not self._try():
            if self.killed():
                return
            if time.monotonic() >= until:
                self.say(f"  {self.name}: the other loop has not pushed in {round(TURN_WAIT / 60)} minutes; going on without waiting for it.", "DarkYellow")
                return
            time.sleep(1)

    def end(self) -> None:
        if self._held is not None:
            commits.unlock(self._held)
            self._held.close()
            self._held = None


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# Before a session

def pull(repos: list[Path], worktrees: Path, resolve: Resolve, check: Check, aside: Aside, say: Say, *, tries: int = 3,
         lock: Path | None = None, killed: Callable[[], bool] = lambda: False, own_changes: bool = False) -> Stopped | None:
    """Each clone brought up to its upstream, and commits of its own pushed there, or set aside.
    None when the session can start from there; else what stands in the way, with the clones before
    it done. With `own_changes` those uncommitted in the clones are the session's own, one cut off
    and about to go on: they do not keep it from starting on the clone as it is, since they are
    replayed onto the upstream as its commit is pushed."""
    for repo in repos:
        up = upstream(repo)
        if up is None:
            continue
        if not _fetched(repo, up, say):
            return _unfetched(repo, up)
        mine, behind = _counts(repo)
        stopped = None
        if mine:
            head = _out(_git(repo, "rev-parse", "--verify", "HEAD"))
            if (why := aside.keep(_unpushed(repo, up, head, behind))) is not None:
                say(f"  {repo.name}: {_plural(mine, 'commit')} here {'is' if mine == 1 else 'are'} left to be pushed: {why}.", "DarkYellow")
                continue
            say(f"  {repo.name}: has {_plural(mine, 'commit')} {up} has not; pushed before the session.", "DarkYellow")
            stopped = _push_one(repo, up, worktrees / repo.name, resolve, check, aside, say, max(1, tries), lock, killed)
        elif behind:
            with commits.commit_lock(lock):
                files = _clear(repo, "HEAD", "@{u}", say)
                done = None if files else _git(repo, "merge", "-q", "--ff-only", "@{u}")
            if files:
                stopped = _blocked(repo, up, files)
            elif done.returncode != 0:
                stopped = Stopped(repo, up, f"the clone could not be moved to {up} (git exit {done.returncode})")
            else:
                say(f"  pulled in {repo.name}: {_plural(behind, 'commit')} from {up}", "DarkGreen")
        if stopped is not None and stopped.blocked and own_changes:
            say(f"  {repo.name}: not pulled - {stopped.why}. They are the session's own, which goes on from what the clone has.", "DarkYellow")
        elif stopped is not None:
            return stopped
    return None


# After a session

def push(repos: list[Path], worktrees: Path, resolve: Resolve, check: Check, aside: Aside, say: Say, *, tries: int = 3,
         lock: Path | None = None, killed: Callable[[], bool] = lambda: False) -> Stopped | None:
    """Each clone's commits pushed to its upstream, replayed onto it first when it has moved on.
    None when all of them are there - or set aside, those whose conflict was not resolved or whose
    check failed. Else what keeps some of them local, for the loop to try again or stop at: the
    clones after one that waits or is blocked are pushed all the same."""
    first = None
    for repo in repos:
        up = upstream(repo)
        if up is None:
            continue
        stopped = _push_one(repo, up, worktrees / repo.name, resolve, check, aside, say, max(1, tries), lock, killed)
        if stopped is not None and not stopped.waits and not stopped.blocked:
            return stopped
        # What only its owner can settle is said before what may pass by itself.
        if stopped is not None and (first is None or stopped.blocked and not first.blocked):
            first = stopped
    return first


def _unfetched(repo: Path, up: Upstream) -> Stopped:
    return Stopped(repo, up, f"{up.remote} could not be fetched from", waits=True)


def _push_one(repo: Path, up: Upstream, worktree: Path, resolve: Resolve, check: Check, aside: Aside, say: Say,
              tries: int, lock: Path | None, killed: Callable[[], bool]) -> Stopped | None:
    turn = Turn((lock or commits.lock_file()).parent / "turns", repo, up, say, killed)
    try:
        for _ in range(tries):
            if _counts(repo)[0]:
                turn.await_other()
            if killed():
                return Stopped(repo, up, "the loop was killed", waits=True)
            if not _fetched(repo, up, say):
                return _unfetched(repo, up)
            mine, behind = _counts(repo)
            if not mine:
                return None
            if behind:
                head = _out(_git(repo, "rev-parse", "--verify", "HEAD"))
                replayed = replay(repo, up, head, worktree, resolve, check, say)
                if isinstance(replayed, Stopped):
                    return _set_aside(replayed, head, behind, aside, say, lock) if replayed.unsettled else replayed
                files, moved = (), None
                with commits.commit_lock(lock):
                    # A session may have worked on the replay for long: a commit made in the clone
                    # since is not in the result, and moving the clone would lose it.
                    still = _out(_git(repo, "rev-parse", "--verify", "HEAD")) == head
                    if still and not (files := _clear(repo, head, replayed, say)):
                        moved = _git(repo, "reset", "-q", "--keep", replayed)
                if not still:
                    say(f"  {repo.name}: a commit was made here during the replay; replayed again with it.", "DarkGray")
                    continue
                if files:
                    return _blocked(repo, up, files)
                if moved.returncode != 0:
                    return Stopped(repo, up, f"the clone could not be moved to the replayed commits (git exit {moved.returncode})")
                say(f"  replayed onto {up} in {repo.name}: {_out(_git(repo, 'log', '-1', '--format=%h %s'))}", "DarkGreen")
            # Held from here to the end, through another replay if this push comes too late.
            turn.take()
            if killed():
                return Stopped(repo, up, "the loop was killed", waits=True)
            done = _push(repo, up)
            if done.returncode != 0 and not _refusal(done) and gitauth.switch(repo, up.remote, say):
                # Fetched anonymously, but pushed in the form this machine does not sign in with.
                done = _push(repo, up)
            if done.returncode == 0:
                say(f"  pushed in {repo.name}: {_plural(mine, 'commit')} to {up}", "DarkGreen")
                return None
            if _refused(done):
                say(f"  {repo.name}: {up} moved on before the push; fetched again.", "DarkGray")
                continue
            reason = _reason(done)
            return Stopped(repo, up, f"{up.remote} refused the push: {reason}" if reason else f"the push failed (git exit {done.returncode})",
                           waits=not _FORBIDDEN.search(reason))
        return Stopped(repo, up, f"{up} or the clone moved on before each push, {_plural(tries, 'time')}", waits=True)
    finally:
        turn.end()


def replay(repo: Path, up: Upstream, head: str, worktree: Path, resolve: Resolve, check: Check, say: Say) -> str | Stopped:
    """The clone's commits, up to `head`, replayed onto its upstream in a worktree of their own, and
    checked there when both sides changed the same files: the commit the replay ends at, or why it
    could not be finished, said too."""
    onto = _out(_git(repo, "rev-parse", "--verify", "@{u}"))
    # Before a session is spent on it: the clone could not be moved to the result.
    blocked, _ = _in_the_way(repo, head, onto, since=_out(_git(repo, "merge-base", onto, head)))
    if blocked:
        return _blocked(repo, up, tuple(blocked))
    discard(repo, worktree)
    worktree.parent.mkdir(parents=True, exist_ok=True)
    if _git(repo, "worktree", "add", "-q", "--detach", str(worktree), head).returncode != 0:
        say(f"  {repo.name}: could not make a worktree to replay the commits onto {up} in. The commits are left local.", "Red")
        return Stopped(repo, up, "no worktree could be made to replay the commits in")
    try:
        done = _git(worktree, "rebase", "-q", onto)
        rounds = 0
        resolved: set[str] = set()
        while _rebasing(worktree):
            files = _unmerged(worktree)
            if not files:
                # Stopped with nothing conflicted: a resolution that left a commit with no changes,
                # which is dropped, as a rebase drops one already upstream.
                if _git(worktree, "diff", "--cached", "--quiet").returncode == 0:
                    done = _git(worktree, "rebase", "--skip")
                    # A skip that fails with nothing conflicted moved nothing on - a rebase whose
                    # state git could not finish writing, say - and would only fail again.
                    if done.returncode != 0 and _rebasing(worktree) and not _unmerged(worktree):
                        say(f"  {repo.name}: the replay onto {up} could not go on (git exit {done.returncode}). The commits are left local.", "Red")
                        return Stopped(repo, up, f"the replay could not go on (git exit {done.returncode})")
                    continue
                say(f"  {repo.name}: the replay onto {up} stopped (git exit {done.returncode}). The commits are left local.", "Red")
                return Stopped(repo, up, f"the replay stopped (git exit {done.returncode})")
            rounds += 1
            if rounds > MAX_ROUNDS:
                say(f"  {repo.name}: the replay onto {up} stopped at a conflict {MAX_ROUNDS} times.", "Red")
                return Stopped(repo, up, f"the replay stopped at a conflict {MAX_ROUNDS} times", unsettled=True)
            commit = _out(_git(worktree, "log", "-1", "--format=%h %s", "REBASE_HEAD"))
            conflict = Conflict(repo, worktree, up, commit, files, onto)
            why = resolve(conflict)
            if why is not None:
                say(f"  {repo.name}: the conflict replaying {commit} onto {up} was not resolved: {why}.", "Red")
                return Stopped(repo, up, why, commit, tuple(files), unsettled=True)
            left = [name for name in files if _has_markers(worktree / name)]
            if left:
                say(f"  {repo.name}: conflict markers are left in {', '.join(left)}.", "Red")
                return Stopped(repo, up, f"conflict markers are left in {', '.join(left)}", commit, tuple(files), unsettled=True)
            resolved.update(files)
            _git(worktree, "add", "-A")
            done = _git(worktree, "-c", "core.editor=true", "rebase", "--continue")
        if done.returncode != 0:
            say(f"  {repo.name}: the replay onto {up} failed (git exit {done.returncode}). The commits are left local.", "Red")
            return Stopped(repo, up, f"the replay failed (git exit {done.returncode})")
        result = _out(_git(worktree, "rev-parse", "--verify", "HEAD"))
        if not result:
            return Stopped(repo, up, "the replay ended at no commit")
        base = _out(_git(worktree, "merge-base", onto, head))
        shared = [name for name in _in_common(worktree, base, onto, head, result) if name not in resolved]
        if not shared:
            return result
        return _checked(Combined(repo, worktree, up, shared, base, onto, result), check, say)
    finally:
        discard(repo, worktree)


def _in_common(repo: Path, base: str, onto: str, head: str, result: str) -> list[str]:
    """The files both sides changed since `base`; empty when the result is what one of the sides
    was already: nothing was combined."""
    if any(_git(repo, "diff", "--quiet", side, result).returncode == 0 for side in (onto, head)):
        return []
    # A file one side renamed counts under the name it had, which the other side may have changed.
    theirs, mine = (set(_names(_git(repo, "diff", "--name-only", "--no-renames", "-z", base, side))) for side in (onto, head))
    return sorted(theirs & mine)


def _checked(combined: Combined, check: Check, say: Say) -> str | Stopped:
    """A finished replay checked, and what the check repaired committed on top of it: the commit
    to push, or why there is none, said too."""
    repo, worktree, up = combined.repo, combined.worktree, combined.upstream

    def stop(why: str) -> Stopped:
        say(f"  {repo.name}: the commits replayed onto {up} did not pass their check: {why}.", "Red")
        return Stopped(repo, up, why, files=tuple(combined.files), checked=True, unsettled=True)

    why = check(combined)
    if why is not None:
        return stop(why)
    # Tracked files only: a build or a test run in the worktree may have left files of its own.
    # Staged before it is looked at, so that a file whose line endings alone changed is no repair.
    added = _git(worktree, "add", "-u")
    if added.returncode != 0:
        return stop(f"the repair could not be staged (git exit {added.returncode})")
    repaired = _names(_git(worktree, "diff", "--cached", "--name-only", "-z"))
    if not repaired:
        return combined.head
    left = [name for name in repaired if _has_markers(worktree / name)]
    if left:
        return stop(f"conflict markers are in {', '.join(left)}")
    subject = _out(_git(worktree, "log", "-1", "--format=%s"))
    done = _git(worktree, "commit", "-q", "-m", f"Repaired after its replay onto {up}: {subject}")
    if done.returncode != 0:
        return stop(f"the repair could not be committed (git exit {done.returncode})")
    say(f"  repaired in {repo.name}: {', '.join(repaired)}", "DarkGreen")
    return _out(_git(worktree, "rev-parse", "--verify", "HEAD")) or stop("the repair ended at no commit")


def _unpushed(repo: Path, up: Upstream, head: str, behind: int, stopped: Stopped | None = None) -> Unpushed:
    onto = _out(_git(repo, "rev-parse", "--verify", "@{u}"))
    log = _out(_git(repo, "log", "--reverse", "--format=%h %s", f"{onto}..{head}")).splitlines()
    stopped = stopped or Stopped(repo, up, "")
    return Unpushed(repo, up, behind, _out(_git(repo, "merge-base", onto, head)), head,
                    tuple((line.partition(" ")[0], line.partition(" ")[2]) for line in log), f"agentloop/unpushed-{head[:10]}",
                    False, stopped.commit, stopped.files, stopped.checked, stopped.why)


def _set_aside(stopped: Stopped, head: str, behind: int, aside: Aside, say: Say, lock: Path | None) -> Stopped | None:
    """A clone's commits, up to `head`, moved to a branch of their own and asked about, and the
    clone moved to its upstream without them. None when the loop can go on; `stopped`, or what kept
    them from being set aside, when it cannot. Nothing is lost at any step: the branch is made first, and
    the clone moved last."""
    repo, up = stopped.repo, stopped.upstream
    onto = _out(_git(repo, "rev-parse", "--verify", "@{u}"))
    found = _unpushed(repo, up, head, behind, stopped)
    branch = found.branch

    def left(why: str) -> Stopped:
        say(f"  {repo.name}: the commits are left local, and not set aside: {why}.", "DarkYellow")
        return stopped

    def fault(why: str) -> Stopped:
        say(f"  {repo.name}: {why}. The commits are left local.", "Red")
        return replace(stopped, why=f"{stopped.why}; {why}", unsettled=False)

    if (why := aside.keep(found)) is not None:
        return left(why)
    if files := tuple(_in_the_way(repo, head, onto)[0]):
        return _blocked(repo, up, files)
    # One at the same commit is an earlier start's, cut off before the clone was moved.
    if _out(_git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{branch}")) != head and _git(repo, "branch", "--no-track", branch, head).returncode != 0:
        return fault(f"the branch {branch} could not be made to set them aside on")
    ref = f"refs/heads/{branch}:refs/heads/{branch}"
    sent = lambda: _git(repo, "push", "-q", "--porcelain", up.remote, ref, timeout=NETWORK_TIMEOUT).returncode == 0  # noqa: E731
    pushed = sent() or (gitauth.switch(repo, up.remote, say) and sent())
    if not pushed:
        say(f"  {repo.name}: {branch} could not be pushed to {up.remote}, and is on this machine only.", "DarkYellow")
    # Asked and moved under one lock, so that no other loop commits here in between: the question
    # would then be about less than the clone holds.
    with commits.commit_lock(lock):
        if _out(_git(repo, "rev-parse", "--verify", "HEAD")) != head:
            return replace(left("a commit was made here meanwhile"), waits=True)
        if not aside.ask(replace(found, pushed=pushed)):
            return fault("the question what to do with them could not be written to the tracker")
        if files := _clear(repo, head, onto, say):
            return _blocked(repo, up, files)
        moved = _git(repo, "reset", "-q", "--keep", onto)
    if moved.returncode != 0:
        return fault(f"they are on {branch}, but the clone could not be moved to {up} (git exit {moved.returncode})")
    say(f"  {repo.name}: {_plural(len(found.commits), 'commit')} set aside on {branch}; the clone is at {up}.", "Green")
    return None


def _rebasing(worktree: Path) -> bool:
    for state in ("rebase-merge", "rebase-apply"):
        found = _out(_git(worktree, "rev-parse", "--git-path", state))
        if found and (worktree / found).exists():
            return True
    return False


def _unmerged(worktree: Path) -> list[str]:
    return [name for name in _out(_git(worktree, "diff", "--name-only", "--diff-filter=U")).splitlines() if name]


def _has_markers(path: Path) -> bool:
    try:
        return bool(_MARKER.search(path.read_bytes()))
    except OSError:
        # Deleted in the resolution: nothing left in it.
        return False


def discard(repo: Path, worktree: Path) -> None:
    """A replay's worktree removed, and git's record of it - one a killed run left too."""
    if worktree.exists():
        _git(repo, "worktree", "remove", "--force", "--force", str(worktree))
        if worktree.exists():
            shutil.rmtree(worktree, ignore_errors=True)
    _git(repo, "worktree", "prune")


def discard_all(repos: list[Path], worktrees: Path) -> None:
    """What a run that died mid-replay left, cleared as the next one starts."""
    for repo in repos:
        if (worktrees / repo.name).exists():
            discard(repo, worktrees / repo.name)
