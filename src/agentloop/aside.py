"""The question about commits the loop could not push by itself (item triage-before-dirty-tree-repair).

sync.py sets such commits aside on a branch of their own and moves the clone on without them; what
becomes of them is a person's to say, and is asked in the tracker, once, with a selector to click:

- After a session, on the session's own item, back at planning and flagged asked. Held so, it is not
  finished while its work is only on a branch, and the items after it wait.
- Before one, on the item every commit is of, by the `<handle>:` its subject starts with, if that is
  open in this project and may be asked on.
- Otherwise on an item of its own, `unpushed-<commit>`, and the item in hand gets a comment that
  names it.

The question ends with what the session that reads the answer is to do, since that one knows
nothing of how the branch came about. The commits stay in the clone, unasked, while an item of
theirs is claimed: another project's loop on the same clone has made a commit it is about to push,
and would find nothing to push, and finish an item whose work is only on the branch.

The script has nothing like it: it never pushes.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from agentloop import sync

if TYPE_CHECKING:
    from agentloop.loop import Run

# How a session's commit names its item: the message its COMMIT line gives.
_HANDLE = re.compile(r"^([a-z0-9][a-z0-9_-]*): ")

# The stages and flags at which tracker.py takes no question on an item, not even the loop's.
_HELD_STAGES = {"later", "parts"}
_HELD_FLAGS = {"manual", "asked"}


def _split(text) -> list[str]:
    return [word.strip() for word in str(text or "").split(",") if word.strip()]


def _code(text: str) -> str:
    """Text as code in markdown, so that nothing in it is read as a mention or a control."""
    return "`" + text.replace("`", "'") + "`"


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


class Asked:
    """The questions about commits set aside at one pull before a session on `item`, or one push
    after it (`session`). `on_item` once one was asked on the item in hand itself. With `own`
    False none is before its session: a cut-off session is about to go on with it."""

    def __init__(self, run: Run, item: dict, session: bool = False, own: bool = True):
        self.run = run
        self.item = item
        self.session = session
        self.own = own
        self.on_item = False
        self._tickets: dict[str, tuple[str, dict] | None] = {}

    def aside(self) -> sync.Aside:
        return sync.Aside(self.keep, self.ask)

    def ticket(self, subject: str) -> tuple[str, dict] | None:
        """The item a commit is of, by its subject: its handle, `<project>:<handle>` for one of a
        project beside this, and its fields. None when it names none."""
        found = _HANDLE.match(subject)
        if not found:
            return None
        handle = found[1]
        if handle not in self._tickets:
            self._tickets[handle] = None
            for name in [handle, *(f"{project}:{handle}" for project in self.run.beside())]:
                shown = self.run.read_tracker("show", name, "--json")
                if shown and shown.get("kind", "item") == "item":
                    self._tickets[handle] = (name, shown)
                    break
        return self._tickets[handle]

    def keep(self, found: sync.Unpushed) -> str | None:
        """Why the commits are not to be moved, or None."""
        if self.run.killed:
            return "the loop was killed"
        for _, subject in found.commits:
            ticket = self.ticket(subject)
            if ticket is None or (self.session and ticket[0] == self.item["handle"]):
                continue
            if str(ticket[1].get("working")).lower() == "true":
                return f"another loop is working on {ticket[0]}, which one of them is of"
        return None

    def ask(self, found: sync.Unpushed) -> bool:
        """The question asked, on the item it belongs on. False when it could not be written."""
        h = self.item["handle"]
        on = self._candidate(found)
        if on is not None:
            # Read now: a session may have moved its item, or another loop asked on it, since.
            shown = self.run.read_tracker("show", on, "--json") or {}
            if self._asked_already(shown, found):
                self.on_item = self.on_item or on == h
                return True
            if (shown and not shown.get("closed") and shown.get("stage") not in _HELD_STAGES
                    and not _HELD_FLAGS & set(_split(shown.get("flags")))):
                if not self._write("ask-unpushed", on, text=self.question(found, own=True)):
                    return False
                self.on_item = self.on_item or on == h
                self.run.say(f"  asked on {on} what to do with them.", "Yellow")
                return True
        base = f"unpushed-{found.head[:10]}"
        handle, n = base, 1
        while (there := self.run.read_tracker("show", handle, "--json")) is not None:
            if not there.get("closed"):
                # Asked by a start that was cut off before the clone was moved.
                return True
            n += 1
            handle = f"{base}-{n}"
        title = f"What to do with {_count(len(found.commits), 'commit')} of {found.repo.name} that could not be pushed"
        labels = self._labels(found)
        if not self._write("file", handle, title, "--points", "2", *(["--labels", ",".join(labels)] if labels else []), "--ask",
                           text=self.question(found, own=False)):
            return False
        self.run.say(f"  asked on a new item, {handle}, what to do with them.", "Yellow")
        # Never after a question: one answered by a click has to be the last comment on its item.
        now = self.run.read_tracker("show", h, "--json")
        if now and not now.get("closed") and "asked" not in _split(now.get("flags")):
            what = ("The commit of this item's session is among commits that could not be pushed" if self.session
                    else "Before work on this began, the loop found commits it could not push by itself")
            self._write("note", h, text=f"{what}. They are set aside on the branch {_code(found.branch)} of {_code(found.repo.name)}, "
                                        f"and are not in {_code(str(found.upstream))}. <#{handle}> asks what to do with them.")
        return True

    def _candidate(self, found: sync.Unpushed) -> str | None:
        """The open item of this project the question belongs on, or None for one of its own."""
        if self.session:
            return self.item["handle"]
        tickets = [self.ticket(subject) for _, subject in found.commits]
        names = {ticket[0] if ticket else None for ticket in tickets}
        name = names.pop() if len(names) == 1 else None
        if name is None or ":" in name or (name == self.item["handle"] and not self.own):
            return None
        return name

    @staticmethod
    def _asked_already(shown: dict, found: sync.Unpushed) -> bool:
        return "asked" in _split(shown.get("flags")) and any(
            found.branch in str(comment.get("body") or "") for comment in shown.get("comments") or [])

    def _labels(self, found: sync.Unpushed) -> list[str]:
        """The tags of the commits' items, as the project has them now: a worker may take only some."""
        known = self.run.tags() or {}
        tickets = [self.ticket(subject) for _, subject in found.commits]
        return sorted({label for ticket in tickets if ticket and ":" not in ticket[0]
                       for label in _split(ticket[1].get("labels")) if label in known})

    def _write(self, *args: str, text: str) -> bool:
        """One tracker.py command that takes `text` last, given in a file."""
        folder = self.run.scratch or self.run.loop_dir
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "unpushed.md"
        path.write_text(text, encoding="utf-8", newline="\n")
        done = self.run.tracker_for(self.item["handle"], *args, f"@{path.as_posix()}")
        if done.returncode != 0:
            said = (done.stdout + done.stderr).decode("utf-8", errors="replace").strip().splitlines()
            self.run.say(f"  tracker.py {args[0]} {args[1]} failed: {said[-1] if said else 'no reason given'}", "DarkYellow")
        return done.returncode == 0

    def question(self, found: sync.Unpushed, own: bool) -> str:
        """The question's text; `own` when it is asked on the commits' own item."""
        up, repo, n = _code(str(found.upstream)), _code(found.repo.name), len(found.commits)
        them = "them" if n != 1 else "it"
        files = ", ".join(_code(name) for name in found.files)
        if not self.session:
            begun = (f"Before work on <#{self.item['handle']}> began, the loop's clone of {repo} held {_count(n, 'commit')} "
                     f"that {'was' if n == 1 else 'were'} never pushed")
        elif own:
            begun = f"This session's commit in {repo} could not be pushed" + (f", nor could {_count(n - 1, 'commit')} beside it" if n > 1 else "")
        else:
            begun = f"After a session on <#{self.item['handle']}>, {_count(n, 'commit')} in {repo} could not be pushed"
        if found.checked:
            clash = f"Git can combine the two, but both sides changed {files}, and the result "
            clash += (f"did not pass its check: {found.why}" if found.why
                      else "has to be checked first. No agent has done that yet, and no tests were run")
        elif files:
            clash = f"Putting {_code(found.commit)} on top of that conflicts in {files}"
            clash += (f", and the session did not resolve it: {found.why}" if found.why
                      else ". No agent has tried to resolve it, and no tests were run")
        else:
            clash = f"Putting {them} on top of that failed: {found.why}"
        rows = []
        for short, subject in found.commits:
            ticket = self.ticket(subject)
            if ticket is None:
                of = "names no item"
            elif ticket[1].get("closed"):
                of = f"of {self._mark(ticket[0])}, closed"
            elif own and ticket[0] == self._candidate(found):
                of = "of this item"
            else:
                of = f"of {self._mark(ticket[0])}, open at {ticket[1].get('stage')}"
            rows.append(f"- {_code(short)} {_code(subject)}, {of}")
        where = (f"pushed to {_code(found.upstream.remote)}" if found.pushed
                 else "on this machine only, as the branch could not be pushed")
        if own:
            discard = "Discard it: the work is built again from this item, on the current code. The branch is kept, so the old work can be recovered"
        else:
            discard = "Discard it: nothing is built. The branch is kept, so the work can be recovered"
        return "\n".join([
            f"**Commits that could not be pushed.** {begun}, and {up} has moved on by {_count(found.behind, 'commit')} since. {clash.rstrip('.')}.",
            "",
            *rows,
            "",
            f"{'It is' if n == 1 else 'They are'} now on the branch {_code(found.branch)}, {where}. The loop's clone is at {up} without {them}, "
            "and the loop goes on. A commit made by hand in that clone is moved like the others.",
            "",
            f"**What should happen to {them}?**",
            "",
            "- ( ) Finish it (recommended): a session puts the work on the current code, resolves what conflicts and runs the checks, and the loop pushes it. Costs that session",
            f"- ( ) {discard}",
            "- ( ) I'll do it by hand: a session leaves the commands here, and the rest is yours",
            "",
            "For the session that reads the answer:",
            "",
            *self._steps(found, own),
        ])

    @staticmethod
    def _mark(name: str) -> str:
        # Only an item of this project is a chip; another's is written with its project.
        return _code(name) if ":" in name else f"<#{name}>"

    @staticmethod
    def _steps(found: sync.Unpushed, own: bool) -> list[str]:
        """What each answer asks of the session that reads it. The patch goes through a file, not a
        pipe, which PowerShell would re-encode; what `--3way` cannot place is left unmerged in the
        index, and the loop commits no such file until it is added."""
        up = found.upstream
        patch = "<your scratch folder>/unpushed.patch"
        # By name: a clone of one branch fetches no other by itself.
        fetch = f"`git fetch {up.remote} {found.branch}`, then " if found.pushed else ""
        return [
            f"- **Finish:** in `{found.repo.name}`, {fetch}`git diff --binary --output={patch} {found.base[:12]} {found.head[:12]}` and "
            f"`git apply --3way {patch}`. That puts the work in the working tree and commits nothing. Resolve what conflicts, "
            "`git add` each file you resolved, run the project's checks, and move this item to `testing`. The loop commits and pushes it."
            + ("" if found.pushed else " The commits are only in the clone they were made in: in any other, say so with `tracker.py ask`."),
            ("- **Discard:** go on with this item as if that work had not been done, and leave the branch alone." if own
             else "- **Discard:** change nothing, leave the branch alone, and move this item to `testing`."),
            "- **By hand:** change nothing, and move this item to `testing` with `--review` and these steps for the owner: "
            f"`git fetch {up.remote}`, `git checkout {found.branch}`, `git rebase {up}`, resolve and check, `git push {up.remote} HEAD:{up.branch}`.",
        ]
