"""Accounts, a worker on them, and a bare Run with what it reads of both: the settings of format 2 as
the tests of the loop write them in a line (item work-pick)."""
import os
from pathlib import Path
from types import SimpleNamespace

from agentloop import config


def account(name: str, **more) -> config.Account:
    """An account on Claude's default folder, unless told."""
    return config.Account(name, **more)


def table(*engines: str, **rows) -> dict[str, list[dict]]:
    """A worker's `work`: every row on each of the engines - Claude unless told - and `retry` on Claude
    alone, as `accounts add` makes it. A row given by name is that one's choices instead, None for
    work it does not take."""
    engines = engines or ("claude",)
    found = {row: [{"engine": e} for e in engines if row != "retry" or e == "claude"] for row in config.WORK_ROWS}
    return {row: choices for row, choices in {**found, **rows}.items() if choices}


def worker(name: str = "main", accounts=("acct",), work: dict | None = None, **more) -> config.Worker:
    return config.Worker(name, accounts=list(accounts), work=table() if work is None else work, **more)


def settings_of(path: Path, *accounts: config.Account, worker: config.Worker | None = None, loops=()) -> config.Settings:
    """Settings of those accounts and one worker, `main` on all of them and every row on each of their
    engines unless it is given."""
    its = worker or config.Worker("main", accounts=[a.name for a in accounts], work=table(*dict.fromkeys(a.engine for a in accounts)))
    return config.Settings(Path(path) / "settings.json", {}, [its], list(loops), accounts=list(accounts))


def put_on(run, monkeypatch, settings: config.Settings, project: dict | None = None) -> None:
    """The bare run on the settings' one worker and its first account, `project` being what its
    definition says of routes. The settings are what it finds each time it reads them again."""
    monkeypatch.setattr(config, "load_settings", lambda path=None: settings)
    # Never this machine's own, whose record of who works where a pick reads and writes.
    if "AGENTLOOP_HOME" not in os.environ:
        monkeypatch.setenv("AGENTLOOP_HOME", str(settings.path.parent / "home"))
    run.machine = SimpleNamespace(settings=settings)
    run.worker = settings.workers[0]
    run.account = settings.account(run.worker.accounts[0])
    run.project_def = SimpleNamespace(description="A project for tests.", settings=project or {})
    run.overrides = {}
    run.told_left_out, run.told_waiting = {}, set()
    if not hasattr(run, "program"):
        run.program = "claude"
    given = getattr(run, "loop", None)
    if not isinstance(given, config.Loop):
        run.loop = config.Loop(getattr(given, "name", "l"), "proj", run.worker.name, {}, {}, tracker="a/projects/proj.os",
                               overseer=getattr(given, "overseer", None))


def own_workers(*names: str, **more) -> list[dict]:
    """As settings.json has them, a worker for each account, of its name and on it alone: a loop on one
    has no other account to go to."""
    return [{"name": name, "accounts": [name], "work": table(), **more} for name in names]
