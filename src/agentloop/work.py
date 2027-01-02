"""What each kind of work runs on (item work-settings): the choices a format 2 worker's table `work`,
with a loop's rows over it, gives for one row, each with its accounts, its model and effort, and its
priority. The loop picks an account from them and the page shows them, both by `choices`.

A choice may leave out its model or effort. What it leaves out comes from the project's definition,
whose tables are still the format 1 ones, and then from the app's defaults:

1. The project's table for the choice's engine: `routes` on Claude, `codexRoutes` or `opencodeRoutes`
   on the others. The row `merge` reads its `unassigned` route. `retry` reads `escalation` on
   Claude, and has nothing of its own on the others.
2. An effort on those others: the effort of the project's `routes`, whose models are Claude's. `retry`
   reads `high`'s.
3. `config.DEFAULTS`: the model and effort on Claude; on the others the effort, `retry` taking
   `high`'s, and the engine's `default_model`, which on Codex is none, the program's own.

The script has nothing like it: it has one account, on Claude.
"""

from __future__ import annotations

from dataclasses import dataclass

from agentloop import config, engine

# The rows an item may be of: its level's, or `triage` before it has one.
ITEM_ROWS = ("triage", "trivial", "low", "medium", "high")
# The rows a session begun for a merge alone may run on, the first a worker has.
MERGE_ROWS = ("merge", "high", "medium", "triage", "low", "trivial")
# The route of the format 1 tables each row reads, where it is not of the row's name.
ROUTE_OF = {"merge": "unassigned", "retry": "high"}


@dataclass
class Choice:
    """One choice of a row. `accounts` are those of the worker that it may run on, by name in the
    worker's order; empty when the worker has none for it, and then the choice serves nothing."""

    engine: str
    accounts: list[str]
    # {"model", "effort"}, both filled in; a model of "" is the program's own default.
    route: dict
    priority: int = 1


def choices(worker: config.Worker, loop: config.Loop | None, row: str, project: dict | None,
            accounts: list[config.Account]) -> list[Choice]:
    """The choices for a row of config.WORK_ROWS, as the settings order them; empty for work that is
    not taken. `project` is the run settings of the project's definition, None when it is not known.
    `loop` is None for the worker's own table. An account a loop's row names and its worker does not
    have is passed over, since a copy of a loop may be on another worker."""
    if row not in config.WORK_ROWS:
        raise ValueError(f"no such row: {row}")
    over = (loop.settings.get("work") if loop else None) or {}
    engines = {a.name: a.engine for a in accounts}
    found = []
    for given in (over[row] if row in over else worker.work.get(row)) or []:
        named = given.get("accounts")
        its = given["engine"] if named is None else engines[named[0]]
        mine = [name for name in worker.accounts
                if (engines.get(name) == its if named is None else name in named)]
        found.append(Choice(its, mine, {**left_out(its, row, project), **{k: given[k] for k in ("model", "effort") if k in given}},
                            given.get("priority", 1)))
    return found


def fills(project: dict | None) -> dict[str, dict[str, dict]]:
    """What a choice that names neither model nor effort gets, for each engine and row: what the page
    shows in place of a field left empty."""
    return {its: {row: left_out(its, row, project) for row in config.WORK_ROWS} for its in config.ENGINES}


def left_out(its: str, row: str, project: dict | None) -> dict:
    """The route of a choice on an engine that names neither model nor effort."""
    project = project or {}
    program = engine.ENGINES[its]
    name = ROUTE_OF.get(row, row)
    if program.project_models:
        if row == "retry":
            return dict(project.get("escalation") or config.DEFAULTS["escalation"])
        return dict((project.get("routes") or {}).get(name) or config.DEFAULTS["routes"][name])
    effort = ((project.get("routes") or {}).get(name) or config.DEFAULTS["routes"][name])["effort"]
    # The table has no row for a build after a failed one, and `high`'s model is not said to be that.
    own = (project.get(program.routes_setting) or {}).get(name) if row != "retry" else None
    return {"model": program.default_model, "effort": effort, **{k: v for k, v in (own or {}).items() if v}}
