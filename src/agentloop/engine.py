"""The agent program a worker's sessions run on, behind one interface (item engine-seam): finding
it, its command line, variables and settings file, what its stream says, its transcripts, its
accounts and their logins, and asking an account whether its usage is back.

`Engine` is the interface and `Claude` its only implementation. The loop, the page and the command
line ask `of(worker)` for a worker's engine and never name claude's own flags, files or variables
themselves. What is the same whichever program runs is elsewhere: running a session to its end is
session.py's, waiting a limit out usage.py's, and the workers in the settings accounts.py's.

A worker's account is, to its engine, the folder its settings name for it, or None for the folder
the program uses by itself; every method that takes an `account` takes that.

The script's side, for Claude, is `Invoke-Session` (the command line and the reading of the
stream), `Describe-Tool`, `Find-Transcript`, `Remove-Transcript`, `Get-ResumeCommand`,
`Test-UsageBack`, and the account handling at the top of run-agent-loop.ps1: `Account = N` is
`~/.claude-accountN`, `~/.claude` is the default account and no CLAUDE_CONFIG_DIR at all, and a
folder with no `.credentials.json` is only warned about.

Differences from the script, each deliberate:
- A worker whose `claude` is null runs with no CLAUDE_CONFIG_DIR at all, even one the app was
  started with: docs/settings.md says null is the default account. The script leaves the window's.
- The resume command is written for the OS it is shown on: PowerShell's on Windows, as the script
  writes it, and sh's on macOS and Linux (untried here: this machine is Windows).
- A login is checked with `claude auth status --json`, claude's own check, which makes no model
  call and so costs no usage. On macOS the login is in the keychain and `.credentials.json` means
  nothing; claude's check reads the keychain there. The file is looked at only when claude cannot
  answer, and not on macOS. Untried on macOS and Linux: this machine is Windows.
- `claude auth status` writes into the folder it is given (`.claude.json`, `backups/`), so it is
  never run on a folder that does not exist: that would make one.
- What it says beyond the login - the email, the organisation - is never kept, logged or shown.
- The command shown for logging in is `claude auth login`, where the script says to run claude and
  type /login.
- A worker may sign in with a token (`claude setup-token`) or an API key, held in an environment
  variable its `signIn` names (item claude-container), for a container where nobody runs
  `claude auth login` at a desktop. Its status is claude's, asked with that variable set; the
  secret is never shown, and a variable that is not set is said so with no claude call.
- A probe that has not answered in `usage.PROBE_TIMEOUT` seconds counts as not back, where the
  script waits for claude as long as it takes. Its command line is a list, never a shell string.
- A worker on an API key has no five-hour or weekly window: it is billed per use. Its session
  counts as stopped by a limit only when a rate report refuses it, never because the error's text
  says "limit" - an API rate limit or a spent balance is a failed session, not an hour of waiting.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agentloop import config, session, tools, usage
from agentloop.session import Event, SessionError, SessionResult, SessionSpec

# How long `claude auth status` may take, in seconds, before the answer counts as unknown.
STATUS_TIMEOUT = 30


@dataclass
class Found:
    """An account's folder on this PC that no worker names yet."""

    name: str
    account: str | None
    folder: Path


@dataclass
class Login:
    """Whether an account is logged in.

    state is `in`, `out`, `no-folder` (the folder is not there: nobody has logged in to it) or
    `unknown`. source says how that was found: `claude` (`claude auth status`), `file` (its
    `.credentials.json`, when claude could not answer), `folder`, or `variable` (the one its
    sign-in names is not set). method and plan are claude's `authMethod` and `subscriptionType`;
    detail says why the state is unknown."""

    state: str
    source: str
    method: str | None = None
    plan: str | None = None
    detail: str | None = None

    def line(self) -> str:
        if self.state == "in":
            how = ", ".join(x for x in (self.method, self.plan) if x)
            said = " (by its .credentials.json)" if self.source == "file" else ""
            return f"logged in{f' ({how})' if how else ''}{said}"
        if self.state == "out":
            if self.source == "variable":
                return f"not signed in: {self.detail}"
            said = " (no .credentials.json)" if self.source == "file" else ""
            return f"not logged in{said}"
        if self.state == "no-folder":
            return "no such folder: not logged in"
        return f"unknown: {self.detail}" if self.detail else "unknown"


# The interface

class Engine(ABC):
    """One agent program. It keeps nothing of a session or a worker: what a call needs is given to
    it, so one instance serves every loop."""

    # The program's name, as messages write it.
    name: str
    # The variable that names its account's folder, and that folder's name in the home folder when
    # no variable does.
    home_variable: str
    home_name: str

    # An account's folder

    @abstractmethod
    def account(self, worker: config.Worker) -> str | None:
        """The account the worker's settings name, or None for the default one."""

    def home(self, account: str | None) -> Path:
        """The folder a session on the account runs on: the one named, or the one the program uses
        with no variable set."""
        return config.expand(account).resolve() if account else Path.home() / self.home_name

    def account_name(self, folder: str | None) -> str:
        """The account as the usage line names it: its folder's leaf."""
        return Path(folder).name if folder else self.home_name

    def normalize(self, account: str | Path | None) -> str | None:
        """An account as the settings write it: the default folder named is the default account,
        null, as the script treats it; any other folder is written under `~` when it is in the
        home folder."""
        if account is None or str(account).strip() in ("", "default"):
            return None
        folder = config.expand(str(account)) if isinstance(account, str) else account
        if _same_folder(folder, self.home(None)):
            return None
        return config.home_relative(folder.resolve())

    def same_home(self, a: str | None, b: str | None) -> bool:
        """Whether two accounts of this engine are one."""
        a, b = self.normalize(a), self.normalize(b)
        if a is None or b is None:
            return a is None and b is None
        return _same_folder(config.expand(a), config.expand(b))

    def suggest_name(self, account: str | None) -> str:
        """A worker's name for an account: `default`, or its folder's name less `.claude-`."""
        if self.normalize(account) is None:
            return "default"
        return self._suggest(config.expand(account))

    def _suggest(self, folder: Path) -> str:
        base, prefix = folder.name.lower(), self.home_name + "-"
        base = base[len(prefix):] if base.startswith(prefix) else base.lstrip(".")
        return re.sub(r"[^a-z0-9_-]", "-", base) or "account"

    @abstractmethod
    def found(self, workers: list[config.Worker], home: Path | None = None) -> list[Found]:
        """The accounts on this PC that no worker names yet, each with a name to suggest."""

    # The program, and what its sessions are told of it

    @abstractmethod
    def setting(self, settings: config.Settings) -> str | None:
        """The program's path as the machine settings name it, if they do."""

    @abstractmethod
    def find_program(self, setting: str | None = None) -> str:
        """The program to run: the one `setting` names, else the one on PATH. A SessionError when
        there is none."""

    @abstractmethod
    def shell(self) -> str:
        """Which shell its sessions have on this OS, as "Where you are" says it."""

    @abstractmethod
    def guide_files(self) -> list[str]:
        """The files of `tools/` that go after AUTOTASK.md in its sessions' guide on this OS."""

    # A session

    @abstractmethod
    def write_settings(self, dest: Path) -> Path:
        """The file its sessions' settings are in, the guard hook among them, written once a run."""

    @abstractmethod
    def command_line(self, spec: SessionSpec) -> list[str]:
        """The program's arguments for a session. The prompt goes in on stdin."""

    def account_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The variables any call on the account runs with; None removes one. No variable at all
        for the default account, not one naming its folder: given one, claude keeps its state
        inside it and starts as if new."""
        return {self.home_variable: str(self.home(account)) if account else None,
                **self.sign_in_variables(sign_in, environ)}

    @abstractmethod
    def session_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The variables of the program's own that a session runs with: the account's, and any
        that say how the program is to work."""

    @abstractmethod
    def reader(self, on_event: Callable[[Event], None] | None = None) -> Any:
        """What reads a session's stream: `line` takes it a line at a time, passing what the
        session did to on_event, and `result` is the SessionResult it adds up to. An engine whose
        program names its sessions itself passes an Event of kind `session` with that name."""

    @abstractmethod
    def limited(self, result: SessionResult, per_use: bool = False) -> bool:
        """Whether the session was stopped by a usage limit. `per_use` is an API key's account,
        which has no window to wait out: only a rate report refusing it counts then."""

    @abstractmethod
    def probe(self, program: str, variables: dict[str, str | None], settings: Path, logdir: Path) -> usage.Probe:
        """Whether the account can be used again, asked of the account itself."""

    @abstractmethod
    def find_transcript(self, session_id: str, account: str | None = None) -> Path | None:
        """Where the program saved a session, if it did: one it saved can be resumed."""

    @abstractmethod
    def remove_transcript(self, session_id: str, account: str | None = None) -> None:
        """Removes what the program saved of a session."""

    @abstractmethod
    def resume_command(self, session_id: str, workdir: Path, account: str | None = None, windows: bool | None = None) -> str:
        """The command that carries a session on by hand, in the folder it ran in and on its
        account, for the shell this OS gives."""

    # Signing in

    @abstractmethod
    def sign_in_variables(self, sign_in: dict | None, environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The variables a worker's `signIn` gives its sessions, the secret read from the one it
        names. One named but not set is a SessionError naming the variable, never a value."""

    @abstractmethod
    def status(self, program: str, account: str | None, timeout: float = STATUS_TIMEOUT, macos: bool | None = None,
               sign_in: dict | None = None, environ: dict[str, str] | None = None) -> Login:
        """Whether the account is logged in, asked of the program itself."""

    @abstractmethod
    def login_command(self, account: str | None, windows: bool | None = None) -> str:
        """The command a person runs in a terminal to log the account in, for this OS's shell."""

    @abstractmethod
    def login_argv(self, program: str, sign_in: dict | None) -> list[str]:
        """What `accounts login --run` runs. A SessionError when the program cannot make what the
        worker signs in with."""

    @abstractmethod
    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        """How a worker's sessions sign in, naming the variable a secret is in and never the
        secret."""

    @abstractmethod
    def sign_in_hint(self, sign_in: dict) -> str:
        """What a person does to give a worker with a `signIn` its secret."""


# Claude

# loop-settings.json, as AgenticLoop has it, with the guard hook pointed at this app's guard.py and
# run by the Python running the app. The deny list is the script's, word for word.
_DENY = [
    "Bash(git push*)",
    "Bash(git commit*)",
    "PowerShell(git push*)",
    "PowerShell(git commit*)",
    "Read(**/.env)",
]


def session_settings() -> dict:
    return {
        "permissions": {"deny": list(_DENY)},
        "hooks": {
            "PreToolUse": [
                {
                    "matcher": "Bash|PowerShell|Read|Grep|Glob",
                    "hooks": [
                        {
                            "type": "command",
                            "command": _slashes(sys.executable),
                            "args": [_slashes(tools.path("guard.py"))],
                            "timeout": 10,
                        }
                    ],
                }
            ]
        },
    }


PROBE_PROMPT = "Reply with the word ok."

_SIGN_IN_WHAT = {"token": "token (claude setup-token)", "apiKey": "API key"}
_SIGNS_IN_WITH = {"token": "a token", "apiKey": "an API key, billed per use,"}


class Claude(Engine):
    """Claude Code, `claude`. Its account is a Claude config folder."""

    name = "claude"
    home_variable = "CLAUDE_CONFIG_DIR"
    home_name = ".claude"

    def account(self, worker: config.Worker) -> str | None:
        return worker.claude

    def found(self, workers: list[config.Worker], home: Path | None = None) -> list[Found]:
        """`~/.claude` as the default account and every `~/.claude-account*` folder, less the ones
        a worker already names."""
        home = home or Path.home()
        candidates: list[tuple[str, Path, bool]] = []
        if (home / ".claude").is_dir():
            candidates.append(("default", home / ".claude", True))
        for folder in sorted(home.glob(".claude-account*"), key=lambda p: p.name.lower()):
            if folder.is_dir():
                candidates.append((self._suggest(folder), folder, False))
        taken = {w.name for w in workers}
        result = []
        for name, folder, is_default in candidates:
            account = None if is_default else config.home_relative(folder)
            # same_home counts a worker naming ~/.claude by its path as the default account too.
            if any(of(w) is self and self.same_home(self.account(w), account) for w in workers):
                continue
            suggested, n = name, 2
            while suggested in taken:
                suggested, n = f"{name}-{n}", n + 1
            taken.add(suggested)
            result.append(Found(suggested, account, folder))
        return result

    # The program

    def setting(self, settings: config.Settings) -> str | None:
        return settings.claude

    def find_program(self, setting: str | None = None) -> str:
        """shutil.which honours PATHEXT, so it finds claude.cmd on Windows, which subprocess given
        the bare name would not."""
        if setting:
            path = config.expand(setting)
            if not path.is_file():
                raise SessionError(f"claude not found at {setting}, which the settings name as claude")
            return str(path)
        program = shutil.which("claude")
        if not program:
            raise SessionError("claude not found: put it on PATH, or name it as claude in the settings")
        return program

    def shell(self) -> str:
        if config.this_system() == "windows":
            return "the Bash tool runs Git Bash, and the PowerShell tool Windows PowerShell"
        return f"the Bash tool runs {Path(os.environ.get('SHELL') or 'sh').name}"

    def guide_files(self) -> list[str]:
        """The Windows part on Windows only: the Git Bash and PowerShell tools a session on macOS
        or Linux does not have."""
        return ["AUTOTASK-windows.md"] if config.this_system() == "windows" else []

    # A session

    def write_settings(self, dest: Path) -> Path:
        """The file a session's --settings names, as the script names its own."""
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((json.dumps(session_settings(), indent=2) + "\n").encode("utf-8"))
        return dest

    def command_line(self, spec: SessionSpec) -> list[str]:
        """claude's arguments, as `Invoke-Session` builds them. stream-json, which needs --verbose,
        emits each message as it happens, one JSON object per line.

        A spec's `one_turn` is a call that only answers - the cleanup of a voice message's
        transcript (item voice-loop): no tools at all, one turn, and none of a session's guide,
        brief or guard hook, since it can do nothing they are about."""
        route = spec.route
        if spec.one_turn:
            argv = [spec.program, "-p", "--output-format", "stream-json", "--verbose", "--model", route.model,
                    "--tools", "", "--max-turns", "1", "--session-id", spec.session_id]
            if route.effort:
                argv += ["--effort", route.effort]
            return argv
        argv = [
            spec.program, "-p", "--dangerously-skip-permissions", "--output-format", "stream-json", "--verbose",
            "--settings", str(spec.settings), "--model", route.model,
            # The guide and the brief in the prompt; the sections that differ by machine and folder
            # moved out of it, so they do not split the cached start between sessions.
            "--append-system-prompt-file", str(spec.system_file), "--exclude-dynamic-system-prompt-sections",
        ]
        argv += ["--resume", spec.session_id] if spec.resume else ["--session-id", spec.session_id]
        if route.effort:
            argv += ["--effort", route.effort]
        return argv

    def session_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        variables = self.account_variables(account, sign_in, environ)
        if os.name == "nt":
            # The native Windows PowerShell tool, as the script asks for it.
            variables["CLAUDE_CODE_USE_POWERSHELL_TOOL"] = "1"
        return variables

    def reader(self, on_event: Callable[[Event], None] | None = None) -> ClaudeReader:
        return ClaudeReader(on_event)

    def limited(self, result: SessionResult, per_use: bool = False) -> bool:
        """Whether the five-hour or the weekly limit stopped it: it ended without a result or with
        an error, and either the last rate report refused it or the error speaks of a limit
        (`Invoke-Phase`)."""
        final = result.final
        stopped = not final or bool(final.get("is_error"))
        if per_use:
            return stopped and usage.blocked(result.rate)
        text = str((final or {}).get("result") or "")
        return stopped and (usage.blocked(result.rate) or re.search("limit", text, re.I) is not None)

    def probe(self, program: str, variables: dict[str, str | None], settings: Path, logdir: Path) -> usage.Probe:
        """`Test-UsageBack`: one line from the smallest model, outside any session, in the
        environment sessions run in. A limit still in force refuses it, which costs nothing; once
        usage is back it costs one short reply. Run in the logs folder, which holds no CLAUDE.md,
        so the question carries nothing it needs not."""
        argv = [
            program, "-p", PROBE_PROMPT, "--model", "haiku", "--max-turns", "1", "--no-session-persistence",
            "--settings", str(settings), "--output-format", "stream-json", "--verbose",
        ]
        try:
            done = subprocess.run(
                argv, cwd=logdir, env=session.build_env(variables), stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=usage.PROBE_TIMEOUT,
            )
        except (subprocess.TimeoutExpired, OSError):
            return usage.Probe(False)
        rate = final = None
        for line in done.stdout.decode("utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            if e.get("type") == "rate_limit_event":
                rate = e.get("rate_limit_info")
            elif e.get("type") == "result":
                final = e
        return usage.Probe(bool(final and not final.get("is_error") and not usage.blocked(rate)), rate)

    def find_transcript(self, session_id: str, account: str | None = None) -> Path | None:
        """<config>/projects/<the working folder>/<id>.jsonl (`Find-Transcript`)."""
        sessions = self.home(account) / "projects"
        if not sessions.is_dir():
            return None
        for folder in sorted(sessions.iterdir()):
            candidate = folder / f"{session_id}.jsonl"
            if folder.is_dir() and candidate.is_file():
                return candidate
        return None

    def remove_transcript(self, session_id: str, account: str | None = None) -> None:
        """A session's transcript, and the folder of its subagents' beside it if it had any
        (`Remove-Transcript`)."""
        path = self.find_transcript(session_id, account)
        if not path:
            return
        path.unlink()
        beside = path.with_suffix("")
        if beside.is_dir():
            shutil.rmtree(beside)

    def resume_command(self, session_id: str, workdir: Path, account: str | None = None, windows: bool | None = None) -> str:
        """`Get-ResumeCommand`."""
        windows = os.name == "nt" if windows is None else windows
        folder = str(self.home(account)) if account else None
        if windows:
            quote = lambda text: "'" + text.replace("'", "''") + "'"
            prefix = f"$env:CLAUDE_CONFIG_DIR = {quote(folder)}; " if folder else ""
            return f"cd {quote(str(workdir))}; {prefix}claude --resume {session_id}"
        prefix = f"CLAUDE_CONFIG_DIR={shlex.quote(folder)} " if folder else ""
        return f"cd {shlex.quote(str(workdir))} && {prefix}claude --resume {session_id}"

    # Signing in

    def sign_in_variables(self, sign_in: dict | None, environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The secret (item claude-container) as the variable claude reads it from, and the other
        of the two removed, so that one worker never runs on both. A worker with none leaves both
        as the app has them: a container that sets one for every worker keeps it."""
        if not sign_in:
            return {}
        kind, variable = next(iter(sign_in.items()))
        value = (os.environ if environ is None else environ).get(variable)
        if not value:
            raise SessionError(f"{variable} is not set: the worker signs in to Claude with the {_SIGN_IN_WHAT[kind]} it holds.")
        return {name: value if k == kind else None for k, name in config.SIGN_IN.items()}

    def status(self, program: str, account: str | None, timeout: float = STATUS_TIMEOUT, macos: bool | None = None,
               sign_in: dict | None = None, environ: dict[str, str] | None = None) -> Login:
        """Asked of claude in the environment its sessions get. A worker that signs in with a token
        or a key (`sign_in`) is asked with it set, and needs no folder: claude makes one as a
        session would."""
        macos = sys.platform == "darwin" if macos is None else macos
        folder = self.home(account)
        # A token or key the app was started with reaches every worker with no signIn, as a
        # container's CLAUDE_CODE_OAUTH_TOKEN does: claude is asked with it, folder or none.
        inherited = any((os.environ if environ is None else environ).get(name) for name in config.SIGN_IN.values())
        try:
            variables = self.account_variables(account, sign_in, environ)
        except SessionError:
            return Login("out", "variable", detail=f"{next(iter(sign_in.values()))} is not set")
        if not sign_in and not folder.is_dir() and not inherited:
            return Login("no-folder", "folder")
        try:
            stdout = _run_ended(
                [program, "auth", "status", "--json"], session.build_env(variables), timeout,
            )
            said = json.loads(stdout.decode("utf-8", errors="replace"))
            logged = said.get("loggedIn") if isinstance(said, dict) else None
            if not isinstance(logged, bool):
                raise ValueError("no loggedIn")
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            # The error's type only: its text could name a path or what claude printed.
            if sign_in:
                # The folder's .credentials.json says nothing of a token or a key.
                return Login("unknown", "claude", detail=f"claude auth status failed ({type(error).__name__})")
            return self._by_file(folder, type(error).__name__, macos)
        if not logged:
            return Login("out", "claude")
        method, plan = said.get("authMethod"), said.get("subscriptionType")
        return Login("in", "claude", method if isinstance(method, str) else None, plan if isinstance(plan, str) else None)

    @staticmethod
    def _by_file(folder: Path, why: str, macos: bool) -> Login:
        """The script's check, for when claude cannot answer. On macOS the login is in the
        keychain, and the file says nothing."""
        detail = f"claude auth status failed ({why})"
        if macos:
            return Login("unknown", "claude", detail=detail)
        state = "in" if (folder / ".credentials.json").is_file() else "out"
        return Login(state, "file", detail=detail)

    def login_command(self, account: str | None, windows: bool | None = None) -> str:
        """PowerShell's on Windows, sh's on macOS and Linux."""
        windows = os.name == "nt" if windows is None else windows
        if account is None:
            if windows:
                return "Remove-Item Env:CLAUDE_CONFIG_DIR -ErrorAction SilentlyContinue; claude auth login"
            return "env -u CLAUDE_CONFIG_DIR claude auth login"
        folder = str(self.home(account))
        if windows:
            return "$env:CLAUDE_CONFIG_DIR = '" + folder.replace("'", "''") + "'; claude auth login"
        return f"CLAUDE_CONFIG_DIR={shlex.quote(folder)} claude auth login"

    def login_argv(self, program: str, sign_in: dict | None) -> list[str]:
        """`claude setup-token` for a token worker, which prints the token for the person to keep,
        else `claude auth login`."""
        if not sign_in:
            return [program, "auth", "login"]
        if next(iter(sign_in)) != "token":
            raise SessionError("An API key is made in the Claude Console, not by claude: " + self.sign_in_hint(sign_in) + ".")
        return [program, "setup-token"]

    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        """Its token or key, else one the app's environment gives every worker, else the login in
        its folder."""
        environ = os.environ if environ is None else environ
        if sign_in:
            kind, variable = next(iter(sign_in.items()))
            unset = "" if environ.get(variable) else f" - {variable} is not set"
            return f"signs in with {_SIGNS_IN_WITH[kind]} from {variable}{unset}"
        inherited = [(kind, name) for kind, name in config.SIGN_IN.items() if environ.get(name)]
        if inherited:
            kind, name = inherited[0]
            return f"signs in with {_SIGNS_IN_WITH[kind]} from {name}, as the app was started"
        return f"signs in by the login in {_slashes(self.home(account))}"

    def sign_in_hint(self, sign_in: dict) -> str:
        """The command that makes a token, or where an API key comes from, and the variable to put
        it in where the app runs."""
        kind, variable = next(iter(sign_in.items()))
        if kind == "token":
            return f"claude setup-token, then set {variable} to the token it prints, where agentloop runs"
        return f"set {variable} to an API key from the Claude Console, where agentloop runs"


# What claude's stream says

_DESCRIBED = ("description", "command", "file_path", "pattern", "path", "url", "prompt")


def describe_tool(block: dict) -> str:
    """One line describing a tool call: the tool and what it is acting on (`Describe-Tool`)."""
    given = block.get("input") or {}
    what = None
    for name in _DESCRIBED:
        if isinstance(given, dict) and given.get(name):
            what = str(given[name])
            break
    if not what:
        what = json.dumps(given, separators=(",", ":"), ensure_ascii=False)
    what = what.split("\n")[0]
    if len(what) > 140:
        what = what[:140] + "..."
    return f"{block.get('name')}: {what}"


def _first_error_line(block: dict) -> str:
    content = block.get("content")
    if isinstance(content, str):
        text = content
    else:
        text = " ".join(str(part.get("text") or "") for part in content or [] if isinstance(part, dict))
    first = text.split("\n")[0]
    return first[:160] + "..." if len(first) > 160 else first


class ClaudeReader:
    """What a session's stream says, taken one line at a time as `Invoke-Session` takes it."""

    def __init__(self, on_event: Callable[[Event], None] | None = None):
        self.result = SessionResult()
        self._on_event = on_event or (lambda event: None)

    def line(self, line: str) -> None:
        try:
            e = json.loads(line)
        except ValueError:
            self._on_event(Event("raw", line))
            return
        if not isinstance(e, dict):
            self._on_event(Event("raw", line))
            return
        r = self.result
        indent = "      " if e.get("parent_tool_use_id") else "  "
        kind = e.get("type")
        if kind == "system":
            if e.get("subtype") == "init":
                r.model = e.get("model")
                self._on_event(Event("init", str(r.model), data=e))
        elif kind == "rate_limit_event":
            r.rate = e.get("rate_limit_info")
            self._on_event(Event("rate", data=r.rate or {}))
        elif kind == "assistant":
            message = e.get("message") or {}
            usage = message.get("usage")
            # How much the session's own last call read - its context now - for whether it may
            # go on to another item. A subagent's calls are not its context.
            if usage and not e.get("parent_tool_use_id"):
                r.context = sum(int(usage.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            for block in message.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and str(block.get("text") or "").strip():
                    self._on_event(Event("text", block["text"].strip(), indent))
                elif block.get("type") == "tool_use":
                    self._on_event(Event("tool", describe_tool(block), indent, block))
        elif kind == "user":
            content = (e.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else [content]:
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                    self._on_event(Event("tool_error", _first_error_line(block), indent, block))
        elif kind == "result":
            r.final = e
            # Each result says what the whole session has used so far - across the wake-ups a
            # finished background task brings, and across resumes, the triage before a build
            # included - so the most any of them says is where this run of it ends. Turns and
            # time are each result's own.
            r.turns += int(e.get("num_turns") or 0)
            r.ms += int(e.get("duration_ms") or 0)
            if e.get("total_cost_usd") is not None:
                r.spent.cost = max(r.spent.cost, float(e["total_cost_usd"]))
            models = e.get("modelUsage")
            if isinstance(models, dict) and models:
                totals = {"input": 0, "read": 0, "write": 0, "output": 0}
                for used in models.values():
                    totals["input"] += int(used.get("inputTokens") or 0)
                    totals["read"] += int(used.get("cacheReadInputTokens") or 0)
                    totals["write"] += int(used.get("cacheCreationInputTokens") or 0)
                    totals["output"] += int(used.get("outputTokens") or 0)
                for key, value in totals.items():
                    setattr(r.spent, key, max(getattr(r.spent, key), value))
            self._on_event(Event("result", data=e))


# Which engine

CLAUDE = Claude()


def of(worker: config.Worker) -> Engine:
    """The engine a worker's sessions run on: Claude, for every worker there can be yet."""
    return CLAUDE


def same_account(a: config.Worker, b: config.Worker) -> bool:
    """Whether two workers are on one account, whose usage they then share."""
    one = of(a)
    return one is of(b) and one.same_home(one.account(a), one.account(b))


# Helpers

def _run_ended(argv: list[str], env: dict[str, str], timeout: float) -> bytes:
    """What the command printed, or TimeoutExpired once it has been ended. On Windows claude is a
    .cmd whose node outlives cmd.exe and holds the pipe open, so ending only the process found
    would leave this waiting for the child: the whole tree is ended, as the OS ends one."""
    process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, **session._popen_options())
    try:
        stdout, _ = process.communicate(timeout=timeout)
        return stdout
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.communicate()
        raise


def _same_folder(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _slashes(path: Any) -> str:
    return str(path).replace("\\", "/")
