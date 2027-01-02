# Installing AgentLoop

AgentLoop is a Python package with no dependencies. Each release on GitHub carries a wheel, which
serves Windows, macOS and Linux alike, and an install script for each kind of system.

## What it needs

- **git**, on `PATH`.
- **Claude Code** (`claude`), installed, and signed in to each account a loop will use: logged in,
  or given a token or an API key (see [Signing in to Claude in a container](container.md#signing-in-to-claude)).
  `agentloop accounts list` shows the accounts, how each signs in and the ones it finds, and
  `agentloop accounts login <account>` prints the command that logs one in.

The install script checks for both and says how to get either one that is missing. It installs
neither.

## Installing

On macOS or Linux, in a terminal:

```sh
curl -LsSf https://github.com/AxelStrem/AgentLoop/releases/latest/download/install.sh | sh
```

On Windows, in PowerShell:

```powershell
irm https://github.com/AxelStrem/AgentLoop/releases/latest/download/install.ps1 | iex
```

The script installs [uv](https://docs.astral.sh/uv/) if it is missing. uv brings its own Python, so
you need neither Python nor pipx. The script then installs the release's wheel as a uv tool, puts
`agentloop` on `PATH` for new terminals, asks whether to start the page at login (see [Starting the
page at login](#starting-the-page-at-login)), and starts `agentloop serve --open`. Ctrl+C stops the page.
The script installs nothing else, and it never asks for a key or reads one. For a release other than
the latest, use `releases/download/v<version>/` in place of `releases/latest/download/`.

While the repository is private, these addresses need access to it.

### By hand

With uv, or with [pipx](https://pipx.pypa.io) and Python 3.11 or newer, take the wheel's address from
the release you want on the repository's Releases page:

```sh
uv tool install https://github.com/AxelStrem/AgentLoop/releases/download/v0.1.0/agentloop-0.1.0-py3-none-any.whl
pipx install https://github.com/AxelStrem/AgentLoop/releases/download/v0.1.0/agentloop-0.1.0-py3-none-any.whl
agentloop --version
```

`pipx install git+https://github.com/AxelStrem/AgentLoop@v0.1.0` installs the same tag from the
source.

## The first loop

The install script starts the page. After that, start it with:

```sh
agentloop serve --open
```

This prints the page's address and opens it. The page writes the settings as you add things to it.
You start with none. Then:

1. Get an account on the tracker's Overseer server, and a key for the agents, made on its page.
2. Add an account: a Claude one, say. The first also makes the worker `main`, on it for every kind of
   work. **Edit** the worker: give it the server's address, paste the agents' key into **Paste a
   key** and **Save key**: AgentLoop checks that it signs in, keeps it in a file only you can read,
   and fills in the key file's path. A key file you made yourself works as well.
3. Add a loop from the tracker's address: on **Loops** use **Add from a tracker**, or run
   `agentloop add <address>`. It shows what the project names and asks where each of its
   repositories is cloned on this PC. A repository the definition gives an address can be cloned
   there instead: **Clone here** on the page, or `--clone` (asked on a terminal). `agentloop add --key-stdin` takes the agents' key on standard
   input, unseen on a terminal, and keeps it as **Paste a key** does.
4. Start it.

The README's "Being handed a project" says each step in full. `agentloop run <loop> --dry` checks a
loop without spending a session.

## Starting the page at login

A loop nobody stopped - cut off by a restart, or with **Auto start** on - is started again when
`serve` starts. Have `serve` start at login, and the loops come back after a restart without
anything to open:

```sh
agentloop login-start on       # start serve at each login, from now on
agentloop login-start status   # on or off; exits 0 when on, 1 when off
agentloop login-start off      # no longer; a serve already running goes on
```

The install script asks once, `[Y/n]`. With no terminal to ask on, it says the command and does
nothing. Set `AGENTLOOP_LOGIN_START=yes` (or `no`) to answer before it asks, for an unattended
install. When a login start is there already, the script leaves it as it is.

`on` starts nothing now: it arranges the next login. What it writes, for this user alone and with
no admin rights:

| | |
| --- | --- |
| Windows | the value `AgentLoop serve` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, which has `pythonw` run `agentloop-serve.pyw` in the app's data folder; that starts `serve` with no window. Task Manager lists it under Startup apps, where it can be turned off too. An older `on` wrote `agentloop-serve.vbs` to the Startup folder, which needs VBScript, which Windows is phasing out: `on` and `off` remove it |
| macOS | `~/Library/LaunchAgents/io.github.axelstrem.agentloop.serve.plist` |
| Linux | `~/.config/systemd/user/agentloop-serve.service`, enabled. Without a systemd user session, as in a container, nothing is written |

It runs the `agentloop` that `on` was run as, by its full path. When that is a build's launcher, it
runs whichever build is current at login. Run `on` again with another `agentloop` to switch. On macOS
and Linux, the `PATH` and `AGENTLOOP_HOME` of the terminal that ran `on` are written with it, since
launchd and systemd would start `serve` with a `PATH` that finds neither git nor claude. Run `on`
again after changing either one. What `serve` prints goes to `serve.log` in the app's log folder
(`%LOCALAPPDATA%\agentloop\logs` on Windows, `~/Library/Application Support/agentloop/logs` on
macOS, `~/.local/state/agentloop/logs` on Linux).

On Linux, a systemd user service starts at login and stops at the last logout, but the loops `serve`
started go on. To have it start at boot with nobody logged in, run `loginctl enable-linger`.

## Reaching the page from another machine

The page listens on `127.0.0.1` alone unless told otherwise, and a container must be told: it
cannot be reached on its own loopback from outside. Give the address to listen on with
`agentloop serve --host 0.0.0.0`, the variable `AGENTLOOP_HOST`, or the settings' `server.host`.

The page starts sessions that may run anything on this machine, and once it is on a network its
token is the only thing that keeps others out. So:

- **Only on a network you trust**, or behind a reverse proxy that serves it over HTTPS. Over plain
  HTTP, anyone who can watch the network can read the token as it is sent. Behind a proxy that
  sets `X-Forwarded-Proto: https`, the page's cookie is marked `Secure`.
- **Set the token yourself**, so you never have to read it from the logs: `AGENTLOOP_TOKEN` (in a
  container's settings), or a file named by the settings' `server.tokenFile`. It must be at least
  16 characters, with no spaces, quotes, commas, semicolons or backslashes, and it should be long and
  random. `serve` then prints the address without the token, and the page asks for it on a
  sign-in form. A wrong token is answered at most once a second.
- **Optionally, list the names** the page is reached by in `server.names` (`["nas.local:8765",
  "loop.example.org"]`), and any other name is refused. Without a list, any name is let in. A page
  on another site that points its own name at this machine (DNS rebinding) still never has the
  cookie, so the token keeps it out.

## Running in a container

Each release is also an image, `ghcr.io/axelstrem/agentloop`, for `linux/amd64`.
[container.md](container.md) covers running it with `docker run`, compose or Unraid, the volumes and
variables, signing in to Claude without a desktop, and what a redeploy does.

## Upgrading

Run the install line again: it installs the latest release over the one you have, and says so. By
hand, `uv tool install --force` (or `pipx install --force`) with the new release's wheel does the
same.

A loop runs from the installed package, and its sessions read the package's tools on every step.
An upgrade replaces those files under a loop that is running. Either stop the loops first, or run
them from a build that upgrades do not touch:

```sh
agentloop build --to <path>
```

That makes a copy at `<path>/versions/<id>`, with a launcher (`<path>/agentloop.cmd` on Windows,
`<path>/agentloop` on macOS and Linux) that runs the one built last. Start the app with the launcher.
After an upgrade, run the installed `agentloop build` again to add the new version beside the old
one. The first build recorded `<path>` in the settings, so it needs no `--to` now. Use the
`agentloop` the install put on `PATH`, not the launcher, which would copy the build it runs. A loop
already running keeps the version it started with, and one with **Auto start** on moves to the new
build between items, or within a minute while it waits for work; every loop started after the
build is on it.

`agentloop --version` says what is running: `installed` for the installed package, the commit and
the time for a build, and `from source` for a clone.
