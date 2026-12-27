"""Each session's changes committed per repository, and only the session's own.

The script's side is run-agent-loop.ps1's `Get-Changed`, `Get-Snapshot`, `Measure-SessionLines`,
`Commit-Session`, `Get-RepoStatus` and the commit lock `Enter-CommitLock` takes. Before a session
the loop takes a snapshot of what is changed already - the owner's work in progress - and after it
commits, in each repository, only what changed since; a file changed before and again is the
owner's and the agent's together, and is left. Printing what was committed and recording it are
item loop's: these say what they did, and print nothing.

Differences from the script, each deliberate:
- The lock is a file lock under the app's data folder, which every OS has, since a second app on
  the PC must keep off the same repositories. On Windows it also takes the script's own named
  mutex, so that the app and the old script keep off each other's commits while they run side by
  side (item switchover); that part goes once the script is retired. The file lock is untried on
  macOS and Linux here: this machine is Windows.
- Trackers are on a server only (item simplify): no tracker is a file in a repository, so none is
  left out of the count of a session's lines, or committed for the items a session filed into
  another project's, and every commit record's `tracker` is false.
- A file left uncommitted because it was changed before a session and again is not only said
  (item leftfiles): `Committed.left` names each, and `track_left` keeps a record of them from one
  session to the next, so that the loop can say them on the page and on the item, and stop taking
  items once one has been left too long (`overdue`). The script only prints them.
  Only the session's own hunks of such a file are never committed: they were written against the
  owner's uncommitted code, and a commit of them alone may refer to code that is in no commit.
- The loop's own files - the Brewfile (brew.py) - are committed with a session whenever they are
  changed, changed before it or not (item ryvw): sessions are told the loop commits it, and they
  only add lines to it. A session whose commit never ran - one cut off and given up, or a merge
  session that changed the clone - would otherwise leave it changed for good, every later
  session's tools would be left out of their commits, and the loop would hold for it. The script
  has no Brewfile.
- A commit a hook refused - a linter's, say - names the hook's output (`Committed.refused`), for the
  loop to have the session fix it (item commit-refused). A hook that changed the files itself, as a
  formatter does, is only run again on what it left; an index another git holds is waited for; and
  the reason said is git's own, not a warning printed before it. The script stops at the first line.
- A file a session took out of the repository but left on disk, with `git rm --cached`, is
  committed as taken out (item commit-drops-untracking). `--only` reads the folder, not the index,
  and would put it back, so such a commit is made from an index of its own (`_commit_untracking`).
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Iterator

from agentloop import config

# run-agent-loop.ps1's commit mutex, `Local\run-agent-loop-commit`, as config.script_mutex names it.
SCRIPT_MUTEX = "commit"

# How many lines of a repository's status the prompt gives before it says how many more there are.
STATUS_LINES = 40

# How long an index another git program holds is waited for, in seconds, and how often it is tried.
INDEX_WAIT = 10.0
INDEX_EVERY = 0.5

# How much of what a hook printed is kept, from its end: where a linter sums up what it found.
HOOK_OUTPUT = 12000

# The hooks that can refuse a commit.
HOOKS = ("pre-commit", "prepare-commit-msg", "commit-msg")

# Before the hash of a file that is on disk but deleted in the index, so that taking a file out of
# the repository is a change to it even when what it holds stays the same.
UNTRACKED = "untracked:"

# Paths taken as they are written, a `*` or `[` in one matching only itself. Never set for a commit:
# its hooks would inherit it, and their own patterns would match nothing.
LITERAL = {"GIT_LITERAL_PATHSPECS": "1"}

Snapshot = dict[Path, dict[str, str]]


def _git(repo: Path, *args: str, paths: list[str] | None = None,
         env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    # git warns on stderr (line endings, for one); whether a command worked is its exit code.
    # `paths` go in on stdin, not the command line: Windows refuses a command line over 32,767
    # characters, and a session that writes a thousand files is past it (WinError 206).
    whole = {**os.environ, **env} if env else None
    if paths is None:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=whole)
    return subprocess.run(["git", "-C", str(repo), *args, "--pathspec-from-file=-", "--pathspec-file-nul"],
                          input="\0".join(paths).encode("utf-8"), capture_output=True, env=whole)


def _text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


# The lock

def lock_file() -> Path:
    return config.paths().data / "commit.lock"


@contextlib.contextmanager
def commit_lock(path: Path | None = None) -> Iterator[None]:
    """Held by any loop looking at or committing to its repositories - in this app, in another on
    the same PC, or in the script: two commits at once in a shared repository would collide on
    git's index lock. Released in the thread that took it."""
    with _script_mutex(), _file_lock(path or lock_file()):
        yield


def try_lock(handle) -> bool:
    """Takes the OS's lock on an open file if nobody has it. Each open of the file is a holder of
    its own, and one whose process died is let go of by the OS."""
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True
    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


def unlock(handle) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        while not try_lock(handle):
            time.sleep(0.05)
        try:
            yield
        finally:
            unlock(handle)


@contextlib.contextmanager
def _script_mutex() -> Iterator[None]:
    if sys.platform != "win32":
        yield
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
    mutex = kernel.CreateMutexW(None, False, config.script_mutex(SCRIPT_MUTEX))
    if not mutex:
        # The file lock still keeps the app's loops apart; only the script's would go unheeded.
        yield
        return
    try:
        # WAIT_OBJECT_0, or WAIT_ABANDONED: a loop that died holding it, taken as Enter-CommitLock
        # takes it - owned all the same.
        taken = kernel.WaitForSingleObject(mutex, 0xFFFFFFFF) in (0, 0x80)
        try:
            yield
        finally:
            if taken:
                kernel.ReleaseMutex(mutex)
    finally:
        kernel.CloseHandle(mutex)


# What is changed

def changed(repo: Path) -> dict[str, str]:
    """The files git sees as changed in a repository, each with a hash of what it holds now:
    `Get-Changed`."""
    found: dict[str, str] = {}
    # Without renames: a file moved is one gone and one new, both the session's to commit. Paired,
    # one taken out of the index but left on disk would hide behind a new file that is like it.
    done = _git(repo, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
    for entry in _text(done.stdout).split("\0"):
        if len(entry) < 4:
            continue
        path = entry[3:]
        full = repo / path
        held = hashlib.sha1(full.read_bytes()).hexdigest().upper() if full.is_file() else "gone"
        # One git does not ignore comes twice, `D ` and then `??`: the mark is kept.
        if (entry[:2] == "D " and (full.is_file() or full.is_symlink())) or found.get(path, "").startswith(UNTRACKED):
            held = UNTRACKED + held
        found[path] = held
    return found


def snapshot(repos: list[Path], lock: Path | None = None) -> Snapshot:
    """What is changed in each repository now, to tell later what a session changed: `Get-Snapshot`."""
    with commit_lock(lock):
        return {repo: changed(repo) for repo in repos}


def repo_status(repos: list[Path]) -> str:
    """What is uncommitted in each repository as the session begins, for the prompt: `Get-RepoStatus`."""
    parts = []
    for repo in repos:
        lines = [line for line in _text(_git(repo, "status", "--short").stdout).splitlines() if line]
        name = str(repo).replace("\\", "/")
        if not lines:
            parts.append(f"{name}: clean")
        elif len(lines) > STATUS_LINES:
            shown = "\n".join(lines[:STATUS_LINES])
            parts.append(f"{name}:\n{shown}\n... and {len(lines) - STATUS_LINES} more")
        else:
            parts.append(f"{name}:\n" + "\n".join(lines))
    return ("Uncommitted changes as the session begins, as git status --short prints them - the owner's "
            "work in progress unless they are this item's:\n\n" + "\n\n".join(parts) + "\n\n")


Own = dict[Path, set[str]]


def _new(before: Snapshot, repo: Path, now: dict[str, str], own: Own | None = None) -> list[str]:
    was = before.get(repo, {})
    mine = (own or {}).get(repo, set())
    return [path for path in now if path not in was or path in mine]


def _split(before: Snapshot, repo: Path, now: dict[str, str], own: Own | None) -> tuple[list[str], list[str], list[str]]:
    """A repository's changed files as a session left them: its own, to commit; the owner's it
    changed again, to leave; and the owner's it did not touch. A path of the loop's own (`own`) is
    the session's whenever it is changed, whatever the snapshot said of it."""
    was = before.get(repo, {})
    mine = _new(before, repo, now, own)
    mixed = [path for path in now if path in was and was[path] != now[path] and path not in mine]
    same = [path for path in now if path in was and was[path] == now[path] and path not in mine]
    return mine, mixed, same


def since(before: Snapshot, repos: list[Path], lock: Path | None = None, *, own: Own | None = None) -> dict[str, dict[str, list[str]]]:
    """What a session has changed so far, by repository name, as `commit_session` would reckon it
    now: `mine`, the files it made or changed that were clean before it, which it would commit,
    and `mixed`, the owner's files it changed again, which it would leave. Only repositories with
    either are named. For a session cut off before its commit (item smart-resume)."""
    found: dict[str, dict[str, list[str]]] = {}
    with commit_lock(lock):
        for repo in repos:
            mine, mixed, _ = _split(before, repo, changed(repo), own)
            if mine or mixed:
                found[repo.name] = {"mine": mine, "mixed": mixed}
    return found


def snapshot_record(before: Snapshot) -> dict[str, dict[str, str]]:
    """A snapshot as JSON can keep it: each repository by its path."""
    return {str(repo): dict(files) for repo, files in before.items()}


def snapshot_from(record: dict) -> Snapshot:
    """A snapshot `snapshot_record` kept; ValueError if it is not one."""
    if not isinstance(record, dict) or not all(isinstance(files, dict) for files in record.values()):
        raise ValueError("not a snapshot")
    return {Path(repo): {str(path): str(hashed) for path, hashed in files.items()} for repo, files in record.items()}


def session_lines(before: Snapshot, repos: list[Path], lock: Path | None = None, *, own: Own | None = None) -> int:
    """How many lines a session added and took out, in the files it changed - every line of a file
    it made - but any file changed before it began, which is left uncommitted:
    `Measure-SessionLines`. Counted before the commit, so the count can go into it."""
    total = 0
    with commit_lock(lock):
        for repo in repos:
            for path in _new(before, repo, changed(repo), own):
                stat = _text(_git(repo, "diff", "--numstat", "HEAD", "--", path).stdout).splitlines()
                # Nothing to compare against at HEAD: a file the session made, compared with nothing.
                if not stat:
                    stat = _text(_git(repo, "diff", "--no-index", "--numstat", "--", "/dev/null", path).stdout).splitlines()
                for row in stat:
                    # A binary file says - for both.
                    found = re.match(r"^(\d+)\s+(\d+)\s", row)
                    if found:
                        total += int(found[1]) + int(found[2])
    return total


# Committing

@dataclass(frozen=True)
class Refused:
    """A commit a repository's hook refused: what it printed, and the files that were to go in."""

    repo: Path
    output: str
    files: tuple[str, ...]


@dataclass
class Committed:
    """What `commit_session` did: whether every commit worked, a record of each - the script's
    `$script:Commits` - and the lines to print. `left` names, by repository, the files left
    uncommitted because they were changed before the session and again by it; `untouched` those
    changed before it and not by it, which are only the owner's and stay so. `refused` is set when
    a hook refused the commit, which the session may be able to put right."""

    ok: bool = True
    commits: list[dict] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    left: dict[str, list[str]] = field(default_factory=dict)
    untouched: dict[str, list[str]] = field(default_factory=dict)
    refused: Refused | None = None

    def after(self, earlier: Committed) -> Committed:
        """This go at a session's commits, with what the one before it had committed already."""
        return replace(self, commits=earlier.commits + self.commits, said=earlier.said + self.said)


def _shortstat(repo: Path) -> dict[str, int]:
    stat = _text(_git(repo, "show", "--shortstat", "--format=", "HEAD").stdout)

    def count(word: str) -> int:
        found = re.search(rf"(\d+) {word}", stat)
        return int(found[1]) if found else 0

    return {"files": count("files? changed"), "insertions": count("insertions?"), "deletions": count("deletions?")}


def _head(repo: Path, form: str) -> str:
    return _text(_git(repo, "log", "-1", f"--format={form}").stdout).strip()


def _concluding(repo: Path) -> bool:
    """A merge or a cherry-pick stopped before its commit, as `--no-commit` leaves one."""
    return any(_git(repo, "rev-parse", "-q", "--verify", head).returncode == 0
               for head in ("MERGE_HEAD", "CHERRY_PICK_HEAD"))


def _unlocked(repo: Path, *args: str, paths: list[str] | None = None,
              env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """A git command that writes the index, tried again for a while when another git - an editor's,
    the owner's own - holds it. A lock left by one that died is never taken away: it may be alive."""
    until = time.monotonic() + INDEX_WAIT
    while True:
        done = _git(repo, *args, paths=paths, env=env)
        if done.returncode == 0 or b"index.lock" not in done.stderr or time.monotonic() >= until:
            return done
        time.sleep(INDEX_EVERY)


@contextlib.contextmanager
def _index_of_head(repo: Path) -> Iterator[tuple[dict[str, str], subprocess.CompletedProcess]]:
    """An index of its own that holds what HEAD does, gone afterwards: the environment that has git
    use it, and the run that filled it. In a folder of its own, so that the lock of one a killed
    loop left behind is in nobody's way."""
    git_dir = Path(_text(_git(repo, "rev-parse", "--absolute-git-dir").stdout).strip())
    folder = Path(tempfile.mkdtemp(prefix="agentloop-index-", dir=git_dir))
    try:
        env = {"GIT_INDEX_FILE": (folder / "index").as_posix()}
        yield env, _git(repo, "read-tree", "HEAD", env=env)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _untracked(repo: Path, now: dict[str, str], mine: list[str]) -> set[str]:
    """The files of `mine` taken out of the repository and left on disk. `git rm` and then writing
    the file anew leaves the index the same way, and that is a changed file: so only one git now
    ignores, or that holds what it did at HEAD."""
    paths = [path for path in mine if now[path].startswith(UNTRACKED)]
    if not paths:
        return set()
    ignored = subprocess.run(["git", "-C", str(repo), "check-ignore", "-z", "--stdin"],
                             input="\0".join(paths).encode("utf-8"), capture_output=True)
    out = set(_text(ignored.stdout).split("\0")) & set(paths)
    if len(out) < len(paths):
        with _index_of_head(repo) as (env, read):
            differ = _git(repo, "diff", "--name-only", "--no-renames", "-z", env=env)
            if read.returncode == 0 and differ.returncode == 0:
                out |= set(paths) - set(_text(differ.stdout).split("\0"))
    return out


def _commit_untracking(repo: Path, message: str, mine: list[str], there: list[str]
                       ) -> tuple[list[subprocess.CompletedProcess], subprocess.CompletedProcess]:
    """Commit `mine`, of which only `there` stay in the repository, from an index made for it: what
    the owner has staged is in the real one, and is neither committed nor touched. The runs that
    led to the commit or followed it, and the commit's own - or the one that failed before it."""
    with _index_of_head(repo) as (env, read):
        runs = [read]
        gone = sorted(set(mine) - set(there))
        # Taken out first: a file may have given way to a folder of its name, whose files the
        # removal would then match. Forced, since one the session added with `-f` is ignored; none
        # that is ignored and not added is ever in `mine`.
        for args, paths in ((("rm", "-q", "--cached", "--ignore-unmatch"), gone),
                            (("add", "-f"), there)):
            if paths and runs[-1].returncode == 0:
                runs.append(_git(repo, *args, paths=paths, env={**env, **LITERAL}))
        if runs[-1].returncode:
            return runs[:-1], runs[-1]
        done = _unlocked(repo, "commit", "-q", "-m", message, env=env)
    if done.returncode == 0:
        # The real index still holds these as they were before.
        runs.append(_unlocked(repo, "reset", "-q", paths=mine, env=LITERAL))
    return runs, done


def _has_hook(repo: Path) -> bool:
    # Resolved by git, which reads core.hooksPath; a relative answer is from the repository.
    folder = repo / _text(_git(repo, "rev-parse", "--git-path", "hooks").stdout).strip()
    return any((folder / name).is_file() for name in HOOKS)


def _same_as_head(repo: Path, paths: list[str]) -> bool:
    differ = _git(repo, "diff", "--name-only", "--no-renames", "-z", "HEAD")
    return differ.returncode == 0 and not set(_text(differ.stdout).split("\0")) & set(paths)


def _touched(repo: Path, now: dict[str, str], paths: list[str]) -> bool:
    """Whether any of the files holds something else than it did; adding one is no such change."""
    after = changed(repo)
    return any(after.get(path, "").removeprefix(UNTRACKED) != now[path].removeprefix(UNTRACKED) for path in paths)


def _reason(*runs: subprocess.CompletedProcess) -> str:
    """Why git failed, in a line: its `fatal:` or `error:`, else the first line that is no warning -
    one about line endings comes before the reason, and is none."""
    lines = [line.strip() for done in runs for line in _text(done.stderr + b"\n" + done.stdout).splitlines()]
    lines = [line for line in lines if line and not line.startswith(("warning:", "hint:"))]
    if any("tell me who you are" in line for line in lines):
        return "git has no name and email to commit with here: set user.name and user.email with git config"
    return next((line for line in lines if line.startswith(("fatal:", "error:"))), lines[0] if lines else "git gave no reason")


def _command(run: subprocess.CompletedProcess) -> str:
    # ["git", "-C", <repository>, <command>, ...]
    return run.args[3]


def nameless(repos: list[Path]) -> list[Path]:
    """The repositories git has no name and email to commit in."""
    return [repo for repo in repos if _git(repo, "var", "GIT_COMMITTER_IDENT").returncode != 0
            and _git(repo, "rev-parse", "--git-dir").returncode == 0]


def commit_session(before: Snapshot, message: str, repos: list[Path], *, lock: Path | None = None,
                   own: Own | None = None) -> Committed:
    """Commit, in each repository, what changed since `before` was taken - and only that:
    `Commit-Session`. A file already changed before the session, and changed again, holds the
    owner's work and the agent's together; it is left for the owner, and said so. The loop's own
    files (`own`, by repository) are committed whenever they are changed."""
    result = Committed()
    with commit_lock(lock):
        rerun: set[Path] = set()
        waiting = list(repos)
        while waiting:
            repo = waiting.pop(0)
            now = changed(repo)
            was = before.get(repo, {})
            mine, mixed, same = _split(before, repo, now, own)
            if same:
                result.untouched[repo.name] = same
            if mixed:
                result.left[repo.name] = mixed
            if mixed and repo not in rerun:
                result.said.append(f"left uncommitted in {repo.name}, already changed before this session: {', '.join(mixed)}")
            if not mine:
                continue
            # Before anything is added: adding a file still in conflict marks it resolved, and its
            # conflict markers would be committed.
            unmerged = [path for path in _text(_git(repo, "diff", "--name-only", "-z", "--diff-filter=U").stdout).split("\0") if path]
            if unmerged:
                result.said.append(f"not committed in {repo.name}: unmerged files, still in conflict: {', '.join(unmerged)}")
                result.ok = False
                return result
            concluding = _concluding(repo)
            # Only what is still there: git refuses the whole add for one path gone from both the
            # folder and the index - a file taken away with `git rm` or `git mv` - and the new
            # files beside it are then unknown to the commit. A gone one needs no adding; the
            # commit takes it as it stands.
            # One untracked and left on disk must not be added either: that tracks it again.
            untracked = _untracked(repo, now, mine)
            there = [path for path in mine if path not in untracked and (repo / path).exists()]
            apart = bool(untracked) and not concluding
            added = [_unlocked(repo, "add", paths=there)] if there and not apart else []
            if concluding:
                # git commits a merge or cherry-pick whole, never some of its files. A session's
                # own is all its own: git begins one only on an index that matches HEAD, so the
                # owner's work is unstaged and stays out. One that holds files changed before the
                # session was begun before it, and is the owner's to finish.
                staged = _text(_git(repo, "diff", "--cached", "--name-only", "-z").stdout).split("\0")
                theirs = [path for path in staged if path in was and path not in mine]
                if theirs:
                    result.said.append(f"not committed in {repo.name}: a merge in progress holds files changed before this session: {', '.join(theirs)}")
                    result.ok = False
                    return result
                done = _unlocked(repo, "commit", "-q", "--no-edit", "-m", message)
            elif apart:
                added, done = _commit_untracking(repo, message, mine, there)
            else:
                # --only: these files and nothing else, whatever the owner has staged.
                done = _unlocked(repo, "commit", "-q", "--only", "-m", message, paths=mine)
            if done.returncode != 0:
                # git exits 1 for a hook that refused, or with nothing to commit, and 128 for most
                # faults of its own - but 1 too for a new file it could not add.
                failed = [run for run in added if run.returncode]
                refused = done.returncode == 1 and not failed and _command(done) == "commit"
                hook = refused and _has_hook(repo)
                if hook and repo not in rerun and _touched(repo, now, mine):
                    # The hook changed the files, as a formatter does, and may take what it left.
                    result.said.append(f"changed in {repo.name} by its commit hook, and tried again")
                    rerun.add(repo)
                    waiting.insert(0, repo)
                    continue
                if refused and not concluding and _same_as_head(repo, mine):
                    # Changed in line endings only, which git takes for no change.
                    result.said.append(f"nothing to commit in {repo.name}: {', '.join(mine)} hold what they did")
                    continue
                if hook:
                    output = _text(done.stdout + done.stderr).strip()
                    result.refused = Refused(repo, output[-HOOK_OUTPUT:], tuple(mine))
                    result.said.append(f"not committed in {repo.name}: its commit hook refused it: {_reason(done)}")
                else:
                    result.said.append(f"not committed in {repo.name}: {_reason(*failed, done)}")
                result.ok = False
                return result
            for run in added:
                if run.returncode:
                    result.said.append(f"committed in {repo.name}, but git {_command(run)} failed beside it: {_reason(run)}")
            result.said.append(f"committed in {repo.name}: {_head(repo, '%h %s')} ({len(mine)} files)")
            # How much it changed, for weighing a session's cost against its work. `tracker` is
            # the script's mark on its tracker's repository, whose lines are notes: no repository
            # holds a tracker now, and it is kept so that the records read as the script's do.
            result.commits.append({"repo": repo.name, "hash": _head(repo, "%h"), "tracker": False, **_shortstat(repo)})
    return result


# Setting unfinished work aside (item held-items)

@dataclass(frozen=True)
class Aside:
    """A session's uncommitted changes, kept on a branch of its clone: `commit` holds the files that
    are the session's own, on top of `base`, and the branch's tip also `mixed`, the owner's files it
    changed again, as they stood. `stuck` names the files that could not be taken out of the working
    tree, which are on the branch all the same."""

    repo: Path
    branch: str
    base: str
    commit: str
    files: tuple[str, ...]
    mixed: tuple[str, ...] = ()
    stuck: tuple[str, ...] = ()


class NotSetAside(Exception):
    """Why the changes could not be put on a branch: the working tree is as it was."""


def _done(run: subprocess.CompletedProcess) -> str:
    if run.returncode:
        raise NotSetAside(f"git {_command(run)} failed: {_reason(run)}")
    return _text(run.stdout).strip()


def _kept_tree(repo: Path, paths: list[str], now: dict[str, str], env: dict[str, str]) -> str:
    """The tree of an index with `paths` as they are on disk. A file taken out of the repository but
    left on disk is kept as it is there, unless it holds what HEAD does and only its removal is new."""
    literal = {**env, **LITERAL}
    there = [path for path in paths if (repo / path).exists() or (repo / path).is_symlink()]
    gone = sorted(set(paths) - set(there))
    if gone:
        _done(_git(repo, "rm", "-q", "--cached", "--ignore-unmatch", paths=gone, env=literal))
    if there:
        _done(_git(repo, "add", "-f", paths=there, env=literal))
    marked = [path for path in there if now[path].startswith(UNTRACKED)]
    if marked:
        run = _git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z", "HEAD", env=env)
        _done(run)
        same = sorted(set(marked) - set(_text(run.stdout).split("\0")))
        if same:
            _done(_git(repo, "rm", "-q", "--cached", paths=same, env=literal))
    return _done(_git(repo, "write-tree", env=env))


def _free_branch(repo: Path, wanted: str) -> str:
    name, n = wanted, 1
    while _git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{name}").returncode == 0:
        n += 1
        name = f"{wanted}-{n}"
    return name


def _take_out(repo: Path, paths: list[str]) -> tuple[str, ...]:
    """The files put back to what HEAD has, and those it has not taken away with the folders they
    leave empty. The ones that could not be, for a program that holds them open."""
    _unlocked(repo, "reset", "-q", paths=paths, env=LITERAL)
    listed = _git(repo, "ls-tree", "-r", "-z", "--name-only", "HEAD")
    if listed.returncode:
        return tuple(paths)
    known = set(_text(listed.stdout).split("\0"))
    top = repo.resolve()
    for path in paths:
        full = repo / path
        # A repository of its own inside this one is shown as a folder: never taken away.
        if path in known or path.endswith("/"):
            continue
        for attempt in range(TAKE_OUT_TRIES):
            try:
                full.unlink(missing_ok=True)
                break
            except OSError:
                time.sleep(0.2)
        folder = full.parent
        while folder != repo and folder.resolve() != top:
            try:
                folder.rmdir()
            except OSError:
                break
            folder = folder.parent
    back = [path for path in paths if path in known]
    if back:
        _unlocked(repo, "checkout", "-q", "HEAD", paths=back, env=LITERAL)
    return tuple(path for path in changed(repo) if path in set(paths) and not path.endswith("/"))


# How often a file another program holds is tried again before it is left, a fifth of a second apart.
TAKE_OUT_TRIES = 25


def set_aside(before: Snapshot, repos: list[Path], branch: str, message: str, *, lock: Path | None = None,
              own: Own | None = None) -> list[Aside]:
    """What a session changed since `before` and never committed, put on a branch of each clone it
    is in, and then taken out of the working tree, so that the next session begins on a clean one
    (item held-items). The owner's files it changed again are kept on the branch too, and stay in
    the tree, whose owner's they are. NotSetAside when a branch could not be made: nothing is taken
    out of any clone before every one has its branch."""
    made: list[tuple[Aside, bool]] = []
    with commit_lock(lock):
        for repo in repos:
            now = changed(repo)
            mine, mixed, _ = _split(before, repo, now, own)
            if not mine and not mixed:
                continue
            base = _done(_git(repo, "rev-parse", "--verify", "HEAD"))
            merging = _concluding(repo)
            other = _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD")
            parents = ["-p", base] + (["-p", _text(other.stdout).strip()] if other.returncode == 0 else [])
            with _index_of_head(repo) as (env, read):
                _done(read)
                commit = base
                if mine:
                    commit = _done(_git(repo, "commit-tree", _kept_tree(repo, mine, now, env), *parents, "-m", message))
                tip = commit
                if mixed:
                    tip = _done(_git(repo, "commit-tree", _kept_tree(repo, mixed, now, env), "-p", commit, "-m",
                                     f"{message}\n\nFiles that held the owner's uncommitted work before the session, as it left them."))
            name = _free_branch(repo, branch)
            _done(_git(repo, "branch", name, tip))
            made.append((Aside(repo, name, base, commit, tuple(mine), tuple(mixed)), merging))
        found = []
        for aside, merging in made:
            if merging:
                # Only the state of the merge the session had begun: its files are taken out below.
                for command in ("merge", "cherry-pick"):
                    _git(aside.repo, command, "--quit")
            stuck = _take_out(aside.repo, list(aside.files)) if aside.files else ()
            found.append(replace(aside, stuck=stuck))
    return found


def same_history(repo: Path, other: Path) -> bool:
    """Whether two folders are clones of one repository: they begin from the same commit."""
    roots = [set(_text(_git(each, "rev-list", "--max-parents=0", "HEAD").stdout).split()) for each in (repo, other)]
    return bool(roots[0] & roots[1])


def bring_back(repo: Path, source: Path, base: str, commit: str, *, lock: Path | None = None) -> str | None:
    """The changes between two commits of the clone `source` put in this one's working tree, no
    commit made and the index left alone: all of them, or none. None once they are; else why not."""
    with commit_lock(lock):
        patch = _git(source, "diff", "--binary", "--no-renames", "--no-ext-diff", "--no-textconv", "--full-index", base, commit)
        if patch.returncode:
            return f"git diff failed: {_reason(patch)}"
        if not patch.stdout:
            return None
        names = _text(_git(source, "diff", "--name-only", "--no-renames", "-z", base, commit).stdout).split("\0")
        theirs = sorted(set(names) & set(changed(repo)) - {""})
        if theirs:
            return f"{', '.join(theirs)} {'has' if len(theirs) == 1 else 'have'} uncommitted changes here"
        run = subprocess.run(["git", "-C", str(repo), "apply", "--whitespace=nowarn", "-"], input=patch.stdout, capture_output=True)
        return None if run.returncode == 0 else _reason(run)


# Files left uncommitted, from one session to the next (item leftfiles)

LeftRecord = dict[str, dict[str, dict]]


def track_left(record: LeftRecord, left: dict[str, list[str]], still: dict[str, set[str]], at: str) -> LeftRecord:
    """The record of files left uncommitted, after one more session: by repository name, each
    path with `since`, when it was first left, and `sessions`, how many sessions in a row it has
    stayed uncommitted since. A file the session left is added, or counted once more; one already
    in the record is counted once more while it is still changed - `still`, by repository name -
    whether the session touched it or not, since it is still in no commit; one no longer changed,
    committed or stashed by the owner, is dropped."""
    out: LeftRecord = {}
    for repo in set(record) | set(left):
        changed_now = still.get(repo, set())
        files: dict[str, dict] = {}
        for path, kept in record.get(repo, {}).items():
            if path in changed_now:
                files[path] = {"since": kept.get("since") or at, "sessions": int(kept.get("sessions") or 0) + 1}
        for path in left.get(repo, []):
            if path not in files:
                files[path] = {"since": at, "sessions": 1}
        if files:
            out[repo] = files
    return out


def still_left(record: LeftRecord, still: dict[str, set[str]]) -> LeftRecord:
    """The record with what is no longer changed taken out, counting nothing: for a look between
    sessions, after the owner may have committed or stashed some of it."""
    out: LeftRecord = {}
    for repo, files in record.items():
        kept = {path: value for path, value in files.items() if path in still.get(repo, set())}
        if kept:
            out[repo] = kept
    return out


def overdue(record: LeftRecord, sessions: int, hours: float, now: datetime) -> list[tuple[str, str]]:
    """The files of the record left `sessions` sessions in a row, or for `hours` or more, as
    (repository name, path). A `since` that cannot be read counts by sessions alone."""
    found = []
    for repo, files in sorted(record.items()):
        for path, kept in sorted(files.items()):
            late = int(kept.get("sessions") or 0) >= sessions
            try:
                since = datetime.fromisoformat(str(kept.get("since")))
                late = late or (now - since).total_seconds() >= hours * 3600
            except (TypeError, ValueError):
                pass
            if late:
                found.append((repo, path))
    return found


def left_list(record: LeftRecord) -> list[dict]:
    """The record as the loop's status gives it to the page: one entry a file."""
    return [{"repo": repo, "path": path, "sessions": kept.get("sessions"), "since": kept.get("since")}
            for repo, files in sorted(record.items()) for path, kept in sorted(files.items())]
