"""The agent program an account's sessions run on, behind one interface (item engine-seam): finding
it, its command line, variables and settings file, what its stream says, its transcripts, its
accounts and their logins, and asking an account whether its usage is back.

`Engine` is the interface, and `Claude`, `Codex` (item codex-engine) and `OpenCode` (item
opencode-go), which is Codex on OpenCode Go's models, what implements it. The
loop, the page and the command line ask `of(account)` for an account's engine and never name a
program's own flags, files or variables themselves. What is the same whichever program runs is
elsewhere: running a session to its end is session.py's, waiting a limit out usage.py's, and the
accounts in the settings accounts.py's.

An account is, to its engine, the folder its settings name for it, or None for the folder
the program uses by itself; every method that takes an `account` takes that.

The script has no Codex: what that does otherwise is said at its class. The script's side, for
Claude, is `Invoke-Session` (the command line and the reading of the
stream), `Describe-Tool`, `Find-Transcript`, `Remove-Transcript`, `Get-ResumeCommand`,
`Test-UsageBack`, and the account handling at the top of run-agent-loop.ps1: `Account = N` is
`~/.claude-accountN`, `~/.claude` is the default account and no CLAUDE_CONFIG_DIR at all, and a
folder with no `.credentials.json` is only warned about.

Differences from the script, each deliberate:
- An account whose `claude` is null runs with no CLAUDE_CONFIG_DIR at all, even one the app was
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
- An account may sign in with a token (`claude setup-token`) or an API key, held in an environment
  variable its `signIn` names (item claude-container), for a container where nobody runs
  `claude auth login` at a desktop. Its status is claude's, asked with that variable set; the
  secret is never shown, and a variable that is not set is said so with no claude call.
- A probe that has not answered in `usage.PROBE_TIMEOUT` seconds counts as not back, where the
  script waits for claude as long as it takes. Its command line is a list, never a shell string.
- An account on an API key has no five-hour or weekly window: it is billed per use. Its session
  counts as stopped by a limit only when a rate report refuses it, never because the error's text
  says "limit" - an API rate limit or a spent balance is a failed session, not an hour of waiting.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from agentloop import config, fileowner, opencode, session, tools, usage
from agentloop.session import Event, SessionError, SessionResult, SessionSpec, Spent

# How long `claude auth status` may take, in seconds, before the answer counts as unknown.
STATUS_TIMEOUT = 30


@dataclass
class Found:
    """An account's folder on this PC that the settings do not name yet."""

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
    # What is wrong with it all the same: found over by a session, or not to be renewed (signin.py).
    trouble: str | None = None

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
    """One agent program. It keeps nothing of a session or an account: what a call needs is given to
    it, so one instance serves every loop."""

    # The program's name, as messages write it.
    name: str
    # The program itself, which two engines may share: what an update must not touch while a session
    # of either runs (cliupdate.py).
    program: str
    # The variable that names its account's folder, and that folder's name in the home folder when
    # no variable does.
    home_variable: str
    home_name: str
    # Whether the models a project's routes name are this program's: they are Claude's. One whose
    # they are not is told no model, unless the choice of `work` names one (item codex-worker).
    project_models: bool
    # For one whose they are not: the run setting that names its own for each route, and the model
    # of a route neither that nor the choice of `work` names one for; empty leaves it to the program.
    routes_setting: str = ""
    default_model: str = ""
    # The file in an account's folder that signing in writes, and the variables of the app's own
    # environment that sign every account in instead.
    login_file: str
    sign_in_names: tuple[str, ...]
    # Whether its reader is given what the program says on stderr (`aside`), rather than that going
    # where the app's own goes.
    reads_stderr = False
    # Whether an account with no `signIn` signs in by a login in its folder, which then has to be there.
    signs_in_by_folder = True
    # Whether an account signed in to with an API key has usage windows, as a plan has, rather than
    # being billed per use.
    key_has_windows = False

    def per_use(self, account: config.Account) -> bool:
        """Whether the account's sessions are billed per use, with no window to wait out or to show."""
        return account.sign_in_kind == "apiKey" and not self.key_has_windows

    def same_account(self, a: config.Account, b: config.Account) -> bool:
        """Whether two accounts of this engine are one sign-in."""
        return self.same_home(self.account(a), self.account(b))

    # An account's folder

    @abstractmethod
    def account(self, account: config.Account) -> str | None:
        """The folder the account's settings name, or None for the default one."""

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
        """A name for an account: `default`, or its folder's name less `.claude-`."""
        if self.normalize(account) is None:
            return "default"
        return self._suggest(config.expand(account))

    def _suggest(self, folder: Path) -> str:
        base, prefix = folder.name.lower(), self.home_name + "-"
        base = base[len(prefix):] if base.startswith(prefix) else base.lstrip(".")
        return re.sub(r"[^a-z0-9_-]", "-", base) or "account"

    @abstractmethod
    def found(self, accounts: list[config.Account], home: Path | None = None) -> list[Found]:
        """The accounts on this PC that the settings do not name yet, each with a name to suggest."""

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

    def prepare(self, spec: SessionSpec) -> None:
        """Writes what the program needs written before each session, if anything: called as the
        session is about to begin."""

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
    def reader(self, on_event: Callable[[Event], None] | None = None, spec: SessionSpec | None = None) -> Any:
        """What reads the stream of the session `spec` describes: `line` takes it a line at a time,
        passing what the session did to on_event, `finish` is called once the program has ended, and
        `result` is the SessionResult it adds up to.
        An engine whose program names its sessions itself passes an Event of kind `session` with
        that name. One that finds a call the guard did not see sets the result's `unguarded`."""

    @abstractmethod
    def limited(self, result: SessionResult, per_use: bool = False) -> bool:
        """Whether the session was stopped by a usage limit. `per_use` is an API key's account,
        which has no window to wait out: only a rate report refusing it counts then."""

    @abstractmethod
    def signed_out(self, result: SessionResult) -> str | None:
        """Why the session's account has to be signed in to again, when that is what stopped it (item
        signed-out). Asked before `limited`, which goes by words such an error may have too."""

    def login_trouble(self, account: str | None) -> str | None:
        """Why the account's login, though it works, will not last."""
        return None

    # Whether `probe` never costs anything, so that a wait may begin with one (item ncmd).
    probe_is_free = False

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
        """The variables an account's `signIn` gives its sessions, the secret read from the one it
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
        account signs in with."""

    @abstractmethod
    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        """How an account's sessions sign in, naming the variable a secret is in and never the
        secret."""

    @abstractmethod
    def sign_in_hint(self, sign_in: dict) -> str:
        """What a person does to give an account with a `signIn` its secret."""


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

# How claude begins the error of a session whose login is over, or ends it.
_CLAUDE_SIGNED_OUT = re.compile(r"^(failed to authenticate|not logged in|invalid api key|invalid authentication|oauth token (has expired|revoked))"
                                r"|please run /login|claude auth login", re.I)

_SIGN_IN_WHAT = {"token": "token (claude setup-token)", "apiKey": "API key"}
_SIGNS_IN_WITH = {"token": "a token", "apiKey": "an API key, billed per use,"}


class Claude(Engine):
    """Claude Code, `claude`. Its account is a Claude config folder."""

    name = "claude"
    program = "claude"
    home_variable = "CLAUDE_CONFIG_DIR"
    home_name = ".claude"
    project_models = True
    login_file = ".credentials.json"
    sign_in_names = tuple(config.SIGN_IN.values())

    def account(self, account: config.Account) -> str | None:
        return account.claude

    def found(self, accounts: list[config.Account], home: Path | None = None) -> list[Found]:
        """`~/.claude` as the default account and every `~/.claude-account*` folder, less the ones
        the settings already name."""
        home = home or Path.home()
        candidates: list[tuple[str, Path, bool]] = []
        if (home / ".claude").is_dir():
            candidates.append(("default", home / ".claude", True))
        for folder in sorted(home.glob(".claude-account*"), key=lambda p: p.name.lower()):
            if folder.is_dir():
                candidates.append((self._suggest(folder), folder, False))
        taken = {a.name for a in accounts}
        result = []
        for name, folder, is_default in candidates:
            folder_named = None if is_default else config.home_relative(folder)
            # same_home counts an account naming ~/.claude by its path as the default account too.
            if any(of(a) is self and self.same_home(self.account(a), folder_named) for a in accounts):
                continue
            suggested, n = name, 2
            while suggested in taken:
                suggested, n = f"{name}-{n}", n + 1
            taken.add(suggested)
            result.append(Found(suggested, folder_named, folder))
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

    def reader(self, on_event: Callable[[Event], None] | None = None, spec: SessionSpec | None = None) -> ClaudeReader:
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

    def signed_out(self, result: SessionResult) -> str | None:
        final = result.final
        said = str(final.get("result") or "") if final and final.get("is_error") else ""
        return _first_line(said).rstrip(".") if _CLAUDE_SIGNED_OUT.search(said) else None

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
        of the two removed, so that one account never runs on both. An account with none leaves both
        as the app has them: a container that sets one for every account keeps it."""
        if not sign_in:
            return {}
        kind, variable = next(iter(sign_in.items()))
        value = (os.environ if environ is None else environ).get(variable)
        if not value:
            raise SessionError(f"{variable} is not set: the account signs in to Claude with the {_SIGN_IN_WHAT[kind]} it holds.")
        return {name: value if k == kind else None for k, name in config.SIGN_IN.items()}

    def status(self, program: str, account: str | None, timeout: float = STATUS_TIMEOUT, macos: bool | None = None,
               sign_in: dict | None = None, environ: dict[str, str] | None = None) -> Login:
        """Asked of claude in the environment its sessions get. An account that signs in with a token
        or a key (`sign_in`) is asked with it set, and needs no folder: claude makes one as a
        session would."""
        macos = sys.platform == "darwin" if macos is None else macos
        folder = self.home(account)
        # A token or key the app was started with reaches every account with no signIn, as a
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
        """`claude setup-token` for a token account, which prints the token for the person to keep,
        else `claude auth login`."""
        if not sign_in:
            return [program, "auth", "login"]
        if next(iter(sign_in)) != "token":
            raise SessionError("An API key is made in the Claude Console, not by claude: " + self.sign_in_hint(sign_in) + ".")
        return [program, "setup-token"]

    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        """Its token or key, else one the app's environment gives every account, else the login in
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

    def finish(self) -> None:
        """Nothing: the stream has said it all."""


# Codex

# How long the guard may take over one call, in seconds. Codex lets a call through when its hook
# runs out of time, so this is far past what the guard takes on a loaded machine.
GUARD_TIMEOUT = 60

# What a call that only answers has no use for: the tools Codex would otherwise offer it. One it
# offers all the same - an MCP server's of the owner's own config.toml - the guard refuses.
_NO_TOOLS = ("shell_tool", "unified_exec", "view_image", "image_generation", "goals", "apps", "plugins")

# The folder, in a loop's own, that the guard leaves a file in for each call it lets through.
GUARD_MARKS = "guard-ran"

# How long `codex app-server` may take to say what an account has used, and then to end by itself,
# in seconds. It answered within one when tried.
APP_SERVER_TIMEOUT = 60
APP_SERVER_ENDS = 10

# What Codex says of a login that is over, as a turn fails and on stderr before. That it could not
# save a renewed one is only on stderr, and so is a token refused, which it may recover from.
_CODEX_SIGNED_OUT = re.compile(r"access token could not be refreshed|log ?out and sign in again|please (try signing|sign) in again|not logged in", re.I)
_CODEX_REFRESH = "failed to refresh token"
_CODEX_REFUSED = re.compile(r"\b401\b|token_expired")
_NOT_SAVED = "Codex could not save its renewed login, as Windows does not let it make a file with the owner of its auth.json: sign in from a terminal not run as administrator"


class Codex(Engine):
    """Codex CLI, `codex` (item codex-engine). Its account is the folder CODEX_HOME names. Written
    against codex-cli 0.178.0 and tried with it on Windows, and with 0.179.0 on Linux, its model a
    made-up one on loopback; macOS is untried.

    - **Its settings are a profile,** `agentloop-<loop>.config.toml` in the account's folder,
      written before each session: the system prompt, the effort and the guard hook. Codex lays it
      over the owner's `config.toml`, which is never written, so the model provider and the MCP
      servers named there are the session's too.
    - **A hook that does not run stops nothing.** Codex lets a call through when its hook cannot be
      started, fails or runs out of time, and runs none at all without
      `--dangerously-bypass-hook-trust`, saying nothing of it. So the guard leaves a mark for each
      call it lets through, and the reader holds the calls the stream shows against them: one with
      no mark ends the session.
    - **It names its sessions itself,** and each is resumed by that name.
    - **Its stream says nothing of the account's limits,** the context or the model. The file it saves
      the session in as it runs, its rollout, does, and is read beside the stream (`Rollout`, item
      codex-usage). It counts tokens and never dollars: those come of the account's own `prices`."""

    name = "codex"
    program = "codex"
    home_variable = "CODEX_HOME"
    home_name = ".codex"
    project_models = False
    routes_setting = "codexRoutes"
    _resume = "codex resume"
    # Codex's features that no session has. With this one Codex writes the shell's whole environment to
    # a file in its folder, for its commands to start from, and leaves it there when a session is
    # killed: every key the session was given would be in it.
    _features_off = ("shell_snapshot",)
    login_file = "auth.json"
    sign_in_names = ("CODEX_API_KEY",)
    reads_stderr = True

    def account(self, account: config.Account) -> str | None:
        return account.codex

    def found(self, accounts: list[config.Account], home: Path | None = None) -> list[Found]:
        """`~/.codex`, when somebody has logged in there and none of the settings is on it. Codex has no
        custom of naming others, as `~/.claude-account*` is Claude's."""
        folder = (home or Path.home()) / self.home_name
        if not (folder / "auth.json").is_file():
            return []
        if any(of(a) is self and self.same_home(self.account(a), None) for a in accounts):
            return []
        taken = {a.name for a in accounts}
        name, n = self.name, 2
        while name in taken:
            name, n = f"{self.name}-{n}", n + 1
        return [Found(name, None, folder)]

    def suggest_name(self, account: str | None) -> str:
        """`codex` for the default folder: `default` is what Claude's is called."""
        return self.name if self.normalize(account) is None else self._suggest(config.expand(account))

    # The program

    def setting(self, settings: config.Settings) -> str | None:
        return settings.codex

    def find_program(self, setting: str | None = None) -> str:
        if setting:
            path = config.expand(setting)
            if not path.is_file():
                raise SessionError(f"codex not found at {setting}, which the settings name as codex")
            return str(path)
        program = shutil.which("codex")
        if not program:
            raise SessionError("codex not found: put it on PATH, or name it as codex in the settings")
        return program

    def shell(self) -> str:
        if config.this_system() == "windows":
            return "your commands run in PowerShell, and there is no Git Bash tool"
        return f"your commands run in {Path(os.environ.get('SHELL') or 'sh').name}"

    def guide_files(self) -> list[str]:
        """What AUTOTASK.md says in the words of Claude's tools, said in Codex's; and on Windows
        what holds in PowerShell, the only shell there."""
        windows = ["AUTOTASK-codex-windows.md"] if config.this_system() == "windows" else []
        return ["AUTOTASK-codex.md", *windows]

    # A session

    def write_settings(self, dest: Path) -> Path:
        """Nothing: what Codex reads is its profile, which holds the session's effort and so is
        written before each (`prepare`)."""
        return dest

    @staticmethod
    def _loop_dir(spec: SessionSpec) -> Path:
        if spec.loop_dir is None:
            raise SessionError("a Codex session needs its loop's folder, for its profile's name and its guard's marks")
        return spec.loop_dir

    def profile(self, spec: SessionSpec) -> str:
        return f"agentloop-{self._loop_dir(spec).name}"

    def marks(self, spec: SessionSpec) -> Path:
        return self._loop_dir(spec) / GUARD_MARKS

    def prepare(self, spec: SessionSpec) -> None:
        """The profile, and the guard's marks of the session before cleared away: left there, they
        would stand for calls of this one. The shell snapshots left in the folder go too."""
        marks = self.marks(spec)
        if marks.exists():
            shutil.rmtree(marks)
        marks.mkdir(parents=True)
        home = self.home(spec.variables.get(self.home_variable))
        home.mkdir(parents=True, exist_ok=True)
        # Codex clears old ones away only while the feature is on. One that a session still uses, the
        # owner's own say, can go as well: its commands run in a login shell from then on (tried).
        for left in (home / "shell_snapshots").glob("*.sh"):
            with contextlib.suppress(OSError):
                left.unlink()
        (home / f"{self.profile(spec)}.config.toml").write_bytes(self.profile_text(spec).encode("utf-8"))

    def profile_text(self, spec: SessionSpec, windows: bool | None = None) -> str:
        lines = [f"# Written by AgentLoop before each session of the loop {self._loop_dir(spec).name}; a change made here is lost."]
        if spec.system_file is not None:
            lines.append(f"developer_instructions = {_toml(session.read_text(spec.system_file))}")
        if spec.route.effort:
            lines.append(f"model_reasoning_effort = {_toml(spec.route.effort)}")
        if spec.one_turn:
            lines += ['approval_policy = "never"', 'web_search = "disabled"', "", "[agents]", "enabled = false"]
        lines += ["", "[features]", "hooks = true", *(f"{name} = false" for name in (*self._features_off, *(_NO_TOOLS if spec.one_turn else ())))]
        # A session's commands run in its whole environment, as Claude's do, whatever the owner's
        # config.toml leaves out of it: tracker.py reaches the server by variables it holds, and
        # Codex can leave out those with KEY or TOKEN in their names.
        lines += ["", "[shell_environment_policy]", 'inherit = "all"', "ignore_default_excludes = true",
                  "exclude = []", "include_only = []"]
        lines += ["", "[[hooks.PreToolUse]]", 'matcher = "*"', "", "[[hooks.PreToolUse.hooks]]", 'type = "command"',
                  f"command = {_toml(self.guard_command(spec, windows))}", f"timeout = {GUARD_TIMEOUT}"]
        return "\n".join(lines) + "\n"

    def guard_command(self, spec: SessionSpec, windows: bool | None = None) -> str:
        """The hook's command, for the shell Codex runs it in: PowerShell on Windows, where a
        quoted path is only a string without the `&`, and where the guard's exit code is handed on
        by name; sh elsewhere."""
        windows = os.name == "nt" if windows is None else windows
        argv = [_slashes(sys.executable), _slashes(tools.path("guard.py")), "--marks", _slashes(self.marks(spec))]
        if spec.one_turn:
            argv.append("--no-tools")
        if windows:
            return "& " + " ".join(_quote_powershell(x) for x in argv) + "; exit $LASTEXITCODE"
        return shlex.join(argv)

    def command_line(self, spec: SessionSpec) -> list[str]:
        """`codex exec`, or `codex exec resume`, which takes no `-C`: it runs in the folder it is
        started in, the session's. Codex's own sandbox and approvals are off, as Claude's
        permissions are, with the guard in front of every call; a call that only answers has the
        read-only sandbox besides, since it has nothing to write."""
        route = spec.route
        argv = [spec.program, "exec", "-p", self.profile(spec)]
        if spec.resume:
            argv.append("resume")
        argv += ["--json", "--skip-git-repo-check"]
        argv += ["-s", "read-only"] if spec.one_turn else ["--dangerously-bypass-approvals-and-sandbox"]
        argv.append("--dangerously-bypass-hook-trust")
        if route.model:
            argv += ["-m", route.model]
        # The prompt is read from stdin, as `-`.
        return [*argv, spec.session_id, "-"] if spec.resume else [*argv, "-C", str(spec.workdir), "-"]

    def session_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The account's, and Claude's secrets taken out: a container gives them to every account,
        and another company's program has no use for them."""
        return {**dict.fromkeys(config.SIGN_IN.values()), **self.account_variables(account, sign_in, environ)}

    def reader(self, on_event: Callable[[Event], None] | None = None, spec: SessionSpec | None = None) -> CodexReader:
        if spec is None:
            return CodexReader(on_event)
        account = spec.variables.get(self.home_variable)
        rollout = Rollout(lambda name: self.find_transcript(name, account), spec.prices, spec.session_id if spec.resume else None)
        return CodexReader(on_event, self.marks(spec), spec.route.model, rollout)

    def limited(self, result: SessionResult, per_use: bool = False) -> bool:
        """Whether the plan's usage limit stopped it: Codex says "You've hit your usage limit" as
        the turn fails. Its other errors that speak of a limit - a context's, a rate's - are
        failures, not something to wait an hour for."""
        final = result.final
        if result.unguarded or (final and not final.get("is_error")):
            return False
        if usage.blocked(result.rate):
            return True
        return not per_use and re.search(r"\busage limit\b", str((final or {}).get("result") or ""), re.I) is not None

    def signed_out(self, result: SessionResult) -> str | None:
        final = result.final
        if final and not final.get("is_error"):
            return None
        said = str((final or {}).get("result") or "")
        return result.signed_out or (_first_line(said).rstrip(".") if _CODEX_SIGNED_OUT.search(said) else None)

    def login_trouble(self, account: str | None) -> str | None:
        """One made by a `codex login` run as administrator belongs to Administrators, and cannot be
        renewed from here."""
        if fileowner.refused(self.home(account) / self.login_file):
            return ("its auth.json belongs to another account, as after a codex login run as administrator, so it cannot be renewed "
                    "once it expires. Sign in again, in a terminal that is not run as administrator")
        return None

    probe_is_free = True

    def probe(self, program: str, variables: dict[str, str | None], settings: Path, logdir: Path) -> usage.Probe:
        """Asked of `codex app-server`, which reads the account's limits from OpenAI with no model
        call, so it costs nothing. One that does not answer - an older Codex, no login, a custom
        provider - is not back: the loop waits for the reset, and never spends a call on asking."""
        try:
            answer = self._rate_limits(program, variables, logdir)
        except (OSError, subprocess.SubprocessError):
            answer = None
        if answer is None:
            return usage.Probe(False)
        rate = codex_rate(answer.get("rateLimits"), answer.get("ordinaryUsageAllowed"))
        return usage.Probe(rate is not None and not usage.blocked(rate), rate)

    def app_server(self, program: str) -> list[str]:
        return [program, "app-server"]

    def _rate_limits(self, program: str, variables: dict[str, str | None], folder: Path) -> dict | None:
        """What `account/rateLimits/read` gives: JSON lines on stdin and stdout, the server told who
        asks first. It ends when its stdin does, and is ended when it takes too long."""
        folder.mkdir(parents=True, exist_ok=True)
        process = subprocess.Popen(self.app_server(program), cwd=folder, env=session.build_env(variables), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **session._popen_options())
        late = threading.Timer(APP_SERVER_TIMEOUT, _end_tree, [process])
        late.daemon = True
        late.start()

        def send(**message) -> None:
            process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
            process.stdin.flush()

        def answer(to: int) -> dict | None:
            for line in process.stdout:
                try:
                    said = json.loads(line)
                except ValueError:
                    continue
                if isinstance(said, dict) and said.get("id") == to:
                    result = said.get("result")
                    return result if isinstance(result, dict) else None
            return None

        try:
            send(id=1, method="initialize", params={"clientInfo": {"name": "agentloop", "version": "1"}})
            if answer(1) is None:
                return None
            send(method="initialized")
            send(id=2, method="account/rateLimits/read")
            return answer(2)
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass
            try:
                process.wait(APP_SERVER_ENDS)
            except subprocess.TimeoutExpired:
                _end_tree(process)
                process.wait()
            late.cancel()
            process.stdout.close()

    def find_transcript(self, session_id: str, account: str | None = None) -> Path | None:
        """<home>/sessions/<year>/<month>/<day>/rollout-<time>-<id>.jsonl."""
        if not session_id:
            return None
        return next((self.home(account) / "sessions").glob(f"*/*/*/rollout-*-{session_id}.jsonl"), None)

    def remove_transcript(self, session_id: str, account: str | None = None) -> None:
        path = self.find_transcript(session_id, account)
        if path:
            path.unlink()

    def resume_command(self, session_id: str, workdir: Path, account: str | None = None, windows: bool | None = None) -> str:
        windows = os.name == "nt" if windows is None else windows
        folder = str(self.home(account)) if account else None
        if windows:
            prefix = f"$env:CODEX_HOME = {_quote_powershell(folder)}; " if folder else ""
            return f"cd {_quote_powershell(str(workdir))}; {prefix}{self._resume} {session_id}"
        prefix = f"CODEX_HOME={shlex.quote(folder)} " if folder else ""
        return f"cd {shlex.quote(str(workdir))} && {prefix}{self._resume} {session_id}"

    # Signing in

    def sign_in_variables(self, sign_in: dict | None, environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """An API key, as CODEX_API_KEY: the variable `codex exec` reads one from. OPENAI_API_KEY
        it does not (tried)."""
        if not sign_in:
            return {}
        kind, variable = next(iter(sign_in.items()))
        if kind != "apiKey":
            raise SessionError("A Codex account signs in by its folder's login or with an API key, not with a token.")
        value = (os.environ if environ is None else environ).get(variable)
        if not value:
            raise SessionError(f"{variable} is not set: the account signs in to Codex with the API key it holds.")
        return {"CODEX_API_KEY": value}

    def status(self, program: str, account: str | None, timeout: float = STATUS_TIMEOUT, macos: bool | None = None,
               sign_in: dict | None = None, environ: dict[str, str] | None = None) -> Login:
        """`codex login status`, which says it in words on stderr and makes no model call. It knows
        nothing of CODEX_API_KEY, so an account on a key is told by the variable alone. What it says
        besides the kind of login - part of the key - is never kept."""
        if sign_in:
            variable = next(iter(sign_in.values()))
            if (os.environ if environ is None else environ).get(variable):
                return Login("in", "variable", "API key")
            return Login("out", "variable", detail=f"{variable} is not set")
        if not self.home(account).is_dir():
            return Login("no-folder", "folder")
        try:
            said = _run_ended([program, "login", "status"], session.build_env(self.account_variables(account)), timeout,
                              stderr=subprocess.STDOUT).decode("utf-8", errors="replace")
        except (OSError, subprocess.SubprocessError) as error:
            return Login("unknown", self.name, detail=f"codex login status failed ({type(error).__name__})")
        if re.search(r"\bnot logged in\b", said, re.I):
            return Login("out", self.name)
        if re.search(r"\bAPI key\b", said, re.I):
            return Login("in", self.name, "API key")
        if re.search(r"\blogged in\b", said, re.I):
            return Login("in", self.name, "ChatGPT" if "ChatGPT" in said else None)
        return Login("unknown", self.name, detail="codex login status said nothing this app knows")

    def login_command(self, account: str | None, windows: bool | None = None) -> str:
        windows = os.name == "nt" if windows is None else windows
        login = " ".join(["codex", *self._login_arguments()])
        if self.login_trouble(account):
            # The file goes first: one written over it would have its owner again.
            login = f"codex logout; {login}"
        if account is None:
            if windows:
                return f"Remove-Item Env:CODEX_HOME -ErrorAction SilentlyContinue; {login}"
            return f"env -u CODEX_HOME {login}"
        folder = str(self.home(account))
        if windows:
            return f"$env:CODEX_HOME = {_quote_powershell(folder)}; {login}"
        return f"CODEX_HOME={shlex.quote(folder)} {login}"

    @staticmethod
    def _login_arguments() -> list[str]:
        """`login`, which opens a browser that comes back to a port of this machine. A Linux with no
        display - a container, a server over SSH - has no browser that could, so there Codex gives
        an address and a code to enter on any machine instead (item codex-in-docker)."""
        headless = config.this_system() == "linux" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        return ["login", "--device-auth"] if headless else ["login"]

    def login_argv(self, program: str, sign_in: dict | None) -> list[str]:
        if sign_in:
            raise SessionError("An API key is made on OpenAI's platform, not by codex: " + self.sign_in_hint(sign_in) + ".")
        return [program, *self._login_arguments()]

    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        environ = os.environ if environ is None else environ
        if sign_in:
            variable = next(iter(sign_in.values()))
            unset = "" if environ.get(variable) else f" - {variable} is not set"
            return f"signs in with an API key, billed per use, from {variable}{unset}"
        if environ.get("CODEX_API_KEY"):
            return "signs in with an API key, billed per use, from CODEX_API_KEY, as the app was started"
        return f"signs in by the login in {_slashes(self.home(account))}"

    def sign_in_hint(self, sign_in: dict) -> str:
        return f"set {next(iter(sign_in.values()))} to an API key from OpenAI's platform, where agentloop runs"


# OpenCode Go

# How Codex ends a turn that Go refused for the key, and how one is that a limit stopped, for when Go
# cannot be asked. What Go says then was not seen when this was written.
_GO_REFUSED = re.compile(r"\bstatus 401\b|invalid credential", re.I)
_GO_NOT_COVERED = re.compile(r"EntitlementError|subscription required", re.I)
_GO_LIMIT = re.compile(r"\b(402|429)\b|\blimits?\b|\bbalance\b|\bcredits?\b", re.I)

# How often Go is asked what the account has used while a session works, in seconds.
GO_ASKED_EVERY = 180


class OpenCode(Codex):
    """OpenCode Go's models, run by Codex CLI (item opencode-go, an experiment): Go speaks the API Codex
    does, for every text model it has. Tried with codex-cli 0.180.0 on Linux; Windows and macOS are
    untried. What Go says of itself is read in opencode.py.

    - **Its folder is a CODEX_HOME of its own,** `~/.codex-opencode` when the account names none. The
      variable is always set, or a session would be Codex's, in `~/.codex`.
    - **The provider and the models are in the profile** written before each session, so the folder needs
      nothing in it. A second profile, `opencode-go`, has them alone, to resume a session by hand.
    - **The key is all there is to sign in with,** and it is the account: it has windows, as a plan has.
    - **Its stream and its rollout say nothing of the limits.** Go is asked beside them, as a session
      begins, every few minutes and as it ends."""

    name = "opencode"
    home_name = ".codex-opencode"
    routes_setting = "opencodeRoutes"
    # Codex's own default is a model Go does not have.
    default_model = "glm-5.3"
    sign_in_names = ("OPENCODE_API_KEY",)
    key_has_windows = True
    signs_in_by_folder = False

    PROVIDER = "opencode-go"
    _resume = f"codex resume -p {PROVIDER}"
    # Where Go is, for a test to put another in its place.
    base = opencode.BASE

    def account(self, account: config.Account) -> str | None:
        return account.opencode

    def same_account(self, a: config.Account, b: config.Account) -> bool:
        """The key's account, whatever the folders: by the variable it is in, never by the key."""
        return self._variable(a.sign_in) == self._variable(b.sign_in)

    def found(self, accounts: list[config.Account], home: Path | None = None) -> list[Found]:
        """None: there is no login to find in a folder."""
        return []

    # A session

    def catalog_file(self, spec: SessionSpec) -> Path:
        return self.home(spec.variables.get(self.home_variable)) / "agentloop-models.json"

    def own_catalog(self, program: str) -> list[str]:
        return [program, "debug", "models", "--bundled"]

    def prepare(self, spec: SessionSpec) -> None:
        """The catalog, before the profile that names it, and the profile to resume by hand with."""
        try:
            own = json.loads(_run_ended(self.own_catalog(spec.program), session.build_env(spec.variables), STATUS_TIMEOUT))
        except (OSError, subprocess.SubprocessError, ValueError):
            own = None
        made = opencode.catalog(opencode.models(self.base), own)
        if made:
            # A session does without it, or with the one before.
            with contextlib.suppress(OSError):
                opencode.write_whole(self.catalog_file(spec), json.dumps(made, indent=1))
        super().prepare(spec)
        by_hand = "\n".join(["# Written by AgentLoop, to resume a session by hand; a change made here is lost.",
                             *self._provider(spec), "", *self._provider_table()])
        with contextlib.suppress(OSError):
            opencode.write_whole(self.home(spec.variables.get(self.home_variable)) / f"{self.PROVIDER}.config.toml", by_hand + "\n")

    def _provider(self, spec: SessionSpec) -> list[str]:
        catalog = self.catalog_file(spec)
        return [f"model_provider = {_toml(self.PROVIDER)}",
                *([f"model_catalog_json = {_toml(_slashes(catalog))}"] if catalog.is_file() else [])]

    def _provider_table(self) -> list[str]:
        return [f"[model_providers.{self.PROVIDER}]", 'name = "OpenCode Go"', f"base_url = {_toml(self.base + '/openai/v1')}",
                f"env_key = {_toml(self.sign_in_names[0])}", 'wire_api = "responses"']

    def profile_text(self, spec: SessionSpec, windows: bool | None = None) -> str:
        # TOML's keys of the top level go before its first table.
        note, rest = super().profile_text(spec, windows).split("\n", 1)
        return "\n".join([note, *self._provider(spec), rest.rstrip("\n"), "", *self._provider_table()]) + "\n"

    def account_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        return {self.home_variable: str(self.home(account)), **self.sign_in_variables(sign_in, environ)}

    def session_variables(self, account: str | None, sign_in: dict | None = None,
                          environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """And OpenAI's key taken out, with Claude's."""
        return {"CODEX_API_KEY": None, **super().session_variables(account, sign_in, environ)}

    def reader(self, on_event: Callable[[Event], None] | None = None, spec: SessionSpec | None = None) -> CodexReader:
        if spec is None:
            return CodexReader(on_event)
        account = spec.variables.get(self.home_variable)
        prices = {**opencode.prices(opencode.kept_models()[1]), **(spec.prices or {})}
        rollout = Rollout(lambda name: self.find_transcript(name, account), prices, spec.session_id if spec.resume else None)
        return OpenCodeReader(on_event, self.marks(spec), spec.route.model, rollout, lambda: self.meters(spec.variables))

    def meters(self, variables: dict[str, str | None]) -> dict | None:
        """What Go says the account of a session's variables has used, or None when it does not say."""
        name = self.sign_in_names[0]
        key = variables[name] if name in variables else os.environ.get(name)
        if not key:
            return None
        try:
            return opencode.usage(key, self.base)
        except (opencode.Refused, OSError, ValueError):
            return None

    def limited(self, result: SessionResult, per_use: bool = False) -> bool:
        """Whether a limit of Go's stopped it: it failed and Go says a meter is used up
        (`OpenCodeReader.finish`), or cannot be asked and the error speaks of one."""
        final = result.final
        if result.unguarded or (final and not final.get("is_error")):
            return False
        if result.rate is not None:
            return usage.blocked(result.rate)
        return _GO_LIMIT.search(str((final or {}).get("result") or "")) is not None

    def signed_out(self, result: SessionResult) -> str | None:
        final = result.final
        said = str(final.get("result") or "") if final and final.get("is_error") else ""
        if _GO_NOT_COVERED.search(said):
            return "OpenCode Go says the key's account has no Go subscription"
        if _GO_REFUSED.search(said):
            return "OpenCode Go refused the key"
        return f"{self.sign_in_names[0]} is not set" if "Missing environment variable" in said else None

    def login_trouble(self, account: str | None) -> str | None:
        return None

    def probe(self, program: str, variables: dict[str, str | None], settings: Path, logdir: Path) -> usage.Probe:
        """Asked of Go, with no model call. When it does not answer, the loop waits for the reset."""
        meters = self.meters(variables)
        rate = opencode.rate(meters) if meters is not None else None
        return usage.Probe(rate is not None and not usage.blocked(rate), rate)

    def resume_command(self, session_id: str, workdir: Path, account: str | None = None, windows: bool | None = None) -> str:
        """The key is not in it: OPENCODE_API_KEY has to be set where it is run."""
        return super().resume_command(session_id, workdir, str(self.home(account)), windows)

    # Signing in

    def _variable(self, sign_in: dict | None) -> str:
        return next(iter(sign_in.values())) if sign_in else self.sign_in_names[0]

    def sign_in_variables(self, sign_in: dict | None, environ: dict[str, str] | None = None) -> dict[str, str | None]:
        """The key as the variable the profile names. An account that names none has the app's own."""
        if not sign_in:
            return {}
        if next(iter(sign_in)) != "apiKey":
            raise SessionError("An OpenCode Go account signs in with an API key, not with a token.")
        variable = self._variable(sign_in)
        value = (os.environ if environ is None else environ).get(variable)
        if not value:
            raise SessionError(f"{variable} is not set: the account signs in to OpenCode Go with the API key it holds.")
        return {self.sign_in_names[0]: value}

    def status(self, program: str, account: str | None, timeout: float = STATUS_TIMEOUT, macos: bool | None = None,
               sign_in: dict | None = None, environ: dict[str, str] | None = None) -> Login:
        """Asked of Go with the key, by what it has used: no model call."""
        variable = self._variable(sign_in)
        key = (os.environ if environ is None else environ).get(variable)
        if not key:
            return Login("out", "variable", detail=f"{variable} is not set")
        try:
            opencode.usage(key, self.base)
        except opencode.Refused as error:
            if error.status == 401:
                return Login("out", "variable", detail=f"OpenCode Go refused the key in {variable}")
            if error.kind == "EntitlementError":
                return Login("out", "variable", detail=f"the account of the key in {variable} has no OpenCode Go subscription")
            return Login("unknown", self.name, detail=f"OpenCode Go answered {error}")
        except (OSError, ValueError) as error:
            return Login("unknown", self.name, detail=f"OpenCode Go could not be asked ({type(error).__name__})")
        return Login("in", self.name, "API key", "Go")

    def login_command(self, account: str | None, windows: bool | None = None) -> str:
        return self.sign_in_hint({"apiKey": self.sign_in_names[0]}) + ", or name the variable that holds one as what the account signs in with"

    def login_argv(self, program: str, sign_in: dict | None) -> list[str]:
        raise SessionError("An API key is made on OpenCode's console, not by a program: " + self.sign_in_hint(sign_in or {"apiKey": self.sign_in_names[0]}) + ".")

    def sign_in_line(self, account: str | None, sign_in: dict | None, environ: dict[str, str] | None = None) -> str:
        variable = self._variable(sign_in)
        unset = "" if (os.environ if environ is None else environ).get(variable) else f" - {variable} is not set"
        return f"signs in with an OpenCode Go API key, from {variable}{unset}"

    def sign_in_hint(self, sign_in: dict) -> str:
        return f"set {self._variable(sign_in)} to an API key from OpenCode's console (https://opencode.ai/console), where agentloop runs"


# What Codex's stream says

# The shell Codex puts a command in, before the command itself: `"...powershell.exe" -Command`,
# `/bin/bash -lc`.
_WRAPPED = re.compile(r"""^(?:"[^"]*"|'[^']*'|\S+)\s+-(?:Command|l?c)\s+(?P<command>.+)$""", re.S)


def _first_line(text: str, longest: int = 140) -> str:
    line = text.strip().split("\n")[0].rstrip()
    return line[:longest] + "..." if len(line) > longest else line


def describe_item(item: dict) -> str | None:
    """One line describing what Codex did, as `describe_tool` describes Claude's calls; None for
    what is not worth a line."""
    kind = item.get("type")
    if kind == "command_execution":
        command = str(item.get("command") or "")
        inner = _WRAPPED.match(command)
        command = inner["command"].strip() if inner else command
        if len(command) > 1 and command[0] == command[-1] and command[0] in "'\"":
            command = command[1:-1]
        return f"Shell: {_first_line(command)}"
    if kind == "mcp_tool_call":
        given = json.dumps(item.get("arguments") or {}, separators=(",", ":"), ensure_ascii=False)
        return f"mcp__{item.get('server')}__{item.get('tool')}: {_first_line(given)}"
    if kind == "file_change":
        changes = [c for c in item.get("changes") or [] if isinstance(c, dict)]
        return "Patch: " + _first_line(", ".join(f"{c.get('kind')} {c.get('path')}" for c in changes))
    if kind == "web_search":
        return f"WebSearch: {_first_line(str(item.get('query') or ''))}"
    if kind == "tool_call" and item.get("tool") != "exec":
        # `exec` is the script the newer models call their tools from: what it calls is told itself.
        return str(item.get("tool"))
    return None


def _item_error(item: dict) -> str | None:
    """Why what Codex did failed, when it did: a command's exit code and the end of its output."""
    kind = item.get("type")
    if kind == "command_execution" and item.get("exit_code"):
        said = _first_line(str(item.get("aggregated_output") or "").strip().split("\n")[-1])
        return f"exit {item['exit_code']}" + (f": {said}" if said else "")
    if item.get("error"):
        error = item["error"]
        return _first_line(str(error.get("message") if isinstance(error, dict) else error))
    if kind in ("command_execution", "file_change", "mcp_tool_call") and item.get("status") in ("failed", "declined"):
        return str(item["status"])
    return None


def _window_key(minutes: Any) -> str:
    """A window's name in a rate report: Claude's for the two lengths both have, so that limits, the
    page and the usage line take them alike. A minute or so off is the same window."""
    length = usage._number(minutes)
    if not length:
        return "window"
    for known, key in ((300, "five_hour"), (10080, "seven_day")):
        if abs(length - known) <= known / 100:
            return key
    length = round(length)
    if length % 1440 == 0:
        return f"days_{length // 1440}"
    return f"hours_{length // 60}" if length % 60 == 0 else f"minutes_{length}"


def _snake(given: Any) -> dict:
    """An object with its keys as the rollout writes them; the app server writes them in camelCase."""
    if not isinstance(given, dict):
        return {}
    return {re.sub("[A-Z]", lambda m: "_" + m.group().lower(), key): value for key, value in given.items()}


def codex_rate(limits: Any, allowed: bool | None = None) -> dict | None:
    """Codex's `rate_limits`, as its rollout or its app server gives them, as the rate report Claude's
    stream gives (usage.py); None when they say nothing, as for an API key. Which window is which
    goes by its length, never by its being the primary one. `allowed` is the app server's
    `ordinaryUsageAllowed`.

    An account with credits goes on past a full window by spending them, which is billed past the
    plan: that is the extra usage an account allows or not (item 83ys)."""
    limits = _snake(limits)
    windows: dict[str, dict] = {}
    full: list[tuple[float, str]] = []
    for which in ("primary", "secondary"):
        window = _snake(limits.get(which))
        used = usage._number(window.get("used_percent"))
        if used is None:
            continue
        key = _window_key(window.get("window_minutes") or window.get("window_duration_mins"))
        resets = usage._number(window.get("resets_at"))
        windows[key] = {"utilization": used / 100, **({"resetsAt": resets} if resets is not None else {})}
        if used >= 100:
            full.append((resets or 0.0, key))
    reached = limits.get("rate_limit_reached_type")
    if not windows and not reached:
        return None
    credits = _snake(limits.get("credits"))
    overage = (bool(full) and credits.get("has_credits") is True and not credits.get("unlimited")
               and reached in (None, "rate_limit_reached"))
    refused = not overage and (bool(full and not credits.get("unlimited")) or bool(reached) or allowed is False)
    rate: dict = {"status": "rejected" if refused else "allowed", "isUsingOverage": overage, "unifiedWindows": windows}
    if full:
        # With both full, the account is usable again only once the later one resets.
        resets, rate["rateLimitType"] = max(full)
        if resets:
            rate["resetsAt"] = resets
    return rate


class Rollout:
    """What Codex saves of a session as it runs, its rollout, read on from where it was left: the
    account's limits, the context, and the tokens, priced by the model that used them.

    It holds the whole session, the runs before a resume too, and is read from its start: each call's
    tokens then keep the price of the model they were used on, where a triage and its build are on
    two. The limits are taken only from what this run adds. An agent the session starts has a
    rollout of its own, which is not read."""

    def __init__(self, find: Callable[[str], Path | None], prices: dict[str, dict] | None = None, resumed: str | None = None):
        self.spent = Spent()
        self.context = 0
        self.rate: dict | None = None
        self._find, self._prices = find, prices or {}
        self._path = find(resumed) if resumed else None
        self._model = ""
        self._at = 0
        # Where this run's own lines begin.
        self._new_from = self._path.stat().st_size if self._path else 0
        self._total = (0, 0, 0, 0)

    def read(self, name: str) -> bool:
        """Takes what was added since the last reading; whether the limits it says have changed."""
        was = self.rate
        try:
            self._path = self._path or self._find(name)
            if self._path is None:
                return False
            with self._path.open("rb") as file:
                file.seek(self._at)
                for line in file:
                    if not line.endswith(b"\n"):
                        # Codex is still writing it.
                        break
                    self._line(line, new=self._at >= self._new_from)
                    self._at += len(line)
        except OSError:
            # What it has used is not worth the session: it is read again at the next line.
            return False
        return self.rate != was

    def _line(self, line: bytes, new: bool) -> None:
        # Most lines, and the long ones, are the conversation.
        if b'"turn_context"' not in line and b'"token_count"' not in line:
            return
        try:
            said = json.loads(line)
        except ValueError:
            return
        payload = said.get("payload") if isinstance(said, dict) else None
        if not isinstance(payload, dict):
            return
        if said.get("type") == "turn_context":
            self._model = str(payload.get("model") or "")
        elif said.get("type") == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
            if isinstance(info.get("total_token_usage"), dict):
                self._used(_tokens(info["total_token_usage"]))
            if isinstance(info.get("last_token_usage"), dict):
                self.context = _tokens(info["last_token_usage"])[0]
            rate = codex_rate(payload.get("rate_limits")) if new else None
            if rate:
                self.rate = rate

    def _used(self, total: tuple[int, int, int, int]) -> None:
        """Adds what was used since the last count. A count is often repeated, which adds nothing."""
        was = self._total if all(a >= b for a, b in zip(total, self._total)) else (0, 0, 0, 0)
        self._total = total
        given, cached, written, output = (a - b for a, b in zip(total, was))
        fresh = max(0, given - cached)
        spent = self.spent
        spent.input += fresh
        spent.read += cached
        spent.write += written
        spent.output += output
        price = self._prices.get(self._model)
        if price:
            spent.cost += (fresh * price["input"] + cached * price["cachedInput"] + output * price["output"]) / 1_000_000
        else:
            spent.unpriced += fresh + cached + output


def _tokens(used: dict) -> tuple[int, int, int, int]:
    """Input, the part of it that was cached, what was written to the cache, and output."""
    return tuple(int(used.get(k) or 0) for k in ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens"))


class CodexReader:
    """What a `codex exec --json` stream says, taken one line at a time. Its last message is the
    session's answer, put with how the turn ended into the form of Claude's result event, which the
    loop reads. `marks` is the folder the guard leaves its marks in, when the calls are to be held
    against them, and `rollout` what the program saves of the session, for what the stream leaves
    out."""

    def __init__(self, on_event: Callable[[Event], None] | None = None, marks: Path | None = None, model: str | None = None,
                 rollout: Rollout | None = None):
        # The stream names no model: the one the session was started with, when it was with one.
        self.result = SessionResult(model=model or None)
        self._on_event = on_event or (lambda event: None)
        self._marks = marks
        self._rollout = rollout
        self._name = ""
        self._began = time.monotonic()
        self._answer = ""
        self._refused = False
        self._shown: set[str] = set()
        # The calls of each kind the stream has shown, by the name the guard marks that kind with.
        self._calls: dict[str, set[str]] = {"command": set(), "call": set()}

    def line(self, line: str) -> None:
        try:
            e = json.loads(line)
        except ValueError:
            e = None
        if not isinstance(e, dict):
            self._on_event(Event("raw", line))
            return
        if self.result.unguarded or self.result.signed_out:
            # What the session says while it is being ended does not change how it ended.
            return
        kind = e.get("type")
        if kind == "thread.started":
            name = self._name = str(e.get("thread_id") or "")
            self._on_event(Event("session", name))
            model = self.result.model or "of Codex's own choice"
            self._on_event(Event("init", model, data={"model": model, "session_id": name}))
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = e.get("item")
            if isinstance(item, dict):
                self._item(item, done=kind == "item.completed")
                # The limits as the session works, for the page and for ending it at extra usage its
                # account does not allow. Not at a message or a turn's end: it may be over by then,
                # and one ended there would be run again for nothing.
                if item.get("type") != "agent_message" and self._limits():
                    self._on_event(Event("rate", data=self.result.rate))
        elif kind == "error":
            self._on_event(Event("tool_error", _first_line(str(e.get("message") or "")), data=e))
        elif kind == "turn.completed":
            # What the whole session has used, its turns before a resume included. The rollout
            # says the same and what it cost (`finish`): this stands when there is none to read.
            given, cached, written, output = _tokens(e.get("usage") or {})
            fresh = max(0, given - cached)
            self.result.spent = Spent(0.0, fresh, cached, written, output, unpriced=fresh + cached + output)
            self.result.turns += 1
            self._ended("success", self._answer)
        elif kind == "turn.failed":
            error = e.get("error")
            said = error.get("message") if isinstance(error, dict) else error
            self.result.turns += 1
            self._ended("error_during_execution", str(said or "the turn failed"), is_error=True)

    def aside(self, line: str) -> str | None:
        """A line of its stderr: why the session has to be ended for it, if it does. Codex goes on
        asking for a minute with a login that is over."""
        self._refused = self._refused or _CODEX_REFUSED.search(line) is not None
        if _CODEX_REFRESH not in line.lower():
            return None
        if _CODEX_SIGNED_OUT.search(line):
            return line[line.lower().index(_CODEX_REFRESH) + len(_CODEX_REFRESH):].strip(": .")
        # A token still good goes on being used though the next could not be saved.
        return _NOT_SAVED if self._refused and f"os error {fileowner.INVALID_OWNER}" in line else None

    def _limits(self) -> bool:
        """Reads on in the rollout; whether it says the limits have changed."""
        if self._rollout is None or not self._name or not self._rollout.read(self._name):
            return False
        self.result.rate = self._rollout.rate
        return True

    def finish(self) -> None:
        """The rollout to its end, and what it adds up to. One stopped by a limit has used tokens
        too, of which its stream says nothing."""
        if self.result.signed_out and self.result.final is None:
            self._ended("signed_out", self.result.signed_out, is_error=True)
        self._limits()
        if self._rollout is None:
            return
        self.result.context = self._rollout.context
        if self._rollout.spent != Spent():
            self.result.spent = self._rollout.spent

    def _item(self, item: dict, done: bool) -> None:
        kind, name = item.get("type"), str(item.get("id"))
        if kind == "agent_message":
            text = str(item.get("text") or "").strip()
            if done and text:
                self._answer = text
                self._on_event(Event("text", text, data=item))
            return
        if kind == "error":
            # A warning is a notice - that the hooks run unreviewed, at each start - kept in the log.
            if item.get("severity") != "warning":
                self._on_event(Event("tool_error", _first_line(str(item.get("message") or "")), data=item))
            return
        said = describe_item(item)
        if said and name not in self._shown:
            self._shown.add(name)
            self._on_event(Event("tool", said, data=item))
        error = _item_error(item) if done else None
        if error:
            self._on_event(Event("tool_error", error, data=item))
        if kind in ("command_execution", "mcp_tool_call"):
            self._guarded("command" if kind == "command_execution" else "call", name)

    def _guarded(self, kind: str, name: str) -> None:
        """Holds the calls shown so far against the marks the guard left. Codex tells of a call
        once its hook has let it through, so its mark is there by then; and one that is refused is
        never told of as a call."""
        calls = self._calls[kind]
        if self._marks is None or name in calls:
            return
        calls.add(name)
        if len(calls) > sum(1 for _ in self._marks.glob(f"{kind}-*")):
            self.result.unguarded = True
            what = "a command" if kind == "command" else "an MCP call"
            self._ended("unguarded", f"the guard did not run before {what}, so the session was ended. A Codex update may "
                                     "have changed how its hooks are run or trusted", is_error=True)

    def _ended(self, subtype: str, text: str, is_error: bool = False) -> None:
        r = self.result
        r.ms = round((time.monotonic() - self._began) * 1000)
        r.final = {"type": "result", "subtype": subtype, "is_error": is_error, "result": text}
        self._on_event(Event("result", data=r.final))


class OpenCodeReader(CodexReader):
    """Codex's stream, with what the account has used asked of Go beside it: `ask` gives its meters, or
    None. Each asking while the session works is made on a thread that ends with it, so that the stream
    is never kept waiting."""

    def __init__(self, on_event: Callable[[Event], None] | None, marks: Path | None, model: str | None, rollout: Rollout,
                 ask: Callable[[], dict | None]):
        super().__init__(on_event, marks, model, rollout)
        self._ask = ask
        self._asked_at: float | None = None
        # The last meters an asking gave, and those last told of.
        self._meters: dict | None = None
        self._told: dict | None = None
        # The model's answers since a meter was seen used up, by the tokens they add: with more than
        # the one that was under way, the session is on the account's balance.
        self._output = 0
        self._past_full = 0

    def line(self, line: str) -> None:
        now = time.monotonic()
        if self._asked_at is None or now - self._asked_at >= GO_ASKED_EVERY:
            self._asked_at = now
            threading.Thread(target=self._look, daemon=True).start()
        super().line(line)

    def _look(self) -> None:
        self._meters = self._ask() or self._meters

    def _limits(self) -> bool:
        if self._name:
            self._rollout.read(self._name)
        output, was = self._rollout.spent.output, self._output
        self._output = output
        if usage.using_overage(self.result.rate) and output > was:
            self._past_full += 1
        meters = self._meters
        if meters is None or meters is self._told:
            return False
        self._told = meters
        self.result.rate = opencode.rate(meters, working=True)
        return self.result.rate is not None

    def finish(self) -> None:
        """Go asked once more: a session that failed with a meter used up was stopped by it, whatever
        its error says, but for one that had gone on past that and whose error speaks of no limit."""
        super().finish()
        asked = self._ask()
        meters = asked or self._meters
        if meters is None:
            return
        if asked is None and self._failed() and not usage.blocked(opencode.rate(meters)):
            # What was left a few minutes ago says nothing of why it failed: its error's words have to
            # (`OpenCode.limited`).
            self.result.rate = None
            return
        by_limit = self._failed() and (self._past_full < 2 or _GO_LIMIT.search(str(self.result.final.get("result") or "")) is not None)
        self.result.rate = opencode.rate(meters, working=not by_limit)

    def _failed(self) -> bool:
        return bool(self.result.final and self.result.final.get("is_error"))


# The models Codex runs, for the page to offer in a Codex route (item codex-models): each by the
# name `codex -m` takes, the name people know it by, and the efforts it takes. Read from the
# catalog codex-cli 0.178.0 ships with, `codex debug models --bundled`, which makes no model call:
# the current version of each family, the newest first, as the catalog orders them. Only an
# offer: a route may name any model, another provider's through Codex's config.toml too.
CODEX_MODELS: tuple[dict, ...] = (
    {"model": "gpt-6.3-astra", "name": "Astra 6.3",
     "efforts": ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")},
    {"model": "gpt-6.2-sol", "name": "Sol 6.2", "efforts": ("low", "medium", "high", "xhigh", "max", "ultra")},
    {"model": "gpt-6.1-terra", "name": "Terra 6.1", "efforts": ("low", "medium", "high", "xhigh", "max", "ultra")},
    {"model": "gpt-6-luna", "name": "Luna 6", "efforts": ("low", "medium", "high", "xhigh", "max")},
)


# Which engine

CLAUDE = Claude()
CODEX = Codex()
OPENCODE = OpenCode()
# Each by the name an account's `engine` gives it.
ENGINES: dict[str, Engine] = {its.name: its for its in (CLAUDE, CODEX, OPENCODE)}


def of(account: config.Account) -> Engine:
    """The engine an account's sessions run on."""
    return ENGINES.get(getattr(account, "engine", None), CLAUDE)


def same_account(a: config.Account, b: config.Account) -> bool:
    """Whether two accounts are one sign-in, whose usage they then share."""
    one = of(a)
    return one is of(b) and one.same_account(a, b)


# Helpers

def _run_ended(argv: list[str], env: dict[str, str], timeout: float, stderr: int = subprocess.DEVNULL) -> bytes:
    """What the command printed, or TimeoutExpired once it has been ended. On Windows claude is a
    .cmd whose node outlives cmd.exe and holds the pipe open, so ending only the process found
    would leave this waiting for the child: the whole tree is ended, as the OS ends one."""
    process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=stderr, **session._popen_options())
    try:
        stdout, _ = process.communicate(timeout=timeout)
        return stdout
    except subprocess.TimeoutExpired:
        _end_tree(process)
        process.communicate()
        raise


def _end_tree(process: subprocess.Popen) -> None:
    """Ends a process started in a group of its own, with everything it started."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _same_folder(a: Path, b: Path) -> bool:
    return os.path.normcase(str(a.resolve())) == os.path.normcase(str(b.resolve()))


def _quote_powershell(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _toml(text: str) -> str:
    """A string as TOML writes one: JSON's form, with its characters left as they are, since TOML has
    no surrogate pairs, and DEL, which JSON leaves alone and TOML does not allow, escaped."""
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def _slashes(path: Any) -> str:
    return str(path).replace("\\", "/")
