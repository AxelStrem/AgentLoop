"""A loop's clones kept in step with their upstream: pulled before each session, pushed after it
(item git-sync).

The script never pushes - run-agent-loop.ps1 commits each session in the loop's own clones and
leaves the rest to the owner - so none of this is a port. With the run setting `push` on, loops on
several machines work one project from one branch:

- Before a session, `pull` fetches the branch's upstream and fast-forwards a clone that is only
  behind it, so the session starts from everyone's work. `git merge --ff-only` carries the owner's
  uncommitted changes along, and refuses - changing nothing - when one of them is in a file the
  pull would change; the clone is then left as it is, and said so: the owner's work in progress is
  no agent's to touch. A clone that has commits of its own its upstream has not - an earlier push
  left them local - is replayed onto it and pushed there and then (item merge-conflicts):
  otherwise the session would start without everyone else's work, and the conflict would only show
  at its push. Only a replay that needs nobody is: one that conflicts, or would have to be checked,
  is set aside instead, below.
- After the session's commit, `push` fetches again, replays the clone's own commits onto the
  upstream when it has moved on, and pushes, never with --force. A push refused because another
  loop pushed first is fetched and replayed again, `pushTries` times in all.

The replay never runs in the clone's own working tree, which may hold the owner's uncommitted work:
a plain rebase refuses it, and --autostash would put it through a stash pop that can conflict. It
runs in a worktree of its own, detached, under the loop's folder, and the clone is moved to its
result with `git reset --keep`, which changes only the files that differ between the two commits,
and refuses, changing nothing, if one of them has local changes.

A replay after a session that conflicts is handed to `resolve`: the loop resumes the session that
made the commit. It resolves the files in the worktree and says MERGED, or leaves them and says
UNMERGED. The replay goes on only when it said MERGED and no conflict markers are left.

A replay that git finished can still be broken: one side adds a call of a function, the other gives
it an argument more, on lines far apart. So when both sides changed a file in common, other than
the conflicted ones a session has just resolved, the result is handed to `check` before the clone
is moved to it (item clean-replay-unchecked): the same session as a conflict's runs the project's
checks in the worktree and repairs what the combination broke. A repair is committed on top, and
never amended into the last commit, which may be the owner's. A replay with no file in common is
pushed unchecked.

Commits whose replay needs a person are set aside, and the loop goes on (item
triage-before-dirty-tree-repair, `_set_aside`): those a session could not resolve or make pass
their check, and, before a session, any that conflict or would need a check - nobody is asked to
resolve those, since what to do with them is asked first. The clone's commits go to a branch of
their own, pushed for every machine to reach, the loop asks about it in the tracker, and the clone
is moved to its upstream without them. In that order: whatever fails, the commits are still in the
clone or on the branch. The loop may say they are not to be moved (`Aside.keep`), and they are not
when local changes are in files the move would change; before a session it then starts from what
the clone has, and after one the loop stops.

A `Stopped` stops the loop: git itself failed, the question could not be asked, or commits that a
session could not push may not be set aside. The loop tells the owner what to do (item
push-conflict).

The clone is moved only while it is still at the commit that was replayed: one made in it
meanwhile, by the owner or another loop, would otherwise drop off the branch. It is replayed again.

A fetch or push that fails on a GitHub remote in the form this machine does not sign in with,
HTTPS or SSH, has the remote switched to the other form and is tried once more (gitauth.py).

What git prints is not passed on: an error of fetch or push names the remote's URL. Its exit code
is said instead.

Only Windows has been tried: this machine is Windows.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

from agentloop import commits, gitauth

# How long a fetch or a push may take before it is given up on: a remote that does not answer
# must not hold the loop for good.
NETWORK_TIMEOUT = 300

# How many times one replay may stop at a conflict and be handed to the session: one for each of
# the clone's commits it replays, at most, and a replay of more than this is not a loop's.
MAX_ROUNDS = 10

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
    replay is stopped in, the upstream it replays onto, the commit that conflicted (its short
    hash and subject) and the files git left conflicted."""

    repo: Path
    worktree: Path
    upstream: Upstream
    commit: str
    files: list[str]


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
    """Why a push has to stop the loop (item push-conflict): the clone, the upstream it was
    replayed onto, why it stopped, and - when it stopped at a conflict - the commit that
    conflicted and the files left conflicted, for the loop to tell the owner what to do. With
    `checked` it stopped at the check of a finished replay, and the files are those both sides
    changed. `unsettled` when git did its part and it is the commits that need somebody: they can
    be set aside, where a fault of git's or the machine's cannot."""

    repo: Path
    upstream: Upstream
    why: str
    commit: str = ""
    files: tuple[str, ...] = ()
    checked: bool = False
    unsettled: bool = False


@dataclass(frozen=True)
class Unpushed:
    """A clone's commits to be set aside, for the loop to ask about: the clone, its upstream and
    how many commits that has moved on by, where the two parted (`base`) and the clone's last
    commit (`head`), the commits between, oldest first, each its short hash and subject, the
    branch they go to and whether it could be pushed, and why they could not be, as `Stopped`
    says it - `why` empty when nobody has tried to settle it."""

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


def _refused(done: subprocess.CompletedProcess) -> bool:
    # --porcelain marks a refused ref with `!`, and says why: another loop pushed first.
    return b"[rejected]" in done.stdout or b"non-fast-forward" in done.stdout or b"fetch first" in done.stdout


def _counts(repo: Path) -> tuple[int, int]:
    """How many commits the clone has that its upstream has not, and the other way round."""
    found = _out(_git(repo, "rev-list", "--left-right", "--count", "HEAD...@{u}")).split()
    return (int(found[0]), int(found[1])) if len(found) == 2 else (0, 0)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# Before a session

def pull(repos: list[Path], worktrees: Path, aside: Aside, say: Say, *, tries: int = 3, lock: Path | None = None) -> Stopped | None:
    """Each clone brought up to its upstream: fast-forwarded when it is only behind it, and its own
    commits replayed onto it and pushed when both have moved on - or set aside when that needs
    anybody. None when the session can start - a clone that cannot be fetched or moved is said so,
    and the session starts from what it has; what stopped it when git failed, or the question about
    commits set aside could not be asked."""
    for repo in repos:
        up = upstream(repo)
        if up is None:
            continue
        if not _fetched(repo, up, say):
            say(f"  {repo.name}: could not fetch from {up.remote}; the session starts from what the clone has.", "DarkYellow")
            continue
        ahead, behind = _counts(repo)
        if not behind:
            continue
        if ahead:
            # An earlier push left these local. Replayed and pushed now, or set aside, so that the
            # session starts from everyone's work and meets no conflict of theirs at its push.
            say(f"  {repo.name}: has {_plural(ahead, 'commit')} {up} has not, and {up} {_plural(behind, 'commit')} it has not; they are replayed onto it before the session.", "DarkYellow")
            stopped = _push_one(repo, up, worktrees / repo.name, None, None, aside, say, max(1, tries), lock)
            if stopped is not None:
                return stopped
            continue
        with commits.commit_lock(lock):
            done = _git(repo, "merge", "-q", "--ff-only", "@{u}")
        if done.returncode == 0:
            say(f"  pulled in {repo.name}: {_plural(behind, 'commit')} from {up}", "DarkGreen")
        else:
            say(f"  {repo.name}: not pulled - changes here are in files {up} has changed since. They are left as they are.", "DarkYellow")
    return None


# After a session

def push(repos: list[Path], worktrees: Path, resolve: Resolve, check: Check, aside: Aside, say: Say, *, tries: int = 3, lock: Path | None = None) -> Stopped | None:
    """Each clone's commits pushed to its upstream, replayed onto it first when it has moved on.
    None when the loop can go on - a replay whose conflict was not resolved, or whose check failed,
    is set aside and the next clone pushed; what stopped it when git failed, or the commits could
    not be set aside.
    A push that fails otherwise - the remote out of reach, or moving on `tries` times - leaves
    the commits local, said so, and the next session's push carries them."""
    for repo in repos:
        up = upstream(repo)
        if up is None:
            continue
        stopped = _push_one(repo, up, worktrees / repo.name, resolve, check, aside, say, max(1, tries), lock)
        if stopped is not None:
            return stopped
    return None


def _push_one(repo: Path, up: Upstream, worktree: Path, resolve: Resolve | None, check: Check | None, aside: Aside, say: Say,
              tries: int, lock: Path | None) -> Stopped | None:
    for _ in range(tries):
        if not _fetched(repo, up, say):
            say(f"  {repo.name}: could not fetch from {up.remote}; not pushed - the commits are left local, for a later session's push.", "DarkYellow")
            return None
        ahead, behind = _counts(repo)
        if not ahead:
            return None
        if behind:
            head = _out(_git(repo, "rev-parse", "--verify", "HEAD"))
            replayed = replay(repo, up, head, worktree, resolve, check, say)
            if isinstance(replayed, Stopped):
                return _set_aside(replayed, head, behind, aside, say, lock) if replayed.unsettled else replayed
            moved = None
            if replayed is not None:
                with commits.commit_lock(lock):
                    # A session may have worked on the replay for long: a commit made in the clone
                    # since is not in the result, and moving the clone would lose it.
                    still = _out(_git(repo, "rev-parse", "--verify", "HEAD")) == head
                    if still:
                        moved = _git(repo, "reset", "-q", "--keep", replayed)
                if not still:
                    say(f"  {repo.name}: a commit was made here during the replay; replayed again with it.", "DarkGray")
                    continue
            if moved is None or moved.returncode != 0:
                say(f"  {repo.name}: not pushed - changes here are in files {up} has changed since. The commits are left local.", "DarkYellow")
                return None
            say(f"  replayed onto {up} in {repo.name}: {_out(_git(repo, 'log', '-1', '--format=%h %s'))}", "DarkGreen")
        done = _push(repo, up)
        if done.returncode != 0 and not _refused(done) and gitauth.switch(repo, up.remote, say):
            # Fetched anonymously, but pushed in the form this machine does not sign in with.
            done = _push(repo, up)
        if done.returncode == 0:
            say(f"  pushed in {repo.name}: {_plural(ahead, 'commit')} to {up}", "DarkGreen")
            return None
        if _refused(done):
            say(f"  {repo.name}: {up} moved on before the push; fetched again.", "DarkGray")
            continue
        say(f"  {repo.name}: the push failed (git exit {done.returncode}); the commits are left local, for a later session's push.", "DarkYellow")
        return None
    say(f"  {repo.name}: {up} or the clone moved on before each push, {_plural(tries, 'time')}; the commits are left local, for a later session's push.", "DarkYellow")
    return None


def replay(repo: Path, up: Upstream, head: str, worktree: Path, resolve: Resolve | None, check: Check | None, say: Say) -> str | Stopped | None:
    """The clone's commits, up to `head`, replayed onto its upstream in a worktree of their own, and
    checked there when both sides changed the same files: the commit the replay ends at, or why it
    could not be finished, said too. None when it needs a check, but local changes in the clone
    would keep it from being moved to the result. With no `resolve` and `check`, a conflict and a
    result to check end it there and then: nobody is to be asked to settle them."""
    onto = _out(_git(repo, "rev-parse", "--verify", "@{u}"))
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
            if resolve is None:
                say(f"  {repo.name}: replaying {commit} onto {up} conflicts in {', '.join(files)}.", "Yellow")
                return Stopped(repo, up, "", commit, tuple(files), unsettled=True)
            conflict = Conflict(repo, worktree, up, commit, files)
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
        if _in_the_way(repo, head, result):
            # Not worth a session: the clone could not be moved to what it checked, and the next
            # push would have to have it checked again.
            return None
        if check is None:
            say(f"  {repo.name}: replayed onto {up} with no conflict, but both sides changed {', '.join(shared)}, and nobody has run the two together.", "Yellow")
            return Stopped(repo, up, "", files=tuple(shared), checked=True, unsettled=True)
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


def _in_the_way(repo: Path, head: str, result: str) -> bool:
    """Whether the clone has local changes in a file that moving it to `result` would change."""
    return bool(set(commits.changed(repo)) & set(_names(_git(repo, "diff", "--name-only", "--no-renames", "-z", head, result))))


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


def _set_aside(stopped: Stopped, head: str, behind: int, aside: Aside, say: Say, lock: Path | None) -> Stopped | None:
    """A clone's commits, up to `head`, moved to a branch of their own and asked about, and the
    clone moved to its upstream without them. None when the loop can go on; `stopped`, or a fault
    in its place, when it has to stop. Nothing is lost at any step: the branch is made first, and
    the clone moved last."""
    repo, up = stopped.repo, stopped.upstream
    onto = _out(_git(repo, "rev-parse", "--verify", "@{u}"))
    base = _out(_git(repo, "merge-base", onto, head))
    log = _out(_git(repo, "log", "--reverse", "--format=%h %s", f"{onto}..{head}")).splitlines()
    branch = f"agentloop/unpushed-{head[:10]}"
    found = Unpushed(repo, up, behind, base, head, tuple((line.partition(" ")[0], line.partition(" ")[2]) for line in log), branch,
                     False, stopped.commit, stopped.files, stopped.checked, stopped.why)

    def left(why: str) -> Stopped | None:
        # Before a session nobody has worked on them: it starts from what the clone has, as when
        # it cannot be pulled. After one, the session's own work would go unpushed unseen.
        say(f"  {repo.name}: the commits are left local, and not set aside: {why}.", "DarkYellow")
        return stopped if stopped.why else None

    def fault(why: str) -> Stopped:
        say(f"  {repo.name}: {why}. The commits are left local.", "Red")
        return replace(stopped, why=f"{stopped.why}; {why}" if stopped.why else why, unsettled=False)

    if (why := aside.keep(found)) is not None:
        return left(why)
    if _in_the_way(repo, head, onto):
        return left(f"changes here are in files {up} has changed since")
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
            return left("a commit was made here meanwhile")
        if not aside.ask(replace(found, pushed=pushed)):
            return fault("the question what to do with them could not be written to the tracker")
        moved = _git(repo, "reset", "-q", "--keep", onto)
    if moved.returncode != 0:
        return fault(f"they are on {branch}, but the clone could not be moved to {up} (git exit {moved.returncode})")
    say(f"  {repo.name}: {_plural(len(log), 'commit')} set aside on {branch}; the clone is at {up}.", "Green")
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
