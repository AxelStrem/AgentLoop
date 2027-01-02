"""Machine settings and the projects the loops read: where the settings live, reading and checking
them, layering the run settings, placing a project's repositories on this PC, and writing the
settings back. A project is only ever read from its tracker (`definition.py`); local bundles are
gone (item drop-bundle-source).

What each file holds is docs/settings.md. The script's side is the start of run-agent-loop.ps1:
its `$Routes`, `$Escalation`, `$BuildAfterTriage`, `$BuildInTriageUpTo` and `$Trial`, its
parameters, the merge of a project's `.psd1` over them, and `Get-RepoTop`.
"""

from __future__ import annotations

import copy
import json
import os
import re
import subprocess
import sys
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

FORMAT = 1
# The format with accounts apart from workers and a table of what each kind of work runs on (item
# work-settings). `parse_settings` reads it and `convert.py` makes it of the first; no loop runs on
# it yet, so a settings.json in it is refused, and none is written, until item work-pick.
WORK_FORMAT = 2

# A repository's, a project's, a worker's or a loop's name.
NAME = re.compile(r"^[a-z0-9_-]+$")

# The systems a project can say it runs on, as `this_system` names them.
SYSTEMS = ("windows", "macos", "linux")

# What the brief and AUTOTASK.md write as `{tools}`, `{bundle}` and `{python}`, filled in for this
# machine as the repositories and places are; so no repository or place may be named so.
RESERVED = ("tools", "bundle", "python")

COMPLEXITIES = ("trivial", "low", "medium", "high", "unassigned")
# `voice` is no session on an item but the call that cleans up a voice message's transcript
# (item voice-loop), and `file` the call that works out the item a quick-add request is (item
# quick-add).
ROUTE_KEYS = ("triage", *COMPLEXITIES, "voice", "file")
# The kinds of work a format 2 worker's `work` has a row for. `retry` is a build after one that
# failed, `escalation` in format 1, and `merge` a session that settles a merge, its `unassigned` route.
WORK_ROWS = ("triage", "trivial", "low", "medium", "high", "retry", "merge", "voice", "file")

# The app's run settings: the script's values, as run-agent-loop.ps1 sets them and its parameters'
# defaults. The trial's `until` is a date, compared as the script compares `[datetime]"2026-10-29"`.
DEFAULTS: dict[str, Any] = {
    "routes": {
        "triage": {"model": "opus", "effort": "medium"},
        "trivial": {"model": "sonnet", "effort": "medium"},
        "low": {"model": "sonnet", "effort": "high"},
        "medium": {"model": "opus", "effort": "medium"},
        "high": {"model": "opus", "effort": "high"},
        "unassigned": {"model": "opus", "effort": "medium"},
        "voice": {"model": "sonnet", "effort": "medium"},
        "file": {"model": "sonnet", "effort": "medium"},
    },
    # Not the script's, which has no Codex (item codex-models): the model, effort or both each
    # route gets on a Codex worker, whose sessions take only the efforts of `routes`, since its
    # models are Claude's. A route it leaves out, or a field, is Codex's own default model and the
    # effort `routes` gives; a worker's own `routes` go over it.
    "codexRoutes": {},
    # The same for an OpenCode Go worker (item opencode-go); a model left out is `glm-5.3`.
    "opencodeRoutes": {},
    # Not the script's, which has one account (item auto-select-agent-modes): how each worker, by
    # its name, takes part in an auto loop's pick (choose.py) - "exclude", "include", or "force",
    # picked before the others whatever weekly usage it has left, while its 5-hour window has room.
    # A worker it does not name is "include" on Claude and "exclude" on another. The machine's to
    # say, in its defaults or a loop's settings, merged worker by worker - never a project's.
    "autoWorkers": {},
    # Not the script's either (item account-tag-rules): the tags an item must have, all of them, and
    # must not have, any of them, for each worker, by its name, to take it - {"require": [...],
    # "exclude": [...]}. A worker it does not name takes any item. Only a loop's settings say it,
    # since tags are each project's own; a copy's go over its original's worker by worker.
    "workerTags": {},
    "escalation": {"model": "opus", "effort": "medium"},
    "buildAfterTriage": ["medium", "high"],
    "buildInTriageUpTo": 2,
    "trial": {"until": "2026-10-29", "complexity": "medium", "upTo": 3, "route": {"model": "sonnet", "effort": "high"}},
    "askEveryMinutes": 30,
    "chainUpTo": 3,
    "repeatUpTo": 2,
    "chainContextUpTo": 120000,
    "model": None,
    # Not the script's: it never pushes (item git-sync).
    "push": False,
    "pushTries": 3,
    # Not the script's: it ends on an empty queue (item auto-start).
    "autoStart": False,
    "autoStartMinutes": 10,
    # Not the script's, which has no project definition (item doc-change): "auto" runs a loop on
    # its tracker's definition as soon as it changes, "ask" holds the loop until the change is
    # accepted. The machine's to say, in its defaults or a loop's settings - never a project's.
    "acceptDefinition": "auto",
    # Not the script's (item project-setup): "auto" runs the setup script a project's definition
    # names for this system before its sessions, "off" never does - for a machine that has the
    # tools already. The machine's to say, as acceptDefinition is.
    "setup": "auto",
    # Not the script's, which has no voice messages (item voice-loop): the speech-to-text engine
    # that turns a recording in a comment into text before the loop takes an item, with that
    # engine's own keys (voice.py). "off" never transcribes, and leaves such items held.
    "transcribe": {"engine": "off"},
    # Not the script's (item transcribe-only): a loop that only transcribes those voice messages, and
    # never takes an item into work, runs a session or commits - for an account that can transcribe
    # beside loops that cannot. It needs transcribe's engine to be one.
    "transcribeOnly": False,
    # Not the script's, which only prints them (item leftfiles): a file changed before a session
    # and again by it is left uncommitted; once one has been left this many sessions in a row, or
    # this many hours, the loop takes no item until it is committed or stashed.
    "leftSessions": 3,
    "leftHours": 24,
    # Not the script's, which never knows a session was cut off (item smart-resume): how many times
    # a session cut off before its commit is taken up again as a run starts, before it is given
    # up and its changes left for the owner. 0 never takes one up.
    "resumeUpTo": 2,
    # Not the script's (item held-items): no item is begun, and no session taken up, while a drive the
    # loop writes to has fewer gigabytes free than this - or than a tenth of the drive, where that is
    # less. 0 never waits. The machine's to say, as the next is.
    "minFreeGB": 10,
    # Where sessions' scratch folders go, for a drive with more room than the app's data has: a
    # folder of its own for each loop is made in it. null is the loop's own folder.
    "scratchDir": None,
}

# Settings the app had once and has no more: still accepted where they were written - a machine's
# settings.json, a project's definition on the server - and dropped as they are read, so that a
# setting made obsolete never stops a loop from starting. maxIterations ended a run after so many
# items; a run now works until nothing can be worked (item no-limits). stopAtWeeklyUse stopped a loop
# at a share of the week; a worker's own weekly limit now pauses its loops there instead (item h87x).
RETIRED = ("maxIterations", "stopAtWeeklyUse")

# The run settings format 2 has no more in a machine's defaults or a loop's settings, each with where
# it went. A project's definition may still hold them, as older builds read it too.
GONE_SETTINGS = {
    "routes": "is gone: a worker's `work` says what each kind of work runs on, and a loop's `work` replaces rows of it",
    "codexRoutes": "is gone: a choice in a worker's or a loop's `work` names the engine and its model",
    "opencodeRoutes": "is gone: a choice in a worker's or a loop's `work` names the engine and its model",
    "escalation": "is gone: it is the row `retry` of a worker's or a loop's `work`",
    "autoWorkers": "is gone: a worker's `accounts` are those it picks from, and a choice's `priority` says which go first",
    "workerTags": "is gone: a loop's `accountTags` holds the same rules, by account",
    "trial": "is gone, with nothing in its place",
}
# The run settings only a format 2 loop has, as they name accounts: the rows of its worker's `work` it
# replaces, and the tags an item must and must not have for each account to take it.
LOOP_SETTINGS = ("work", "accountTags")
# As GONE_SETTINGS, for what a format 1 worker held.
GONE_WORKER = {
    "routes": "is gone: the worker's `work` says what each kind of work runs on",
    "levels": "is gone: a row left out of the worker's `work` is work it does not take",
}
# What is said of an account in format 2, and was of a worker in format 1; and of a worker only.
ACCOUNT_FIELDS = ("engine", "claude", "codex", "opencode", "signIn", "limits", "extraUsage", "prices")
WORKER_FIELDS = ("accounts", "overseer", "manager", "assignedOnly", "work")

# What acceptDefinition may be.
ACCEPT_DEFINITION = ("auto", "ask")

# What a worker's mode in autoWorkers may be.
AUTO_MODES = ("exclude", "include", "force")

# What setup may be.
SETUP = ("auto", "off")

# What transcribe's engine may be: voice.ENGINES, or off.
TRANSCRIBE_ENGINES = ("off", "whisper", "openai")


class ConfigError(Exception):
    """A setting that is missing or wrong, said as `<file>: <field>: <what is wrong>`."""

    def __init__(self, where: str, field: str, message: str):
        super().__init__(f"{where}: {field}: {message}" if field else f"{where}: {message}")
        self.where = where
        self.field = field
        self.message = message


# Where things live

@dataclass(frozen=True)
class Paths:
    config: Path
    data: Path

    @property
    def settings(self) -> Path:
        return self.config / "settings.json"


def paths() -> Paths:
    """This OS's places for the app's settings and its data, or both under AGENTLOOP_HOME."""
    home = os.environ.get("AGENTLOOP_HOME")
    if home:
        root = expand(home)
        return Paths(root / "config", root / "data")
    if sys.platform == "win32":
        roaming = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Paths(Path(roaming) / "agentloop", Path(local) / "agentloop")
    if sys.platform == "darwin":
        support = Path.home() / "Library" / "Application Support" / "agentloop"
        return Paths(support, support)
    return Paths(_xdg("XDG_CONFIG_HOME", ".config") / "agentloop", _xdg("XDG_STATE_HOME", ".local/state") / "agentloop")


def script_mutex(name: str) -> str:
    """The name of run-agent-loop.ps1's Windows mutex `name` - `Local\\run-agent-loop-<name>`, which
    the app takes too, so that it and the script keep out of each other's way. With
    AGENTLOOP_MUTEX_TAG set, the tag goes on the end: the tests set it for each process they run in,
    and the loops they start inherit it, so that test runs side by side, and a real loop on the same
    PC, never hold each other's mutexes. Nothing else sets it."""
    tag = os.environ.get("AGENTLOOP_MUTEX_TAG")
    return f"Local\\run-agent-loop-{name}" + (f"-{tag}" if tag else "")


def this_system() -> str:
    """This OS, as a project's `systems` names it."""
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def _xdg(variable: str, default: str) -> Path:
    # The XDG spec says a relative value is to be ignored.
    value = os.environ.get(variable)
    return Path(value) if value and Path(value).is_absolute() else Path.home() / default


def expand(path: str) -> Path:
    """A path as the settings write it: forward slashes, and a leading `~` for the home folder.
    Nothing else is expanded."""
    if path == "~":
        return Path.home()
    if path.startswith(("~/", "~\\")):
        return Path.home() / path[2:]
    return Path(path)


def home_relative(path: str | Path) -> str:
    """A path written as the settings write one: under `~` when it is in the home folder."""
    text = str(path).replace("\\", "/")
    home = str(Path.home()).replace("\\", "/").rstrip("/")
    same = (lambda a, b: a.lower() == b.lower()) if os.name == "nt" else (lambda a, b: a == b)
    if same(text, home):
        return "~"
    if same(text[: len(home) + 1], home + "/"):
        return "~/" + text[len(home) + 1:]
    return text


# Checking values

def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return (isinstance(value, (int, float))) and not isinstance(value, bool)


def _text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _check_route(where: str, field: str, value: Any) -> None:
    if not isinstance(value, dict):
        raise ConfigError(where, field, 'a route is {"model": ..., "effort": ...}')
    for key in value:
        if key not in ("model", "effort"):
            raise ConfigError(where, f"{field}.{key}", "a route has only model and effort")
    for key in ("model", "effort"):
        if not _text(value.get(key)):
            raise ConfigError(where, f"{field}.{key}", "missing, or not a name")


def _check_tags(where: str, at: str, value: Any, whose: str) -> None:
    """`workerTags`, or format 2's `accountTags`. A worker, an account or a tag not known now is
    kept: each may be added later, or was removed."""
    if not isinstance(value, dict):
        raise ConfigError(where, at, f'an object, each {whose}\'s name to {{"require": [tags], "exclude": [tags]}}')
    for name, rule in value.items():
        if not isinstance(rule, dict) or not set(rule) <= {"require", "exclude"}:
            raise ConfigError(where, f"{at}.{name}", '{"require": [tags], "exclude": [tags]}, either left out for none')
        for part, tags in rule.items():
            if not isinstance(tags, list) or not all(_text(t) for t in tags):
                raise ConfigError(where, f"{at}.{name}.{part}", "a list of the tracker's tags")
        both = sorted(set(rule.get("require") or []) & set(rule.get("exclude") or []))
        if both:
            raise ConfigError(where, f"{at}.{name}", f"both requires and excludes {', '.join(both)}: no item could be taken")


def check_run_settings(where: str, field: str, settings: Any, format: int = FORMAT, accounts: "list[Account] | None" = None) -> None:
    """One layer of run settings: only known keys, each of its type. A retired key is taken out of
    the layer, which is how it is dropped wherever settings are read, and from a file saved again.
    In format 2 the settings of GONE_SETTINGS are refused, saying where each went, and a loop's layer,
    which alone is given the machine's `accounts`, may have `work` and `accountTags`."""
    if settings is None:
        return
    if not isinstance(settings, dict):
        raise ConfigError(where, field, "the run settings are an object")
    for key in RETIRED:
        settings.pop(key, None)
    for key, value in settings.items():
        at = f"{field}.{key}"
        if format == WORK_FORMAT and key in GONE_SETTINGS:
            raise ConfigError(where, at, GONE_SETTINGS[key])
        if format == WORK_FORMAT and key in LOOP_SETTINGS:
            if accounts is None:
                raise ConfigError(where, at, "names accounts: it is set in a loop's settings, not for every loop")
            if key == "work":
                _work(where, at, value, accounts)
            else:
                _check_tags(where, at, value, "account")
            continue
        if key not in DEFAULTS:
            known = [name for name in DEFAULTS if format != WORK_FORMAT or name not in GONE_SETTINGS]
            known += LOOP_SETTINGS if accounts is not None else ()
            raise ConfigError(where, at, f"no such setting; the settings are {', '.join(known)}")
        if key == "routes":
            if not isinstance(value, dict):
                raise ConfigError(where, at, "routes is an object, a route for each of " + ", ".join(ROUTE_KEYS))
            for name, route in value.items():
                if name not in ROUTE_KEYS:
                    raise ConfigError(where, f"{at}.{name}", "no such route; the routes are " + ", ".join(ROUTE_KEYS))
                _check_route(where, f"{at}.{name}", route)
        elif key == "codexRoutes":
            settings[key] = _partial_routes(where, at, value, "Codex's default")
        elif key == "opencodeRoutes":
            settings[key] = _partial_routes(where, at, value, "the default")
        elif key == "autoWorkers":
            # A name no worker has is kept: the worker may be added later, or was removed.
            if not isinstance(value, dict):
                raise ConfigError(where, at, 'an object, each worker\'s name to ' + " | ".join(f'"{v}"' for v in AUTO_MODES))
            for name, mode in value.items():
                if mode not in AUTO_MODES:
                    raise ConfigError(where, f"{at}.{name}", " or ".join(f'"{v}"' for v in AUTO_MODES))
        elif key == "workerTags":
            _check_tags(where, at, value, "worker")
        elif key == "escalation":
            _check_route(where, at, value)
        elif key == "buildAfterTriage":
            if not isinstance(value, list) or any(c not in COMPLEXITIES for c in value):
                raise ConfigError(where, at, "a list of complexities: " + ", ".join(COMPLEXITIES))
        elif key == "trial":
            if value is None:
                continue
            if not isinstance(value, dict) or set(value) != {"until", "complexity", "upTo", "route"}:
                raise ConfigError(where, at, 'null, or {"until", "complexity", "upTo", "route"}')
            if not isinstance(value["until"], str) or not re.match(r"^\d{4}-\d{2}-\d{2}$", value["until"]):
                raise ConfigError(where, f"{at}.until", "a date, YYYY-MM-DD")
            if value["complexity"] not in COMPLEXITIES:
                raise ConfigError(where, f"{at}.complexity", "one of " + ", ".join(COMPLEXITIES))
            if not _is_int(value["upTo"]) or value["upTo"] < 0:
                raise ConfigError(where, f"{at}.upTo", "a whole number of points, 0 or more")
            _check_route(where, f"{at}.route", value["route"])
        elif key == "model":
            if value is not None and not _text(value):
                raise ConfigError(where, at, "null, or a model's name")
        elif key == "scratchDir":
            if value is not None and (not _text(value) or not expand(value).is_absolute()):
                raise ConfigError(where, at, "null, or a folder's full path")
        elif key == "acceptDefinition":
            if value not in ACCEPT_DEFINITION:
                raise ConfigError(where, at, " or ".join(f'"{v}"' for v in ACCEPT_DEFINITION))
        elif key == "setup":
            if value not in SETUP:
                raise ConfigError(where, at, " or ".join(f'"{v}"' for v in SETUP))
        elif key == "transcribe":
            if not isinstance(value, dict) or value.get("engine") not in TRANSCRIBE_ENGINES:
                raise ConfigError(where, at, '{"engine": ' + " | ".join(f'"{v}"' for v in TRANSCRIBE_ENGINES) + ", ...the engine's own keys}")
        elif key in ("push", "autoStart", "transcribeOnly"):
            if not isinstance(value, bool):
                raise ConfigError(where, at, "true or false")
        elif key in ("pushTries", "leftSessions"):
            if not _is_int(value) or value < 1:
                raise ConfigError(where, at, "a whole number, 1 or more")
        elif key in ("askEveryMinutes", "autoStartMinutes", "leftHours"):
            if not _is_number(value) or value <= 0:
                raise ConfigError(where, at, "a number above 0")
        elif not _is_int(value) or value < 0:
            raise ConfigError(where, at, "a whole number, 0 or more")


def _check_format(where: str, raw: dict) -> None:
    """What may be a machine's settings.json: format 1 alone, until a loop can run on format 2."""
    if raw.get("format") != FORMAT:
        raise ConfigError(where, "format", f"must be {FORMAT}, the only format this version runs on")


def _read_json(path: Path, where: str) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(where, "", "no such file") from None
    except OSError as error:
        raise ConfigError(where, "", f"cannot be read ({type(error).__name__})") from None
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        raise ConfigError(where, f"line {error.lineno}", f"not JSON: {error.msg}") from None
    if not isinstance(raw, dict):
        raise ConfigError(where, "", "must hold a JSON object")
    return raw


# The project

@dataclass
class Tracker:
    # The tracker's name on the Overseer server the loop's worker names. A tracker is kept nowhere
    # else: a file in a repository is no longer one (item simplify).
    server: str


@dataclass
class Project:
    """A project as the loop reads it: the definition beside its tracker, which the tracker mounts
    (item doc-read, `definition.py`)."""

    name: str
    tracker: Tracker
    repos: list[str]
    settings: dict
    raw: dict
    # The systems the project runs on; None for every one.
    systems: list[str] | None = None
    # The names of the folders the brief names that are not repositories, each loop placing them.
    places: list[str] = field(default_factory=list)
    # What each repository and place is, by its name: the line a person placing it reads.
    about: dict[str, str] = field(default_factory=dict)
    # What the project is: the definition's one description.
    description: str = ""
    # The definition's version as read.
    version: str | None = None
    # The folder the project's tools were fetched into, which holds them in `tools/` and which
    # `{bundle}` names - the name kept from when a project was a bundle folder, which definitions
    # already write (item tools-fetch); None when it lists no tools for this system.
    files: Path | None = None

    @property
    def tools(self) -> Path | None:
        return self.files / "tools" if self.files else None

    def repo_names(self) -> list[str]:
        """Every repository name the project uses."""
        return list(self.repos)


def entry_names(entries: list | None) -> tuple[list[str], dict[str, str]]:
    """A checked list of repositories or places - each a bare name, or {"name", "about"} - as
    their names in order, and the about of each that gives one."""
    names: list[str] = []
    about: dict[str, str] = {}
    for entry in entries or []:
        if isinstance(entry, dict):
            names.append(entry["name"])
            if entry.get("about"):
                about[entry["name"]] = entry["about"]
        else:
            names.append(entry)
    return names, about


def _check_entries(where: str, key: str, entries: list, what: str, more: tuple[str, ...] = ()) -> list[str]:
    """A list of repositories or places, each a bare name or {"name", "about"}: their names. A
    repository may also name its `url` and `branch` (item clone), given as `more`."""
    names = []
    for index, entry in enumerate(entries):
        at = f"{key}[{index}]"
        if isinstance(entry, dict):
            if set(entry) - {"name", "about", *more}:
                shape = ", ".join(f'"{f}"' for f in ("name", "about", *more))
                raise ConfigError(where, at, f'a {what} is its name, or {{{shape}}}')
            if entry.get("about") is not None and not isinstance(entry["about"], str):
                raise ConfigError(where, f"{at}.about", f"a line saying what the {what} is")
            for field in more:
                if entry.get(field) is not None and not isinstance(entry[field], str):
                    raise ConfigError(where, f"{at}.{field}", "text")
            name = entry.get("name")
            at = f"{at}.name"
        else:
            name = entry
        if not isinstance(name, str) or not NAME.match(name):
            raise ConfigError(where, at, f"a {what}'s name: lower case letters, digits, - and _")
        names.append(name)
    return names


def check_project(raw: dict, where: str) -> None:
    """What a project's definition holds: its repositories, places, systems and run settings."""
    repos = raw.get("repos")
    if not isinstance(repos, list):
        raise ConfigError(where, "repos", "a list of repository names")
    names = _check_entries(where, "repos", repos, "repository", ("url", "branch"))
    if len(set(names)) != len(names):
        raise ConfigError(where, "repos", "names a repository twice")
    if not names:
        raise ConfigError(where, "repos", "names no repository for the sessions to run in")
    for repo in names:
        if repo in RESERVED:
            raise ConfigError(where, "repos", f'"{repo}" is a name the app fills in itself; name the repository otherwise')
    systems = raw.get("systems")
    if systems is not None:
        if not isinstance(systems, list) or not systems or any(s not in SYSTEMS for s in systems):
            raise ConfigError(where, "systems", "absent for every system, or a list of " + ", ".join(SYSTEMS))
    places = raw.get("places")
    if places is not None:
        if not isinstance(places, list):
            raise ConfigError(where, "places", "a list of the names of folders that are not repositories")
        place_names = _check_entries(where, "places", places, "place")
        for index, place in enumerate(place_names):
            if place in RESERVED or place in names:
                raise ConfigError(where, f"places[{index}]", f'"{place}" is a repository\'s name, or one the app fills in itself')
        if len(set(place_names)) != len(place_names):
            raise ConfigError(where, "places", "names a place twice")
    if raw.get("summary") is not None and not isinstance(raw["summary"], str):
        raise ConfigError(where, "summary", "what the project is to the projects that use it, as text")
    uses = raw.get("uses")
    if uses is not None:
        if not isinstance(uses, list):
            raise ConfigError(where, "uses", "a list of the projects this one uses, each named as its tracker is")
        used = _check_entries(where, "uses", uses, "project")
        if len(set(used)) != len(used):
            raise ConfigError(where, "uses", "names a project twice")
    check_tools(raw.get("tools"), where)
    if isinstance(raw.get("settings"), dict):
        for key in LOOP_SETTINGS:
            if key in raw["settings"]:
                raise ConfigError(where, f"settings.{key}", "names a machine's accounts: it is set in a loop's settings, not a project's")
    check_run_settings(where, "settings", raw.get("settings"))
    # Whether a changed definition runs before anyone has looked is for the person running the
    # loop to say, not for the project that changes it (item doc-change) - and so is whether a
    # loop only transcribes, which would leave a project with no loop to work it (item transcribe-only).
    if isinstance(raw.get("settings"), dict):
        for key in ("acceptDefinition", "setup", "transcribeOnly", "autoWorkers", "minFreeGB", "scratchDir"):
            if key in raw["settings"]:
                raise ConfigError(where, f"settings.{key}", "is for each machine to set, in its defaults or a loop's settings, not a project")
        if "workerTags" in raw["settings"]:
            raise ConfigError(where, "settings.workerTags", "names a machine's workers: it is set in a loop's settings, not a project's")


# A tool's hash, as a definition's manifest gives it: sha256, in lower-case hex.
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def tool_path_problem(path: object) -> str | None:
    """What is wrong with a tool's path in a definition's manifest, or None: it is relative, with
    `/` between plain names, as the server keeps files beside a document (overseer:definition-files)
    - so that it cannot name a file outside the folder the tools are fetched into."""
    if not isinstance(path, str) or not path:
        return "a path relative to the definition's tools, such as tests/probe.py"
    if "\\" in path or ":" in path or path.startswith("/"):
        return "a relative path with / between its parts, no drive and no root"
    if any(part in ("", ".", "..") for part in path.split("/")):
        return "a relative path of plain names, with no . or .. and no empty part"
    return None


def check_tools(tools: object, where: str) -> None:
    """A definition's tools (item tools-fetch): absent, or a list of {"file", "sha256", "systems"},
    each file named once, its hash sha256 in hex, its systems a list of known ones - empty for
    every system."""
    if tools is None:
        return
    if not isinstance(tools, list):
        raise ConfigError(where, "tools", "a list of the project's tool files")
    seen: set[str] = set()
    for index, tool in enumerate(tools):
        field_name = f"tools[{index}]"
        if not isinstance(tool, dict):
            raise ConfigError(where, field_name, "a file, its sha256 and the systems it is for")
        problem = tool_path_problem(tool.get("file"))
        if problem:
            raise ConfigError(where, f"{field_name}.file", problem)
        if tool["file"].lower() in seen:
            raise ConfigError(where, "tools", f"names {tool['file']} twice")
        seen.add(tool["file"].lower())
        if not isinstance(tool.get("sha256"), str) or not SHA256.match(tool["sha256"]):
            raise ConfigError(where, f"{field_name}.sha256", "the file's sha256, 64 lower-case hex digits")
        systems = tool.get("systems")
        if not isinstance(systems, list) or any(s not in SYSTEMS for s in systems):
            raise ConfigError(where, f"{field_name}.systems", "empty for every system, or some of " + ", ".join(SYSTEMS))
        if "setup" in tool and tool["setup"] is not True:
            raise ConfigError(where, f"{field_name}.setup", "true, or absent")
    # At most one setup script for each system (item project-setup): which of two would be the
    # one to run is not for the app to guess.
    for system in SYSTEMS:
        setups = [t["file"] for t in tools if t.get("setup") and (not t["systems"] or system in t["systems"])]
        if len(setups) > 1:
            raise ConfigError(where, "tools", f"marks {' and '.join(setups)} both as the setup for {system}; one system has one setup")


def tools_here(raw: dict) -> list[dict]:
    """The tools a definition lists for this machine's system: those for every system, and those
    that name it."""
    here = this_system()
    return [t for t in raw.get("tools") or [] if not t.get("systems") or here in t["systems"]]


def setup_tool(raw: dict) -> dict | None:
    """The tool a definition marks as the setup script for this machine's system (item
    project-setup), or None when it marks none."""
    return next((t for t in tools_here(raw) if t.get("setup")), None)


# Machine settings

class _SignedIn:
    """What a format 2 account and a format 1 worker, which is its account too, both answer of the
    sign-in and the limits they hold."""

    sign_in: dict | None
    limits: dict | None
    extra_usage: bool

    @property
    def enforced_limits(self) -> dict | None:
        """Its limits as the loop holds them: with the extra usage's, 0, unless `extra_usage`
        allows it, which wins over a `limits.overage` of older settings. The extra usage's comes
        first, so that a worker on it is said to be past that, which no approval lifts, rather than
        past a window whose approval would not let it go on."""
        limits = {k: v for k, v in (self.limits or {}).items() if k != "overage"}
        if not self.extra_usage:
            limits = {"overage": 0.0, **limits}
        return limits or None

    @property
    def sign_in_kind(self) -> str | None:
        """`token`, `apiKey`, or None for the folder's login."""
        return next(iter(self.sign_in)) if self.sign_in else None

    @property
    def sign_in_variable(self) -> str | None:
        return next(iter(self.sign_in.values())) if self.sign_in else None


@dataclass
class Account(_SignedIn):
    """One sign-in to one provider, and how much of it may be used (format 2). Each field is what
    the worker's of the same name is in format 1."""

    name: str
    engine: str = "claude"
    claude: str | None = None
    codex: str | None = None
    opencode: str | None = None
    sign_in: dict | None = None
    limits: dict | None = None
    extra_usage: bool = False
    prices: dict = field(default_factory=dict)


@dataclass
class Worker(_SignedIn):
    """Who does a loop's work. In format 1 it is its account too; in format 2 it has `accounts` and
    `work` in place of the fields an Account has, and of `routes` and `levels`."""

    name: str
    claude: str | None
    overseer: dict | None
    # The Overseer username whose items this worker's loops take first, before items flagged first.
    manager: str | None = None
    # How its sessions sign in when not by the folder's own login (item claude-container):
    # {"token": VAR}, on Claude only, or {"apiKey": VAR}, VAR naming the environment variable that holds the secret.
    # The secret itself is never in the settings.
    sign_in: dict | None = None
    # The share of each usage window its loops may use before they pause, until the window resets
    # or going on past it is approved (item h87x): {"five_hour": 0.8, "seven_day": 0.9}, any window
    # a report names, and "overage", the extra usage, whose one limit is 0.
    limits: dict | None = None
    # Whether its sessions may go on into extra usage, billed past the plan's allowance (item
    # 83ys). False by default: a loop pauses, or ends the session at work, once a report says extra
    # usage is being used, and no approval on the page lets it go on.
    extra_usage: bool = False
    # Whether its loops take only the items for the account its key signs in as, by their `for`
    # column or a mention, and leave those for no one to other loops (item assigned-only).
    assigned_only: bool = False
    # The program its sessions run on, and on Codex the account's folder, as `claude` is on Claude
    # (items codex-engine, codex-worker), and `opencode` on OpenCode Go (item opencode-go): those
    # that are not its engine's are None.
    engine: str = "claude"
    codex: str | None = None
    # Its own model, effort or both for the routes it names, laid over the loop's (item
    # codex-worker): {"high": {"model": ..., "effort": ...}}.
    routes: dict = field(default_factory=dict)
    # On Codex and OpenCode Go, what each model's tokens cost, in dollars per million (item codex-usage):
    # {"gpt-x": {"input": 1.0, "cachedInput": 0.1, "output": 8.0}}. Codex says only the tokens.
    prices: dict = field(default_factory=dict)
    opencode: str | None = None
    # The complexities, out of COMPLEXITIES, of the items its loops may take, an item with none yet
    # being `unassigned` (item worker-levels). None for all of them.
    levels: list[str] | None = None
    # Format 2: the names of the accounts it may use, and for each kind of work it takes, by
    # WORK_ROWS, the choices of what runs it, as `_work` gives them (`work.choices` fills them in).
    accounts: list[str] = field(default_factory=list)
    work: dict[str, list[dict]] = field(default_factory=dict)


# What a worker's `signIn` may name, and the variable claude reads each from.
SIGN_IN = {"token": "CLAUDE_CODE_OAUTH_TOKEN", "apiKey": "ANTHROPIC_API_KEY"}
VARIABLE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# The programs a worker's sessions may run on, each also the name of the worker's setting that
# holds its account's folder (engine.py).
ENGINES = ("claude", "codex", "opencode")
# How a message names each.
ENGINE_LABELS = {"claude": "Claude", "codex": "Codex", "opencode": "OpenCode Go"}


@dataclass
class Loop:
    name: str
    project: str
    worker: str
    repos: dict[str, str]
    settings: dict
    # Each folder the project names that is not a repository, by its name: never git-checked or
    # committed.
    places: dict[str, str] = field(default_factory=dict)
    # The loop this one is a copy of: what it does not give itself is that loop's. Its fields here
    # are the two put together; the settings' raw dict holds only its own.
    like: str | None = None
    # The tracker the loop reads its project's definition from, as the server names it - the
    # project being its file name without `.os` (item doc-read). Every loop has one: the empty
    # default is only for building a Loop in code before its tracker is known.
    tracker: str = ""
    # The Overseer server and key file this loop reaches its tracker with, {"server", "keyFile"},
    # when they are not its worker's: a tracker on another server than the worker's (item
    # loop-from-url). None for the worker's.
    overseer: dict | None = None


# What a loop's `worker` names to have its worker picked for it, before each item it takes afresh,
# among the workers that reach its tracker as it does (item auto-worker-choice, choose.py).
AUTO = "auto"


def auto_base(settings: "Settings", loop: Loop) -> "Worker | None":
    """The worker an auto loop reaches its tracker as, and starts on until its first pick: any, when
    the loop names its own server and key file, else one that names a server - the default worker
    if it will do, else the first that does. A Claude worker when one will do, since a worker that
    `autoWorkers` does not name takes part only on Claude; else a worker on another engine, for a
    machine whose auto loops are on those alone (item auto-select-agent-modes). None when no
    worker would do."""
    able = [w for w in settings.workers if loop.overseer or w.overseer]
    default = settings.default_worker
    for group in ([w for w in able if w.engine == "claude"], able):
        if default in group:
            return default
        if group:
            return group[0]
    return None


def loop_worker(settings: "Settings", loop: Loop, worker: str | None = None) -> "Worker | None":
    """The worker a loop - or a run of it on the worker named in place of its own - is on: for
    `auto`, its base worker (`auto_base`)."""
    name = worker or loop.worker
    return auto_base(settings, loop) if name == AUTO else settings.worker(name)


def overseer_for(settings: "Settings", loop: Loop, worker: str | None = None) -> dict | None:
    """The server and key file a loop reaches its tracker with: its own, else its worker's - or
    the worker's named in place of it, for a run on another worker. None when neither names one."""
    if loop.overseer:
        return loop.overseer
    found = loop_worker(settings, loop, worker)
    return found.overseer if found else None


def session_overseer(loop: Loop, worker: "Worker", reach: dict | None) -> dict | None:
    """The server and key file a session on `worker` reaches the tracker with, so that what it writes
    there is by that worker's account (item rww3): the loop's own, when it names one, else the
    worker's. `reach` is what the loop itself reaches the tracker with, and is the session's too when
    the worker names none on that server: settings changed under a running loop never send a session
    to another server than the loop's."""
    if not reach or loop.overseer or not worker.overseer:
        return reach
    theirs = worker.overseer
    same = str(theirs.get("server") or "").rstrip("/") == str(reach.get("server") or "").rstrip("/")
    return theirs if same else reach


def parse_address(text: str) -> tuple[str | None, str]:
    """A tracker's address as a person copies it, made (server, document): Overseer's page at a
    document, `https://host[:port][/prefix]/doc/<document>` or `...?doc=<document>`, as its
    `documentName` reads one; or the document's name alone, `alice/projects/x.os`, the server then
    None - the worker's. Raises ConfigError for anything else, or a document that is no tracker."""
    text = (text or "").strip()
    where, field = "the address", "address"
    accepted = "Overseer's address of the tracker (https://host/doc/alice/projects/x.os), or its name there (alice/projects/x.os)"
    if not text:
        raise ConfigError(where, field, f"missing: {accepted}")
    server: str | None = None
    document = text
    if "://" in text:
        parts = urllib.parse.urlsplit(text)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ConfigError(where, field, f"not an http or https address: {accepted}")
        path = urllib.parse.unquote(parts.path)
        query = urllib.parse.parse_qs(parts.query).get("doc")
        if "/doc/" in path:
            prefix, _, document = path.partition("/doc/")
        elif query:
            # The page at its folder, or at a file of it (`/index.html?doc=...`): the server is the folder.
            prefix, document = path, query[0]
            if "." in prefix.rsplit("/", 1)[-1]:
                prefix = prefix.rsplit("/", 1)[0]
        else:
            raise ConfigError(where, field, f"names no document: {accepted}")
        server = f"{parts.scheme}://{parts.netloc}{prefix.rstrip('/')}"
    document = document.strip().strip("/")
    if tracker_project(document) is None or "\\" in document or any(p in ("", ".", "..") for p in document.split("/")):
        raise ConfigError(where, field, f"{document or 'it'} is not a tracker: {accepted}")
    return server, document


def tracker_project(tracker: str) -> str | None:
    """The project a tracker's name gives - `alice/projects/x.os` is `x` - or None when it names
    no tracker: not a `.os`, or not a project's name before it."""
    leaf = tracker.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    if not leaf.endswith(".os"):
        return None
    name = leaf[: -len(".os")]
    return name if NAME.match(name) else None


@dataclass
class Settings:
    path: Path
    raw: dict
    workers: list[Worker] = field(default_factory=list)
    loops: list[Loop] = field(default_factory=list)
    defaults: dict = field(default_factory=dict)
    # The claude to run, for a PC where it is not on PATH; None finds it there.
    claude: str | None = None
    # The codex to run, in the same way.
    codex: str | None = None
    # The worker a loop made on the page starts with; None is the first (item accounts).
    default_worker_name: str | None = None
    # Whether claude and codex are kept up to date (cliupdate.py).
    update_clis: bool = True
    # The loops in the order and the groups a person put them in on the page (item loop-tree): each
    # entry a loop's name or {"name", "loops"}, a group. Only loops that are there, once each.
    loop_tree: list = field(default_factory=list)
    # The accounts, in format 2; a format 1 file has none, each worker being its own.
    accounts: list[Account] = field(default_factory=list)

    def account(self, name: str) -> Account | None:
        return next((a for a in self.accounts if a.name == name), None)

    def worker(self, name: str) -> Worker | None:
        return next((w for w in self.workers if w.name == name), None)

    @property
    def default_worker(self) -> Worker | None:
        if self.default_worker_name:
            return self.worker(self.default_worker_name)
        return self.workers[0] if self.workers else None

    def loop(self, name: str) -> Loop | None:
        return next((l for l in self.loops if l.name == name), None)

    def copies(self, name: str) -> list[str]:
        """The loops that are copies of `name`: what keeps it from being deleted or renamed."""
        return [l.name for l in self.loops if l.like == name]


def empty_settings() -> dict:
    return {"format": FORMAT, "workers": [], "loops": [], "defaults": {}}


def load_settings(path: Path | None = None) -> Settings:
    """This machine's settings.json; a missing one is an empty one."""
    path = path or paths().settings
    raw = _read_json(path, path.name) if path.exists() else empty_settings()
    _check_format(path.name, raw)
    return parse_settings(raw, path)


WINDOW = re.compile(r"^[a-z][a-z0-9_]*$")


def _limits(where: str, at: str, raw) -> dict | None:
    """A worker's `limits`: null, or each window's share, 0 to 1, or null for none. The extra
    usage, `overage`, is reported as used or not and never as a share, so its one limit is 0."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ConfigError(where, at, 'null, or each window\'s share, as {"five_hour": 0.8, "seven_day": 0.9}')
    limits = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not WINDOW.match(key):
            raise ConfigError(where, at, f"{key!r} is not a window's name: lower case letters, digits and _")
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
            raise ConfigError(where, f"{at}.{key}", "a share from 0 to 1, or null for none")
        if key == "overage" and value != 0:
            raise ConfigError(where, f"{at}.{key}", "0 for none, or null: claude reports whether extra usage is used, not how much")
        limits[key] = float(value)
    return limits or None


def _worker_routes(where: str, at: str, raw: Any) -> dict:
    """A worker's `routes`: for each route it names, a model, an effort or both. What it leaves
    out, or gives as null, is the loop's."""
    return _partial_routes(where, at, raw, "the loop's")


def _partial_routes(where: str, at: str, raw: Any, beneath: str) -> dict:
    """Routes laid over others, a worker's or the run setting `codexRoutes` or `opencodeRoutes`: for each route named,
    a model, an effort or both, what is left out or null being `beneath`'s. The nulls are dropped."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError(where, at, "null, or an object with a route for any of " + ", ".join(ROUTE_KEYS))
    routes = {}
    for name, route in raw.items():
        if name not in ROUTE_KEYS:
            raise ConfigError(where, f"{at}.{name}", "no such route; the routes are " + ", ".join(ROUTE_KEYS))
        if not isinstance(route, dict):
            raise ConfigError(where, f"{at}.{name}", 'a route is {"model": ..., "effort": ...}, either left out for ' + beneath)
        for key, value in route.items():
            if key not in ("model", "effort"):
                raise ConfigError(where, f"{at}.{name}.{key}", "a route has only model and effort")
            if value is not None and not _text(value):
                raise ConfigError(where, f"{at}.{name}.{key}", "a name, or null for " + beneath)
        routes[name] = {key: value for key, value in route.items() if value is not None}
    return routes


def _prices(where: str, at: str, raw: Any, its_engine: str, what: str) -> dict:
    """An account's or a worker's `prices`: for each model it names, all three, since a cost made of
    two of them would be a wrong one."""
    if raw is None:
        return {}
    if its_engine == "claude":
        raise ConfigError(where, at, f"this {what} runs on Claude, which says what its sessions cost: prices are a Codex {what}'s or an OpenCode Go one's")
    each = '{"input": 1.0, "cachedInput": 0.1, "output": 8.0}, dollars per million tokens'
    if not isinstance(raw, dict):
        raise ConfigError(where, at, f"null, or for each model {each}")
    prices = {}
    for model, price in raw.items():
        if not isinstance(price, dict) or set(price) != {"input", "cachedInput", "output"}:
            raise ConfigError(where, f"{at}.{model}", each)
        for key, value in price.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < float("inf"):
                raise ConfigError(where, f"{at}.{model}.{key}", "dollars per million tokens, 0 or more")
        prices[model] = {key: float(value) for key, value in price.items()}
    return prices


def _levels(where: str, at: str, raw: Any) -> list[str] | None:
    """A worker's `levels`, in the scale's order; None, no limit, when it names every one. An empty
    list would be a worker that takes nothing, which is said rather than kept."""
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw or any(c not in COMPLEXITIES for c in raw):
        raise ConfigError(where, at, "one or more of the levels its loops may take: " + ", ".join(COMPLEXITIES) + "; absent or null for all")
    levels = [c for c in COMPLEXITIES if c in raw]
    return levels if len(levels) < len(COMPLEXITIES) else None


def _account_fields(where: str, at: str, w: dict, what: str) -> dict:
    """What says which account something signs in to and how much of it may be used, checked: a
    format 2 account's, or a format 1 worker's, as `what` names it. By the fields of Account."""
    its_engine = w.get("engine") or "claude"
    if its_engine not in ENGINES:
        raise ConfigError(where, f"{at}.engine", " or ".join(f'"{v}"' for v in ENGINES) + ", the program its sessions run on")
    claude, codex, opencode = (w.get(name) for name in ENGINES)
    # One engine's folder on an account of another is an account set up as something it is not.
    for folder in ENGINES:
        if w.get(folder) is not None and folder != its_engine:
            raise ConfigError(where, f"{at}.{folder}", f'this {what} runs on {ENGINE_LABELS[its_engine]}: its folder goes in {its_engine}, '
                                                       f'unless its engine is "{folder}"')
    if claude is not None and not _text(claude):
        raise ConfigError(where, f"{at}.claude", "the Claude config folder, or null for the default account")
    if codex is not None and not _text(codex):
        raise ConfigError(where, f"{at}.codex", "the Codex folder, CODEX_HOME, or null for ~/.codex")
    if opencode is not None and not _text(opencode):
        raise ConfigError(where, f"{at}.opencode", "the Codex folder its sessions run in, or null for ~/.codex-opencode")
    sign_in = w.get("signIn")
    if sign_in is not None and not (
        isinstance(sign_in, dict) and len(sign_in) == 1 and next(iter(sign_in)) in SIGN_IN
        and isinstance(next(iter(sign_in.values())), str) and VARIABLE.match(next(iter(sign_in.values())))
    ):
        raise ConfigError(where, f"{at}.signIn",
                          "null for the folder's login, or {\"token\": VARIABLE} or {\"apiKey\": VARIABLE}: "
                          "the name of the environment variable holding it, never the secret")
    if sign_in is not None and its_engine == "opencode" and "token" in sign_in:
        raise ConfigError(where, f"{at}.signIn", f'a token is Claude\'s: an OpenCode Go {what} signs in with {{"apiKey": VARIABLE}}')
    if sign_in is not None and its_engine == "codex" and "token" in sign_in:
        raise ConfigError(where, f"{at}.signIn", f"a token is Claude's: a Codex {what} signs in by its folder's login, or with "
                          '{"apiKey": VARIABLE}')
    limits = _limits(where, f"{at}.limits", w.get("limits"))
    extra_usage = w.get("extraUsage", False)
    if extra_usage is None:
        extra_usage = False
    if not isinstance(extra_usage, bool):
        raise ConfigError(where, f"{at}.extraUsage", "true to let its sessions use extra usage, billed past the plan; false or absent for none")
    return {"engine": its_engine, "claude": claude, "codex": codex, "opencode": opencode, "sign_in": sign_in,
            "limits": limits, "extra_usage": extra_usage,
            "prices": _prices(where, f"{at}.prices", w.get("prices"), its_engine, what)}


def _names(where: str, at: str, raw: Any, accounts: list[Account]) -> list[str]:
    """A list of accounts by name, each one there is, once."""
    if not isinstance(raw, list):
        raise ConfigError(where, at, "a list of accounts' names")
    for index, name in enumerate(raw):
        if not any(a.name == name for a in accounts):
            raise ConfigError(where, f"{at}[{index}]", f"no account named {json.dumps(name)}")
        if name in raw[:index]:
            raise ConfigError(where, f"{at}[{index}]", f'names "{name}" twice')
    return list(raw)


def _choice(where: str, at: str, raw: Any, accounts: list[Account], its: list[str] | None) -> dict:
    """One choice of a row, checked, with what it gives as null left out and its priority filled in.
    `its` is the accounts of the worker whose row it is, the only ones it may name; None in a loop,
    whose copy may be on another worker."""
    shape = '{"engine": ... or "accounts": [...], "model", "effort", "priority"}'
    if not isinstance(raw, dict):
        raise ConfigError(where, at, f"a choice is {shape}")
    for key in raw:
        if key not in ("engine", "accounts", "model", "effort", "priority"):
            raise ConfigError(where, f"{at}.{key}", f"no such field: a choice is {shape}")
    choice = {key: value for key, value in raw.items() if value is not None}
    if ("engine" in choice) == ("accounts" in choice):
        raise ConfigError(where, at, "names either an engine, for any of the worker's accounts on it, or accounts, and not both")
    if "engine" in choice:
        if choice["engine"] not in ENGINES:
            raise ConfigError(where, f"{at}.engine", " or ".join(f'"{v}"' for v in ENGINES))
    else:
        names = choice["accounts"] = _names(where, f"{at}.accounts", choice["accounts"], accounts)
        if not names:
            raise ConfigError(where, f"{at}.accounts", "names no account")
        if its is not None:
            for index, name in enumerate(names):
                if name not in its:
                    raise ConfigError(where, f"{at}.accounts[{index}]", f'"{name}" is not one of this worker\'s accounts')
        # A model is one provider's, so the accounts that may run it are on one.
        on = {a.engine for a in accounts if a.name in names}
        if len(on) > 1:
            raise ConfigError(where, f"{at}.accounts", "are on " + " and ".join(ENGINE_LABELS[e] for e in ENGINES if e in on)
                              + ": a choice's accounts are all on one engine, since its model is")
    for key in ("model", "effort"):
        if key in choice and not _text(choice[key]):
            raise ConfigError(where, f"{at}.{key}", "a name, or left out")
    priority = choice.setdefault("priority", 1)
    if not _is_int(priority) or priority < 1:
        raise ConfigError(where, f"{at}.priority", "a whole number, 1 or more; the lowest goes first")
    return choice


def _work(where: str, at: str, raw: Any, accounts: list[Account], its: list[str] | None = None) -> dict[str, list[dict]]:
    """A worker's `work`, or a loop's rows over it: each row it names as a list of choices, one
    alone being a list of one. A row that is null or empty is an empty list: work not taken."""
    if not isinstance(raw, dict):
        raise ConfigError(where, at, "an object with a row for any of " + ", ".join(WORK_ROWS))
    rows = {}
    for row, given in raw.items():
        if row not in WORK_ROWS:
            went = {"escalation": "; escalation is now retry", "unassigned": "; unassigned is now triage for items, and merge for merges"}
            raise ConfigError(where, f"{at}.{row}", "no such row; the rows are " + ", ".join(WORK_ROWS) + went.get(row, ""))
        if given is None:
            rows[row] = []
        elif isinstance(given, list):
            rows[row] = [_choice(where, f"{at}.{row}[{index}]", c, accounts, its) for index, c in enumerate(given)]
        else:
            rows[row] = [_choice(where, f"{at}.{row}", given, accounts, its)]
    return rows


def _accounts(where: str, raw: dict) -> list[Account]:
    """A format 2 file's accounts."""
    accounts: list[Account] = []
    for index, a in enumerate(_list(raw, "accounts", where)):
        at = f"accounts[{index}]"
        if not isinstance(a, dict):
            raise ConfigError(where, at, "an account is an object")
        name = a.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            raise ConfigError(where, f"{at}.name", "missing, or not lower case letters, digits, - and _")
        if any(other.name == name for other in accounts):
            raise ConfigError(where, f"{at}.name", f'a second account named "{name}"')
        for key in WORKER_FIELDS:
            if key in a:
                raise ConfigError(where, f"{at}.{key}", "is a worker's, not an account's")
        for key, went in GONE_WORKER.items():
            if key in a:
                raise ConfigError(where, f"{at}.{key}", went)
        accounts.append(Account(name, **_account_fields(where, at, a, "account")))
    return accounts


def parse_settings(raw: dict, path: Path) -> Settings:
    """The settings checked, in either format. Only `load_settings` and `save_settings` hold to the
    one a loop can run on."""
    where = path.name
    form = raw.get("format")
    if form not in (FORMAT, WORK_FORMAT) or isinstance(form, bool):
        raise ConfigError(where, "format", f"must be {FORMAT} or {WORK_FORMAT}, the formats this version reads")
    apart = form == WORK_FORMAT
    # Local bundles are gone (item drop-bundle-source). An empty list, as settings written before
    # then hold, means nothing and is let be; one that names a bundle is a loop that would no
    # longer run, so it is said rather than ignored.
    bundles = raw.get("bundles")
    if bundles not in (None, []):
        raise ConfigError(where, "bundles", "local bundles are gone: a project is read from its tracker. Add each loop "
                          "from its tracker (agentloop add), then take the bundles out of the settings")

    accounts = _accounts(where, raw) if apart else []
    workers = []
    for index, w in enumerate(_list(raw, "workers", where)):
        at = f"workers[{index}]"
        if not isinstance(w, dict):
            raise ConfigError(where, at, "a worker is an object")
        name = w.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            raise ConfigError(where, f"{at}.name", "missing, or not lower case letters, digits, - and _")
        if any(other.name == name for other in workers):
            raise ConfigError(where, f"{at}.name", f'a second worker named "{name}"')
        if name == AUTO and not apart:
            raise ConfigError(where, f"{at}.name", f'"{AUTO}" is not a worker name: a loop names it to have its worker picked for it')
        overseer = w.get("overseer")
        if overseer is not None:
            if not isinstance(overseer, dict) or not _text(overseer.get("server")) or not _text(overseer.get("keyFile")):
                raise ConfigError(where, f"{at}.overseer", 'null, or {"server": address, "keyFile": path}')
        manager = w.get("manager")
        if manager is not None and (not isinstance(manager, str) or not NAME.match(manager)):
            raise ConfigError(where, f"{at}.manager", "null, or an Overseer username: lower case letters, digits, - and _")
        assigned_only = w.get("assignedOnly", False)
        if assigned_only is None:
            assigned_only = False
        if not isinstance(assigned_only, bool):
            raise ConfigError(where, f"{at}.assignedOnly", "true for its loops to take only the items assigned to its account; false or absent for those for no one too")
        if apart:
            for key in ACCOUNT_FIELDS:
                if key in w:
                    raise ConfigError(where, f"{at}.{key}", "is an account's: set it in `accounts`, and name the account in the worker's `accounts`")
            for key, went in GONE_WORKER.items():
                if key in w:
                    raise ConfigError(where, f"{at}.{key}", went)
            its = _names(where, f"{at}.accounts", [] if w.get("accounts") is None else w["accounts"], accounts)
            work = _work(where, f"{at}.work", {} if w.get("work") is None else w["work"], accounts, its)
            workers.append(Worker(name, None, overseer, manager, assigned_only=assigned_only, accounts=its,
                                  work={row: choices for row, choices in work.items() if choices}))
            continue
        workers.append(Worker(name, overseer=overseer, manager=manager, assigned_only=assigned_only,
                              routes=_worker_routes(where, f"{at}.routes", w.get("routes")),
                              levels=_levels(where, f"{at}.levels", w.get("levels")),
                              **_account_fields(where, at, w, "worker")))

    # Each loop's own keys checked first, then each copy filled in from the loop it is like, which
    # may come after it in the file.
    raws: list[dict] = []
    for index, l in enumerate(_list(raw, "loops", where)):
        at = f"loops[{index}]"
        if not isinstance(l, dict):
            raise ConfigError(where, at, "a loop is an object")
        name = l.get("name")
        if not isinstance(name, str) or not NAME.match(name):
            raise ConfigError(where, f"{at}.name", "missing, or not lower case letters, digits, - and _")
        if any(other["name"] == name for other in raws):
            raise ConfigError(where, f"{at}.name", f'a second loop named "{name}"')
        like = l.get("like")
        if like is not None and (not isinstance(like, str) or not NAME.match(like)):
            raise ConfigError(where, f"{at}.like", "the name of the loop this one is a copy of")
        if "project" in l:
            raise ConfigError(where, f"{at}.project", "names a local bundle, and bundles are gone: a loop names its "
                              "tracker. Add the loop again from its tracker (agentloop add)")
        if "tracker" in l or like is None:
            if not isinstance(l.get("tracker"), str) or tracker_project(l["tracker"]) is None:
                raise ConfigError(where, f"{at}.tracker", "the tracker's name on the server, e.g. alice/projects/x.os")
        if like is None or "worker" in l:
            if (apart or l.get("worker") != AUTO) and not any(w.name == l.get("worker") for w in workers):
                went = ": auto is gone, as every worker picks from its own accounts" if l.get("worker") == AUTO else ""
                raise ConfigError(where, f"{at}.worker", f'no worker named "{l.get("worker")}"{went}')
        repos = l.get("repos", {})
        if not isinstance(repos, dict):
            raise ConfigError(where, f"{at}.repos", "an object from repository names to folders")
        for repo, folder in repos.items():
            if not NAME.match(repo):
                raise ConfigError(where, f"{at}.repos.{repo}", "not a repository name: lower case letters, digits, - and _")
            if not _text(folder):
                raise ConfigError(where, f"{at}.repos.{repo}", "the folder the repository is in on this PC")
        places = l.get("places", {})
        if not isinstance(places, dict):
            raise ConfigError(where, f"{at}.places", "an object from place names to folders")
        for place, folder in places.items():
            if not NAME.match(place):
                raise ConfigError(where, f"{at}.places.{place}", "not a place's name: lower case letters, digits, - and _")
            if not _text(folder):
                raise ConfigError(where, f"{at}.places.{place}", "the folder on this PC")
        overseer = l.get("overseer")
        if overseer is not None:
            if not isinstance(overseer, dict) or not _text(overseer.get("server")) or not _text(overseer.get("keyFile")):
                raise ConfigError(where, f"{at}.overseer", "null for the worker's, or " '{"server": address, "keyFile": path}')
        check_run_settings(where, f"{at}.settings", l.get("settings"), form, accounts if apart else None)
        raws.append(l)

    def settled(settings: dict) -> dict:
        """A loop's settings with its rows of `work` as lists of choices, the file's left as written."""
        return {**settings, "work": _work(where, "work", settings["work"], accounts)} if "work" in settings else settings

    loops = []
    for index, l in enumerate(raws):
        at = f"loops[{index}]"
        like = l.get("like")
        if like is None:
            tracker = l["tracker"]
            loops.append(Loop(l["name"], tracker_project(tracker), l["worker"], dict(l.get("repos", {})), settled(l.get("settings") or {}),
                              dict(l.get("places", {})), tracker=tracker, overseer=l.get("overseer")))
            continue
        # One level only: a copy of a copy would be a chain to follow, and could be a cycle.
        base = next((other for other in raws if other["name"] == like), None)
        if base is None or base is l:
            raise ConfigError(where, f"{at}.like", f'no other loop named "{like}"')
        if base.get("like") is not None:
            raise ConfigError(where, f"{at}.like", f'"{like}" is itself a copy of "{base["like"]}"; name that loop')
        if l.get("tracker", base["tracker"]) != base["tracker"]:
            raise ConfigError(where, f"{at}.tracker", f'a copy works the project of the loop it is like, {base["tracker"]}')
        tracker = base["tracker"]
        loops.append(Loop(l["name"], tracker_project(tracker), l.get("worker", base["worker"]),
                          {**base.get("repos", {}), **l.get("repos", {})},
                          settled(merge_layers(base.get("settings"), l.get("settings"))),
                          {**base.get("places", {}), **l.get("places", {})}, like, tracker,
                          l["overseer"] if "overseer" in l else base.get("overseer")))

    check_run_settings(where, "defaults", raw.get("defaults"), form)
    if "workerTags" in (raw.get("defaults") or {}):
        raise ConfigError(where, "defaults.workerTags", "tags are each project's own: set it in a loop's settings")
    install = raw.get("install")
    if install is not None and not _text(install):
        raise ConfigError(where, "install", "the folder the build is installed in, or null")
    server = raw.get("server")
    if server is not None and (not isinstance(server, dict) or not _text(server.get("host")) or not _is_int(server.get("port"))):
        raise ConfigError(where, "server", 'the page\'s {"host": ..., "port": ...}')
    claude = raw.get("claude")
    if claude is not None and not _text(claude):
        raise ConfigError(where, "claude", "the path of the claude to run, or null for the one on PATH")
    codex = raw.get("codex")
    if codex is not None and not _text(codex):
        raise ConfigError(where, "codex", "the path of the codex to run, or null for the one on PATH")
    update_clis = raw.get("updateClis")
    if update_clis is not None and not isinstance(update_clis, bool):
        raise ConfigError(where, "updateClis", "true or false")
    default_worker = raw.get("defaultWorker")
    if default_worker is not None and not any(w.name == default_worker for w in workers):
        raise ConfigError(where, "defaultWorker", f'no worker named "{default_worker}"')
    tree = raw.get("loopTree")
    if tree is None:
        tree = []
    _check_loop_tree(where, "loopTree", tree)
    # An `overseer` - {"bin": ..., "library": ...}, where tracker.py once found the server that
    # served a tracker file and then Overseer's library - is let be in settings written then, and
    # means nothing now: the template comes from the server a worker names (item own-server).
    return Settings(path, raw, workers, loops, raw.get("defaults") or {}, claude, codex, default_worker,
                    update_clis is not False, known_tree(tree, [l.name for l in loops]), accounts)


def _check_loop_tree(where: str, at: str, entries: Any) -> None:
    if not isinstance(entries, list):
        raise ConfigError(where, at, 'a list of loop names and groups, {"name": ..., "loops": [...]}')
    groups = set()
    for index, entry in enumerate(entries):
        here = f"{at}[{index}]"
        if isinstance(entry, str):
            continue
        if not isinstance(entry, dict):
            raise ConfigError(where, here, 'a loop\'s name, or a group, {"name": ..., "loops": [...]}')
        if not _text(entry.get("name")) or not entry["name"].strip():
            raise ConfigError(where, f"{here}.name", "a group has a name")
        name = entry["name"].strip()
        if name in groups:
            raise ConfigError(where, f"{here}.name", f'a second group named "{name}" beside the first')
        groups.add(name)
        _check_loop_tree(where, f"{here}.loops", entry.get("loops"))


def known_tree(entries: list, names: Iterable[str]) -> list:
    """A checked loop tree with only the loops named, once each: a name left by a hand edit is passed
    over rather than refused, so that it cannot keep the app from its settings (item loop-tree)."""
    left = set(names)

    def kept(entries: list) -> list:
        found = []
        for entry in entries:
            if isinstance(entry, dict):
                found.append({"name": entry["name"].strip(), "loops": kept(entry["loops"])})
            elif entry in left:
                left.remove(entry)
                found.append(entry)
        return found

    return kept(entries)


def renamed_tree(entries: list, name: str, new: str) -> list:
    """A checked loop tree with one loop under its new name."""
    return [{**entry, "loops": renamed_tree(entry["loops"], name, new)} if isinstance(entry, dict)
            else new if entry == name else entry for entry in entries]


def _list(raw: dict, key: str, where: str) -> list:
    value = raw.get(key, [])
    if not isinstance(value, list):
        raise ConfigError(where, key, "a list")
    return value


@dataclass
class Machine:
    """This machine's settings. A loop's project is not read here: it is read from the server when
    the loop starts (definition.project_for), and loading the machine never waits on the network."""

    settings: Settings


def load_machine(path: Path | None = None) -> Machine:
    return Machine(load_settings(path))


# Run settings, layered

# The run settings whose layers merge route by route: one that names `low` replaces `low` only.
ROUTE_SETTINGS = ("routes", "codexRoutes", "opencodeRoutes", "autoWorkers", "workerTags", *LOOP_SETTINGS)


def merge_layers(*layers: dict | None) -> dict:
    """Layers of run settings made one, as effective_settings lays them over each other: what a copy
    of a loop runs with is the loop's settings, then its own."""
    result: dict = {}
    for layer in layers:
        for key, value in (layer or {}).items():
            if key in ROUTE_SETTINGS:
                result[key] = {**result.get(key, {}), **copy.deepcopy(value)}
            else:
                result[key] = copy.deepcopy(value)
    return result


def effective_settings(*layers: dict | None) -> dict:
    """The app's defaults, then each layer in turn: the machine's `defaults`, the project's
    `settings`, the loop's `settings`. `routes`, `codexRoutes` and `opencodeRoutes` merge per route, and
    `autoWorkers` and `workerTags` per worker, `work` per row and `accountTags` per account, as the script
    merges a project's Routes over `$Routes`; every other key replaces."""
    result = copy.deepcopy(DEFAULTS)
    for layer in layers:
        for key, value in (layer or {}).items():
            if key in ROUTE_SETTINGS:
                result.setdefault(key, {}).update(copy.deepcopy(value))
            else:
                result[key] = copy.deepcopy(value)
    return result


def loop_settings(machine: Machine, loop: Loop, project: Project | None = None) -> dict:
    """What the loop runs with: the project it read gives its layer; without it, only the machine's
    and the loop's layers are known."""
    return effective_settings(machine.settings.defaults, project.settings if project else None, loop.settings)


def accept_mode(machine: Machine, loop: Loop) -> str:
    """acceptDefinition for a loop: the machine's defaults, then the loop's own settings - a
    project's settings never say it (check_project)."""
    return effective_settings(machine.settings.defaults, loop.settings)["acceptDefinition"]


def setup_mode(machine: Machine, loop: Loop) -> str:
    """setup for a loop: the machine's defaults, then the loop's own settings - a project's
    settings never say it (check_project)."""
    return effective_settings(machine.settings.defaults, loop.settings)["setup"]


# Repositories, placed

def repo_top(folder: Path) -> Path | None:
    """The top of the git repository a folder is in, or None if it is in none: `Get-RepoTop`."""
    try:
        done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
                              capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        raise ConfigError("git", "", "git is not installed, or not on PATH") from None
    top = done.stdout.strip()
    if done.returncode != 0 or not top:
        return None
    return Path(top).resolve()


@dataclass
class Placed:
    """A loop's repositories on this PC: the tops to commit in, sessions running in the first, and
    the tracker's name on the server."""

    tops: list[Path]
    folders: dict[str, Path]
    tracker_name: str
    places: dict[str, Path] = field(default_factory=dict)


def project_where(project: Project) -> str:
    """Where a project's settings are, for an error about them."""
    return f"{project.tracker.server} definition"


def check_system(project: Project) -> None:
    """Refuses a project that does not run on this OS, as it says."""
    here = this_system()
    if project.systems is not None and here not in project.systems:
        raise ConfigError(project_where(project), "systems", f"{project.name} runs on {', '.join(project.systems)}, not on {here}")


def place_repos(loop: Loop, project: Project, top_of: Callable[[Path], Path | None] = repo_top) -> Placed:
    """Each repository name the project uses, placed through the loop and named by the top of its
    repository, as the script resolves `Repos`."""
    placed, problems = _place(loop, project, top_of)
    if problems:
        raise problems[0]
    return placed


def missing(loop: Loop, project: Project, top_of: Callable[[Path], Path | None] = repo_top) -> list[ConfigError]:
    """Everything place_repos would refuse in a loop, not only the first: what the page asks for
    before it starts one."""
    return _place(loop, project, top_of)[1]


def tops(loop: Loop, project: Project, top_of: Callable[[Path], Path | None] = repo_top) -> list[Path]:
    """The repository tops the loop commits in, as far as they can be placed now: what two loops of
    one project may not share."""
    placed = _place(loop, project, top_of)[0]
    return placed.tops if placed else []


def _place(loop: Loop, project: Project, top_of: Callable[[Path], Path | None]) -> tuple[Placed | None, list[ConfigError]]:
    where = f'loop "{loop.name}"'
    problems: list[ConfigError] = []
    folders: dict[str, Path] = {}
    tops: list[Path] = []
    for name in project.repo_names():
        if name not in loop.repos:
            problems.append(ConfigError(where, f"repos.{name}", f"{project.name} uses the repository {name}, and this loop does not say where it is"))
            continue
        folder = expand(loop.repos[name])
        if not folder.is_dir():
            problems.append(ConfigError(where, f"repos.{name}", "no such folder"))
            continue
        top = top_of(folder)
        if top is None:
            problems.append(ConfigError(where, f"repos.{name}", "is not in a git repository. Make it one (git init), or place the repository it belongs to"))
            continue
        folders[name] = folder
        # Two names in one repository are one repository, committed once.
        if top not in tops:
            tops.append(top)
    places: dict[str, Path] = {}
    for name in project.places:
        if name not in loop.places:
            problems.append(ConfigError(where, f"places.{name}", f"{project.name} names the folder {name}, and this loop does not say where it is"))
            continue
        places[name] = expand(loop.places[name])
        if not places[name].exists():
            problems.append(ConfigError(where, f"places.{name}", "no such folder"))
    return Placed(tops, folders, project.tracker.server, places), problems


# Writing

def save_json(path: Path, data: dict) -> None:
    """The whole file to a temporary one beside it, then renamed over it: a crash leaves the old
    file, not half of a new one. Keys keep their order. The temporary file is put on the disk
    before the rename: without that, a machine that loses power can keep the rename and not the
    bytes, and the settings come back as a file of zeros."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def save_settings(raw: dict, path: Path | None = None) -> Settings:
    """Checks the settings, then writes them; a change that would not load is never written."""
    path = path or paths().settings
    _check_format(path.name, raw)
    settings = parse_settings(raw, path)
    # The empty `bundles` settings written before bundles went (item drop-bundle-source) is
    # dropped as soon as the settings are written again.
    if raw.get("bundles") == []:
        del raw["bundles"]
    save_json(path, raw)
    return settings
