# AgentLoop

The agent loop that works the project trackers: it picks an item, runs a session on it - Claude's,
or OpenAI's Codex - and commits what the session changed, item after item. A local web page starts,
stops and kills each loop, several at once on several accounts, and shows each one's output as it
comes.

It needs:

- **Python 3.11 or newer.** Nothing else from PyPI; `pytest` is for the tests only.
- **git**, on `PATH`.
- **Claude Code** (`claude`), on `PATH` or named in the settings, logged in to each account a loop
  will use.

It runs on Windows, macOS and Linux. It is early work, at 0.1: it has run real loops on Windows
only, and its settings, page and commands may still change from one release to the next.

## Building and starting

To use AgentLoop, install a release with one line - `curl -LsSf
https://github.com/AxelStrem/AgentLoop/releases/latest/download/install.sh | sh` on macOS and Linux,
`irm https://github.com/AxelStrem/AgentLoop/releases/latest/download/install.ps1 | iex` on Windows:
[docs/install.md](docs/install.md). Each release is also a container image, `ghcr.io/axelstrem/agentloop`,
which [docs/container.md](docs/container.md) covers, with a template for Unraid. What follows is for a clone, to work on
AgentLoop itself.

A loop runs from a build, never from the clone, so that editing the code cannot change a loop
that is running. From a clone:

```sh
python build.py <path>
```

This makes a runnable copy at `<path>` and records `<path>` as the settings' `install`. Later builds
go beside the earlier ones, under `<path>/versions/`, and `<path>/current` names the one to run.
A loop already running keeps running from the build it started with. Start the app with the
launcher the build makes:

| | |
| --- | --- |
| Windows | `<path>\agentloop.cmd serve --open` |
| macOS, Linux | `<path>/agentloop serve --open` |

`serve` prints the page's address, `http://127.0.0.1:8765/?token=...`, and `--open` opens it in
the browser. The page only answers on this machine, and only to a browser that has the token
(`docs/install.md` says how to reach it from another machine, as a container needs). A
loop started from the page is a process of its own: it keeps working when the app is closed, and
the app finds it again when it next starts. **Stop everything** on the page, or `agentloop quit`,
ends the loops too. `<path>/agentloop login-start on` (`agentloop.cmd` on
Windows) has the launcher start `serve` at login, so that loops come back after a restart: see
[docs/install.md](docs/install.md#starting-the-page-at-login).

## The page

- **Loops** - each loop on this machine, with its state, the item it is on, and its output. A loop
  is a project, a worker, and where that project's repositories are on this PC. **Start**; **stop**,
  which ends the loop once the item at work is done; **kill**, which ends the session at work now.
  Kill is under the chevron beside Stop; a killed session is carried on at the next start, unless
  you choose there, or beside Start, to have a new one begun on its item. If something is missing
  before a loop can start (a repository's folder, a key file), the page says what. **Stop everything**
  stops or kills every loop, and then closes AgentLoop itself unless you untick that.
- **This machine** - the accounts that sessions run on (Claude, Codex or OpenCode Go, each with its
  sign-in, usage and limits); the workers, each with its accounts, which model runs each kind of
  work, and the Overseer server it reaches the trackers on, with its key file; and the machine's
  settings.

The same, from a terminal:

```sh
agentloop start <loop>     # as the page's start
agentloop stop <loop>
agentloop quit             # stop every loop and then the page; --kill ends the sessions at work now
agentloop hand-over <loop> # its unfinished item to any other loop here; with --discard, begun again
agentloop kill <loop>      # with --fresh, on kill or start: a new session on the item, not the ended one
agentloop status [<loop>]
agentloop run <loop>       # one loop in this terminal, as run-agent-loop.ps1
agentloop run <loop> --dry [--item <handle>]   # stop where the first session would begin: no session run
agentloop review <project> [<run>] [--all]   # what a run did and cost, as review-run.py
agentloop tracker <loop> <command> ...      # tracker.py on the loop's tracker, with its server and key
agentloop --help           # every command; <command> --help for its options
```

## Being handed a project

A new PC needs no settings file made by hand: the page writes the settings as you add each
thing below, and `serve` starts with none.

A project comes from its tracker's address. The tracker is a document on an
[Overseer](https://github.com/AxelStrem/Overseer) server - anyone's, not only the owner's - and the
project's definition is a document beside it: what the project is, its repositories, the systems
it runs on, its settings and its tools. It holds nothing of anyone's PC: no paths, no accounts, no
keys. AgentLoop needs nothing of Overseer on your PC: `tracker.py` reads and
writes the tracker through the server, and reads the project template the tracker inherits from
the server too. So the server must be recent enough to hand that template out. If it is not, or
if its template is a version this AgentLoop does not know, a session's `tracker.py` stops with one
line naming both versions and saying which side to update.

1. **An account on the server.** The server's owner invites you, or you run a server of your own.
2. **An account for the agents.** Sessions comment and move items under their own name, not
   yours: an account of their own, invited like yours, keeps their edits apart and lets you share
   only some documents with it. Signed in as that account, make a key on the page's "Keys", in the
   account drawer (`POST /account/keys`). The key is shown once: save it in a file of its own,
   such as `~/.overseer/agents.key`, readable only by you. If the agents act as you instead,
   make the key on your own account.
3. **Share the tracker** with the agents' account, to edit, and the trackers beside it that its
   sessions may read or file into. If someone hands you a project, they share it with your
   accounts.
4. **Get the code.** Clone the repositories the project names: **Add from a tracker** (step 6)
   shows each of them, with a line saying what it is, and offers **Clone here** for each one whose
   address the project gives.
5. **Add an account:** on **This machine**, or with `agentloop accounts add <folder>` (`default` for
   `~/.claude`; with `--engine codex`, a Codex folder, `default` for `~/.codex`). `agentloop accounts
   list` also shows the folders it found that are not added yet, and `agentloop accounts login
   <account>` prints the command that logs one in. The first account also makes the **worker** `main`,
   on it for every kind of work; a further one is ticked in the worker that is to use it. Give the
   worker the server's address and the agents' key: **Edit** it, paste the key into **Paste a key**,
   and AgentLoop checks it signs in and keeps it in a file only you can read - or give the path of a
   key file of your own. The key itself never goes in the settings. The server and key belong to the
   worker, so one machine can work trackers on two servers through two workers, one for each.
6. **Add a loop and start it.** From a tracker's address: on **Loops**, **Add from a tracker**.
   Give the address as Overseer's page shows it, the key file for that server (the worker's when
   left empty) and the worker, then **Read**. The page shows what the project is and names, and
   asks where each repository and place is on this PC. On a machine with no browser, run
   `agentloop add <address>` instead, with `--key-stdin` to pipe or type the key in. A tracker on another server than the
   worker's is fine: the loop then carries that server and key file itself. Then start it.

Nothing is guessed: no setting defaults to a server, a path or an account. When one a loop needs
is missing - a repository's folder, the worker's server, the key file - the page and
`agentloop run` say which, by name, and the loop does not start.

`agentloop run <loop> --dry` checks a loop without spending a session. It reads the settings, finds
the repositories, reads the tracker and picks the item (or the one `--item` names). It writes the
system prompt and the prompt a session would get to `dry/` in the loop's log folder, then stops.

## What a session may and may not do

Each session works one item, in the repositories its loop names. A guard runs before every tool call
the session makes, and refuses, in any permission mode:

- **git commit and push.** The loop commits each session's changes itself, one commit per
  repository, with only the files that session changed. Nothing is ever pushed: the owner pushes.
- **Reading a `.env` file** (`.env.example` is allowed).
- **Reading the agents' key**, or the variable that says where it is. `tracker.py` reads it, and
  nothing else needs to.

Logs are in the app's data folder (`%LOCALAPPDATA%\agentloop` on Windows,
`~/Library/Application Support/agentloop` on macOS, `~/.local/state/agentloop` on Linux), under
`logs/<project>/`. You get one JSON-lines transcript per session, `attempts.jsonl` (the record of
every session on each item), and each loop's output and state under `loops/<loop>/`. They hold
transcripts of your code, so they stay on this machine.

## Settings

Every setting is in [docs/settings.md](docs/settings.md): what a project's definition and the
machine's `settings.json` hold, where each file lives on each OS, and the run settings a project or
a loop can change. [docs/examples/](docs/examples/) has examples of both.

Voice messages are turned into text by local Whisper or OpenAI: [docs/voice.md](docs/voice.md) says
how to set up Whisper (`agentloop voice setup`) and try an engine on a recording.

A Godot plugin files reports into a tracker from inside a running game: [docs/godot.md](docs/godot.md).

Each kind of work can run on a different provider's account: which, at what model and effort and in
what order of priority, is in the worker's table ([settings.md](docs/settings.md#how-an-item-gets-its-account)).
[docs/codex.md](docs/codex.md) says how to add a Codex account; as an experiment, OpenCode Go's
models can be used too: [docs/opencode.md](docs/opencode.md). Sessions on any of them can model in
Blender: [docs/blender.md](docs/blender.md).

## Developing

```sh
pip install -e .[test]
python -m pytest -q
```

In the loop's container, the repository's `Brewfile` installs Homebrew's `pytest`, which runs the
suite with nothing installed into the image's Python: `pytest -q` from the repository, or `pytest -q
tests/test_<part>.py` for one part. It finds the package because `pyproject.toml` sets `pythonpath =
["src"]`.

The suite is kept small, and runs in seconds: it checks what would break an install or a loop
outright. The package imports and each command starts; settings are read, written and refused where
they are wrong; tracker.py reads a tracker and its project template from the files in
`tests/fixtures/tracker`, with a stub of the server in the test's own process; the commit step
commits only a session's own changes; and a build makes a runnable copy. No test runs a Claude
session, starts an Overseer server or reaches the network, so the suite needs nothing but Python,
pytest and git.

## Licence

MIT, in [LICENSE](LICENSE).
