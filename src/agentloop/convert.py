"""Format 1 settings made into format 2 (item work-settings): accounts apart from workers, and a table
of what each kind of work runs on. `to_work_format` is a pure function from the one dict to the
other, so that a loop of today goes on as it was: what `work.choices` gives after it is the route
the loop used before.

- **Each worker** becomes an account and a worker of its name with that one account. Its table has a
  row for each level it takes, `unassigned` being `triage`, and always `voice`, `file` and `merge`;
  `retry` only on Claude, as `escalation` was.
- **A row** is one choice: the worker's engine, with the model and effort that the worker's own
  `routes` or the machine's `defaults` name. What neither names is left out, for the project's
  definition or the app's defaults to fill in, as they did.
- **A loop** has a row only where it names one in its `routes`, its engine's own table or its
  `escalation`; or where its project names one the machine's `defaults` name too. The project's went
  over the machine's and would not over a worker's row, so that loop's row leaves the field out. A
  copy of a loop has also the rows that undo its original's, where those are not its own.
- **A loop on `auto`** gets a worker, `auto` or `auto-<loop>`, with the accounts its `autoWorkers`
  let it pick from, and in each row a choice for each of them. Loops whose worker would say the
  same share one.
- **Gone:** `trial`, and a table for an engine the loop's worker is not on.

One thing format 2 cannot say: a loop's `codexRoutes` route that names only an effort, over a project's
that names a model, gave Codex's own default model, and now gives the project's.

It reads the settings as they are written, with nothing of `config`'s format 1 side, which goes
before old files do. They are settings that `config.parse_settings` accepts.
"""

from __future__ import annotations

import copy

from agentloop import config, engine, work

AUTO = "auto"
# The format 1 route of each row.
_ROUTE = {row: {"merge": "unassigned", "retry": None}.get(row, row) for row in config.WORK_ROWS}
# The level, as a worker's `levels` names it, of each row that is one.
_LEVEL = {"triage": "unassigned", "trivial": "trivial", "low": "low", "medium": "medium", "high": "high"}


def to_work_format(raw: dict, copies: dict[str, dict] | None = None) -> dict:
    """The settings in format 2; `raw` is not changed. `copies` holds, by a loop's name, the
    definition kept in its folder (`definition.kept`'s "definition"), for those that have one."""
    raw = copy.deepcopy(raw)
    workers = {w["name"]: w for w in raw.get("workers") or []}
    defaults = raw.get("defaults") or {}
    loops = raw.get("loops") or []
    by_name = {l["name"]: l for l in loops}

    accounts = [_account(w) for w in workers.values()]
    made = [_worker(w, [w["name"]], _table([_Member(w)], defaults), w) for w in workers.values()]

    # The worker each loop is on, and who does its work: all of them first, since a copy may come
    # before the loop it is like, and `auto` is the first loop's that needs it.
    on: dict[str, str] = {}
    members: dict[str, list[_Member]] = {}
    layers: dict[str, dict] = {}
    for l in loops:
        name, base = l["name"], by_name.get(l.get("like")) or {}
        layers[name] = config.merge_layers(base.get("settings"), l.get("settings"))
        on[name] = l["worker"] if "worker" in l else base["worker"]
        if on[name] != AUTO:
            members[name] = [_Member(workers[on[name]])]
            continue
        modes = {**(defaults.get("autoWorkers") or {}), **(layers[name].get("autoWorkers") or {})}
        members[name] = _auto_members(workers, modes)
        reach = l["overseer"] if "overseer" in l else base.get("overseer")
        worker = _worker({"name": AUTO}, [m.name for m in members[name]], _table(members[name], defaults),
                         _auto_base(raw, reach))
        # One made for an earlier loop that says the same is this one's too.
        same = next((w for w in made[len(workers):] if {**w, "name": AUTO} == worker), None)
        if same is None:
            taken = {w["name"] for w in made}
            worker["name"] = _free(f"{AUTO}-{name}", taken) if AUTO in taken else AUTO
            made.append(worker)
        on[name] = (same or worker)["name"]

    # Each loop's rows, whole, before a copy's are made what it says over its original's.
    tables = {w["name"]: w["work"] for w in made}
    rows: dict[str, dict] = {}
    for l in loops:
        name = l["name"]
        # A copy works its original's project, whose definition either may have read.
        kept = (copies or {}).get(name) or (copies or {}).get(l.get("like") or "") or {}
        rows[name] = _loop_rows(members[name], tables[on[name]], layers[name], kept.get("settings") or {}, defaults)
    for l in loops:
        name, like = l["name"], l.get("like")
        mine = rows[name]
        if like is not None:
            own = tables[on[name]]
            # A row of the original's that this loop does not have is its own worker's again, or none.
            mine = {**{row: copy.deepcopy(own.get(row)) for row in rows[like]}, **mine}
            mine = {row: given for row, given in mine.items() if row not in rows[like] or rows[like][row] != given}
        if "worker" in l or (like is not None and on[name] != on[like]):
            l["worker"] = on[name]
        settings = _without_gone(l.get("settings") or {})
        if (l.get("settings") or {}).get("workerTags") is not None:
            settings["accountTags"] = l["settings"]["workerTags"]
        if mine:
            settings["work"] = {row: mine[row] for row in config.WORK_ROWS if row in mine}
        if settings or "settings" in l:
            l["settings"] = settings

    result: dict = {}
    for key, value in {"format": None, "workers": None, **raw}.items():
        if key == "format":
            result[key] = config.WORK_FORMAT
        elif key == "workers":
            result["accounts"], result["workers"] = accounts, made
        elif key == "defaults":
            result[key] = _without_gone(value or {})
        else:
            result[key] = value
    return result


class _Member:
    """A format 1 worker as one that does a loop's work: the loop's own, or one of several that an
    `auto` loop picks from."""

    def __init__(self, worker: dict, several: bool = False, forced: bool = False):
        self.name: str = worker["name"]
        self.engine: str = worker.get("engine") or "claude"
        self.routes: dict = worker.get("routes") or {}
        self.levels = worker.get("levels")
        self.forced = forced
        self.who = {"accounts": [self.name]} if several else {"engine": self.engine}

    def takes(self, row: str) -> bool:
        if row == "retry":
            return self.engine == "claude"
        return row not in _LEVEL or self.levels is None or _LEVEL[row] in self.levels


def _account(w: dict) -> dict:
    return {"name": w["name"], "engine": w.get("engine") or "claude",
            **{key: w[key] for key in config.ACCOUNT_FIELDS if key in w and key != "engine"}}


def _worker(w: dict, accounts: list[str], table: dict, base: dict) -> dict:
    """A format 2 worker: `w` without what is now its accounts' or its table's, and `base`'s side of
    the tracker."""
    gone = (*config.ACCOUNT_FIELDS, *config.GONE_WORKER, *config.WORKER_FIELDS)
    return {"name": w["name"], "accounts": accounts,
            **{key: copy.deepcopy(base[key]) for key in ("overseer", "manager", "assignedOnly") if key in base},
            **{key: value for key, value in w.items() if key != "name" and key not in gone}, "work": table}


def _without_gone(settings: dict) -> dict:
    return {key: value for key, value in settings.items() if key not in config.GONE_SETTINGS}


def _free(name: str, taken: set[str]) -> str:
    """The name, or the first of `<name>-2`, `<name>-3`... that no worker has."""
    free, n = name, 2
    while free in taken:
        free, n = f"{name}-{n}", n + 1
    return free


# An auto loop

def _auto_members(workers: dict[str, dict], modes: dict) -> list[_Member]:
    """The workers an `auto` loop could pick by its `autoWorkers`, where one not named took part on
    Claude alone."""
    found = []
    for name, w in workers.items():
        mode = modes.get(name) or ("include" if (w.get("engine") or "claude") == "claude" else "exclude")
        if mode != "exclude":
            found.append(_Member(w, several=True, forced=mode == "force"))
    return found


def _auto_base(raw: dict, overseer: dict | None) -> dict:
    """The worker an `auto` loop reached its tracker as (`config.auto_base`): among those that name a
    server, or any when the loop does, one on Claude if it can, and the default one if it can."""
    able = [w for w in raw.get("workers") or [] if overseer or w.get("overseer")]
    first = next(iter(raw.get("workers") or []), {}).get("name")
    default = raw.get("defaultWorker") or first
    for group in ([w for w in able if (w.get("engine") or "claude") == "claude"], able):
        if group:
            return next((w for w in group if w["name"] == default), group[0])
    return {}


# The rows

def _table(members: list[_Member], defaults: dict) -> dict:
    """A worker's `work`."""
    return {row: given for row in config.WORK_ROWS if (given := _row(members, row, {}, {}, defaults))}


def _loop_rows(members: list[_Member], table: dict, loop: dict, project: dict, defaults: dict) -> dict:
    """The rows a loop has in place of its worker's `table`: those it names, and those its project
    names a field of that its worker's row has from the machine's defaults."""
    rows = {}
    for row in table:
        given = _row(members, row, loop, project, defaults)
        if given != table[row] or any(_named(m, row, loop) for m in members if m.takes(row)):
            rows[row] = given
    return rows


def _named(member: _Member, row: str, layer: dict) -> bool:
    if row == "retry":
        return layer.get("escalation") is not None
    its = engine.ENGINES[member.engine].routes_setting
    return any(_ROUTE[row] in (layer.get(key) or {}) for key in ("routes", its) if key)


def _row(members: list[_Member], row: str, loop: dict, project: dict, defaults: dict) -> list[dict]:
    """A row's choices, one for each member that takes it. Forced ones go first, which is a priority
    only where there are others."""
    taking = [m for m in members if m.takes(row)]
    forced = any(m.forced for m in taking)
    return [{**m.who, **_fields(m, row, loop, project, defaults), **({"priority": 2} if forced and not m.forced else {})}
            for m in taking]


def _fields(member: _Member, row: str, loop: dict, project: dict, defaults: dict) -> dict:
    """The model and effort a choice has to name for its member's route to stay as it was."""
    filled = work.left_out(member.engine, row, project)
    fields = {}
    for field in ("model", "effort"):
        value, ours = _was(member, row, field, loop, project, defaults)
        # One the project or the app's defaults gave is left for them to give again. It is named all
        # the same where the project's own tables would now give another, which the loop's went over.
        if value and (ours or value != filled[field]):
            fields[field] = value
    return fields


def _was(member: _Member, row: str, field: str, loop: dict, project: dict, defaults: dict) -> tuple[str, bool]:
    """A route's model or effort in format 1, and whether this machine's settings name it rather than
    the project or the app. The worker's own went over the run settings', whose layers replace each
    other route by route: the loop's, the project's, the machine's defaults."""
    program = engine.ENGINES[member.engine]
    name = _ROUTE[row]
    layers = ((loop, True), (project, False), (defaults, True))
    if row == "retry":
        return next(((layer["escalation"][field], ours) for layer, ours in layers if layer.get("escalation")),
                    (config.DEFAULTS["escalation"][field], False))
    if own := (member.routes.get(name) or {}).get(field):
        return own, True
    tables = ["routes"] if program.project_models else [program.routes_setting, *(["routes"] if field == "effort" else [])]
    for table in tables:
        route, ours = next(((layer[table][name], ours) for layer, ours in layers if name in (layer.get(table) or {})), ({}, False))
        if (route or {}).get(field):
            return route[field], ours
    if field == "model" and not program.project_models:
        return program.default_model, False
    return config.DEFAULTS["routes"][name][field], False
