# Projects and machine settings

What each of AgentLoop's settings holds, how it is written, and where it lives. The example settings
in [`examples/`](examples/) are loaded by the tests, so they stay ones that load.

A loop is made of three things, and a worker runs on accounts:

| | is | lives in | handed to someone? |
| --- | --- | --- | --- |
| **Project** | its definition, a document beside its tracker, and its tools beside that | on the Overseer server | by the tracker's address, and a share |
| **Account** | one sign-in that sessions run on, to Claude, Codex or OpenCode Go, and how much of it may be used | machine settings | no |
| **Worker** | who a loop is to the tracker, an Overseer account; which accounts do its work, and which model runs each kind of it | machine settings | no |
| **Loop** | a project, a worker, and where the project's repositories are on this PC | machine settings | no |

A loop is what the page starts, stops, kills and starts again. A project holds nothing of a PC: no
path, no account, no key, no address of a server's key.

## Format

JSON, read and written with the standard library. It has no comments, so what each field means is
here, and in the page's one-line help. Every file has a `"format"`, `2` for `settings.json`, so a
later change can be detected and converted rather than guessed at (see "Moving from format 1").

- Paths are written with forward slashes (`C:/src/Overseer`), which every OS and both
  shells read; a backslash would have to be doubled. A leading `~` is the user's home folder.
  Nothing else is expanded: no `$HOME`, no `%APPDATA%`.
- A file is written whole to a temporary file beside it and renamed over it, so a crash leaves the
  old file, not half of a new one. Keys the app does not know are kept as they were.
- A secret is never in these files: `keyFile` is the path of a file that holds the key.

## The agents' key

A key pasted into **Paste a key** - beside the key file, in a worker's editor and in **Add from a
tracker** - or given to `agentloop add --key-stdin` (item `paste-key`) is sent to its server once,
`GET /account/me`, as the check that it signs in; nothing is written for one the server refuses. It
is then written to `keys/<host>-<account>.key` in the config folder, and `keyFile` holds that path:

- macOS and Linux: `keys/` is `0700` and the file `0600`.
- Windows: `keys/`, before any key is written into it, and then the file have an ACL naming the
  current user alone, with nothing inherited (`icacls`); the app checks the ACL after setting it,
  and removes the file rather than leave it readable by others.

The key is not written to the settings, a log or any answer of the page. The server it is for is
the one the worker's editor names, or in **Add from a tracker** the address's, else the worker's.
Pasting a key for the same server and account again overwrites its file. A file is never deleted
with the setting that named it: a worker whose server is turned off says where its key file is left.


## The project

A project is defined by a document beside its tracker: `<name>.os` keeps it in
`<name>.project.os`, made from Overseer's `projects/project_definition.os` and mounted read-only as
`definition`, so an agent's key can read it and the server refuses it a write. AgentLoop needs
only the tracker's address: one `GET /v1/node` of `project/definition/definition` through the
tracker gives the lot. [`examples/quill.project.os`](examples/quill.project.os) is one.

| field | what it is |
| --- | --- |
| `description` | what the project is, its rules and how to check work on it: given to sessions as `# What the project is`, with `{name}` filled in (see "What a session is told of the machine") |
| `Repos` | the repositories the project works in, in order, each with `name` and `about`, a line saying what it is; sessions run in the first |
| `Places` | the folders the description names that are not repositories (`press`), each with `name` and `about`; may be empty |
| `systems` | the systems the project runs on, from `windows`, `macos` and `linux`, comma-separated; empty for every one |
| `settings` | the project's overrides of the run settings (below), as JSON text; may be empty |
| `Tools` | the project's own scripts: each `file` with its `sha256` and the `systems` it is for (empty for every one) |
| `summary` | what the project is to the projects that use it: what it offers, where its documents and skills are, what to file there; may be empty |
| `Uses` | the projects this one builds on, each named as its tracker is, with an optional `about` saying what is particular to this project; may be empty |

The project's name is the tracker's, without `.os` - `quill` for `quill.os` - because
`<project>:<handle>` names depend on it. The tracker itself is never a file in a repository: every
edit is sent to the server as it is made.

A repository name is lower case letters, digits, `-` and `_`. It is the project's own word for a
repository (`orchard`, `orchard-server`, `orchard-docs`), not a folder name on any PC. A place is
named like a repository, and is neither a repository's name nor `tools`, `bundle` or `python`
(below). A loop on a project whose `systems` leaves out this OS is refused on start, saying which
systems the project runs on. An error names the field: `alice/projects/x.os definition:
settings.nope: no such setting`.

### The projects it uses

Each project in `Uses` is a tracker beside this one, whose own definition is read when a run starts
and whenever this project's definition changes. Its `summary`, the use's `about`, and its repositories go
to sessions as `# Projects this one builds on`, after `# What the project is`: a repository at
this machine's folder where this project places one of the same name, else at its `url`. A summary
is taken as it is, with no acceptance, and is not filled in with this machine's `{name}`s. When the
server cannot be reached the summaries last read are used, kept in `uses.json` in the loop's folder;
a project with no definition, or one the key cannot read, is named with what went wrong. Only the
projects listed are read, not the ones they use in turn.

Not in the definition: the server's address and the key file (the worker's), and the
repositories' folders (the loop's).

### Its tools

The tools are plain files kept beside the definition document on the server, in
`tools/<name>.project/`, which a read share is enough to fetch and only an edit share can change.
`tracker.py`, `features.py`, `motion.py`, `blender.py`, `guard.py` and `AUTOTASK.md` are not among them: they are the app's.
The ones for this machine's system are fetched into `loops/<loop>/project/tools/`, and `{bundle}`
names `loops/<loop>/project`, so a description runs `{bundle}/tools/probe.ps1`. A file whose
sha256 is not the one listed is never written, and refuses the start or the add, naming the file.
A text file's sha256 is of its text with CRLF and a lone CR read as LF, so a copy whose line
endings git rewrote is still the file listed; a file with a NUL byte in its first 8000 bytes is
binary and hashed as it is. A fetched file is written as the server gave it, but a `.cmd` or
`.bat` on Windows is written with CRLF, which cmd.exe needs. A project that lists none for this
system has no `{bundle}`. A path in `Tools` is relative, with `/`, plain names and no `..`.

### Its setup script

A tool ticked **Setup** in the definition is the script that installs what the project's sessions
need: a compiler, Node, a browser. It is the setup for the systems that tool is for, and a system
has at most one, so a project gives `setup.sh` for `linux, macos` and `setup.ps1` for `windows`, or
one `setup.py` for every system. It is fetched and checked by its sha256 like any tool. A changed
one is a changed definition, so under `acceptDefinition` `"ask"` it does not run until the change
is accepted.

A loop runs it before its first session, and again before the next session whenever its sha256
changes, its last run failed, or the loop works in a clone it has not been run for. It runs as the person running AgentLoop, never as root: a loop
running as root refuses it. It is started by its kind: `.ps1` with `pwsh` (else Windows
PowerShell), `-NoProfile -ExecutionPolicy Bypass -File`; `.sh` with `bash` (else `sh`); `.py` with
the Python the app runs on; `.cmd` and `.bat` with `cmd /c`; anything else as itself. Its working
folder is the project's own, `<data>/projects/<project>/env`, and it gets the app's environment
with:

| Variable | What it is |
| --- | --- |
| `AGENTLOOP_PROJECT_ENV` | the project's folder, with forward slashes: install here |
| `AGENTLOOP_SYSTEM` | `windows`, `macos` or `linux` |
| `AGENTLOOP_PROJECT` | the project's name |
| `AGENTLOOP_REPOS` | the loop's clones, one path a line in the definition's order: for a script that installs a commit hook in them, say |

That folder is shared by every loop of the project on the machine, and outlives upgrades, and a
container's redeploys when the data folder is a volume. The script writes what it installs there,
`CARGO_HOME`, `RUSTUP_HOME`, a Node folder or a browser cache, and should be safe to run again: it
skips what is already there. Installing system packages is not its job, since that needs root.
On a bare machine it checks for them, and fails naming what is missing.

It leaves `session-env.txt` in the folder to say what every session gets, one line each:

```
# comments and blank lines are skipped
PATH={env}/cargo/bin
CARGO_HOME={env}/cargo
RUSTUP_HOME={env}/rustup
```

`PATH=<folder>` puts a folder in front of PATH, in the order written. `NAME=value` sets a variable.
`{env}` is the project's folder, so the file stays right if the data folder moves. A variable the
app sets for a session itself, anything starting `OVERSEER_`, `CLAUDE_`, `ANTHROPIC_`, `CODEX_`,
`OPENAI_`, `AGENT_` or `AGENTLOOP_`, and `OPENCODE_API_KEY`, is refused, as is a line that is neither form. Every command a session runs gets
these, including the hooks Claude or Codex runs, and its system prompt names the folder.

The script's output goes to the loop's output on the page. If it exits with anything but 0, or
leaves a file that does not read, the loop does not start. The loop's row on the page then shows
"setup failed", with the end of the output behind "more" beside it. **Rerun setup** in the row runs the script again
(**Run setup** while it has yet to run). The button is there whenever the project has a setup script,
so seeing it does not mean that a setup is needed: its tooltip says whether one is. It does not touch
the accounts or their sign-ins. On a loop that is stopped it runs at once, in a run that sets up and ends.
On a loop that is running it runs before the next session. `agentloop setup <loop>` runs it in a terminal if it is due, and
`--again` runs it even if it is not. What the last run did is kept in
`<data>/projects/<project>/setup.json`.

A machine that already has the tools, such as the owner's own, sets `setup` to `"off"`, in its
`defaults` or in a loop's settings.

A project's own script can keep its results in its tracker, in a list the project's document
declares of its own - a tab it added, as Brocessor keeps its benchmark runs:

```sh
"$AGENTLOOP_PYTHON" "$AGENTLOOP_TRACKER" append <list> @record.json
```

Every session has `AGENTLOOP_TRACKER`, the path of `tracker.py`, and `AGENTLOOP_PYTHON`, the
Python to run it with; the server, the key file and the tracker are set for it already, so the
script never handles the key. `<list>` is the list's address under the tracker's root, and the
record is a JSON object: each field typed by its JSON - text, a whole number, any other number,
true or false - or given as `{"Timestamp": "..."}`, and a list of objects appended under the new
entry. The lists `tracker.py` governs - Items, History, Features and the template's others - are
refused. Run by hand, outside a session, the same is `agentloop tracker <loop> append <list>
@record.json`, which runs `tracker.py` with that loop's server, key and tracker.

```sh
#!/bin/sh
# setup.sh: Rust for the project's sessions, in its own folder.
set -e
export CARGO_HOME="$AGENTLOOP_PROJECT_ENV/cargo" RUSTUP_HOME="$AGENTLOOP_PROJECT_ENV/rustup"
command -v cc >/dev/null || { echo "missing: a C compiler (build-essential)"; exit 1; }
[ -x "$CARGO_HOME/bin/cargo" ] || curl -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path
cat > "$AGENTLOOP_PROJECT_ENV/session-env.txt" <<'EOF'
PATH={env}/cargo/bin
CARGO_HOME={env}/cargo
RUSTUP_HOME={env}/rustup
EOF
```

```powershell
# setup.ps1: the same on Windows.
$ErrorActionPreference = 'Stop'
$env:CARGO_HOME = "$env:AGENTLOOP_PROJECT_ENV/cargo"; $env:RUSTUP_HOME = "$env:AGENTLOOP_PROJECT_ENV/rustup"
if (-not (Test-Path "$env:CARGO_HOME/bin/cargo.exe")) {
    Invoke-WebRequest https://win.rustup.rs -OutFile rustup-init.exe
    ./rustup-init.exe -y --no-modify-path; if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
Set-Content -Encoding utf8 "$env:AGENTLOOP_PROJECT_ENV/session-env.txt" "PATH={env}/cargo/bin`nCARGO_HOME={env}/cargo`nRUSTUP_HOME={env}/rustup"
```

### Its Brewfile

On a machine where `AGENTLOOP_BREW` is `1`, which the container image sets (item `brew-tools`),
a project's tools come from Homebrew, listed in a `Brewfile` at the top of its first repository, in
Homebrew's own format (`brew "jq"`, `brew "node@22"`). Homebrew itself is the machine's, one prefix
shared by every project (in the container, a volume: [container.md](container.md)).

| | |
| --- | --- |
| Before each session | `brew bundle check`; when something is missing, `brew bundle install --no-upgrade --file=<Brewfile>`, its output in the loop's |
| A session that needs a tool | adds its line to the Brewfile and runs that same install itself, then goes on; the loop commits the Brewfile with its work |
| `brew install`, `upgrade`, `tap`, `uninstall` | refused by the guard, so the Brewfile stays the one record |
| An install that fails | the loop does not start, and says so; fix the Brewfile and start it again |
| No Brewfile | nothing is installed; the session is still told how to start one |

Anywhere `AGENTLOOP_BREW` is not `1` (a person's own Mac or Windows PC), none of this runs and
sessions are not told of it. It is never on for Windows. It runs before the setup script, which a
project may still have for what Homebrew does not give, so that script can use what the Brewfile
installs: in the container, a script that runs `npm` needs `brew "node"` in the Brewfile.

### The copy a loop keeps

Each loop keeps the definition it last read in `loops/<loop>/definition.json` (the tracker, a
hash of what was read as its version, when it was read, and the definition), written only once it
passes its checks. A run that cannot reach the server starts from that copy and says so first,
with the tools fetched with it - unless one is missing or was changed on this machine; a run with
neither does not start, and says why. A definition the server gives that fails its
checks stops the run even with a copy kept. The page shows a loop from its copy and never waits on
the server.

### Adding a loop from a tracker's address

A loop on a tracker is added from its address (item `loop-from-url`): on **Loops**, **Add from a
tracker**, or `agentloop add <address>` on a machine with no browser. The address is what
Overseer's page shows for the tracker, `https://host[:port][/prefix]/doc/<document>` or
`...?doc=<document>`. The server is everything before `/doc/`. The tracker's name alone,
`alice/projects/x.os`, means the chosen worker's server. With the address come the key file for
that server, left empty for the worker's, and the worker.

AgentLoop reads the definition and shows the first paragraph of its description and its headings,
the systems, and each repository and place with its `about`. It then asks for a folder for each,
the loop's name (the project's, by default) and the run settings. All of it is checked before
anything is saved: the name is free, this system is one of the project's, each repository is a
folder inside a git repository, and each place exists. Every field that is wrong is said at once.
The tools for this system are fetched before anything is saved: one the server does not give, or
gives with another sha256, refuses the add. Once saved, the loop's `definition.json` is the
definition just read, so its first run starts from it, and a later edit is a change (below).

`agentloop add` takes `--repo name=path` and `--place name=path` for each, and `--key-stdin` for a
key read from standard input rather than a key file (see "The agents' key"). On a terminal it asks
for the ones left out, and asks again for one that is refused. Without a terminal it names every
flag still needed and saves nothing.

A repository the definition gives an address, its `url` and maybe a `branch` (item `clone`), shows
that address beside its folder, and the folder is offered: beside the folder given for another of
the project's repositories, else `<AGENTLOOP_CODE>/<repo>` where that variable names the machine's
one folder of clones (the container's `/code`), else `<home>/<project>/<repo>` under this machine's
home. **Clone here**
clones it into that folder when the folder is missing or empty, and uses it as it is when it is a
clone of that address already, over https or ssh alike. A folder holding anything else is refused,
by name, and nothing in it is touched. The clone is the person's own git with their own
credentials; on the page git asks for no password, so a repository that needs one it does not
keep fails. A GitHub address is cloned in the form this machine signs in with (see "HTTPS or SSH"
below). A clone that fails says which repository and stops: nothing is retried.
`agentloop add --clone` clones each `--repo` path the same way before the add checks it, and on a
terminal `agentloop add` offers the folder and asks before cloning. A repository with no address
asks for a folder, as above.

When the server or the key file is not the worker's, the loop carries them as its `overseer`
(below), and the page shows the server's host beside its project. The worker's accounts still run
its sessions.

### A project of the script's

A project of `run-agent-loop.ps1` is a `projects/<name>.psd1` with its brief `<name>.md` and its
tools folder `<name>/` beside it. `agentloop import-psd1 <file> --out <folder>` writes it out as
what goes beside its tracker: the definition `<name>.project.os` - the tracker's own description,
then the brief, less its opening paragraph and its table of `{name}` rows, whose lines become each
repository's and place's `about` - and its tools under `tools/<name>.project/`. The tracker's
description is read with the `.psd1`'s `Server` and `KeyFile`, or given with
`--tracker-description <file>`. It prints the steps left - putting the files on the server, the
line that points the tracker's mount at the definition, sharing it with the agents to read only -
and the `agentloop add` line that adds the loop once they are done, with the `.psd1`'s key file and
repositories. It writes nothing to this machine's settings.

There are no local bundles: a project is only ever read from its tracker (item
`drop-bundle-source`). Settings that list `bundles`, or a loop that names a `project` in place of
its `tracker`, are refused, saying so; the empty `bundles` list settings written earlier hold is
let be, and dropped when the settings are next saved.


### Items for one bot

An item is kept for one bot by its `for` column - the template's `assignee`, an account picked from
the server's directory (item `for-col`). An item for an account is free only to the loops whose key
signs in as it; the others list it as `held for <name>`, as below, and a claim of it refuses, saying
whom it is for. A loop that claims an item for no one gives it to its own account, and its release
leaves it so: from then on only that bot's loops take the item, and the build after a triage, or any
later session, stays with it. To hand an item to another bot, or back to every loop, change or clear
its `for` column on the page. An item filed by a session is for no one until a loop takes it.

The column, when set, decides alone: the mentions below count only on an item for no one. An item is
kept for particular bots by mentioning them: `@` and the Overseer account a bot's key
signs in as, by its display name as the page shows it (its bold, colours and icons taken out, as
Overseer's own `people::plain` does) or by its username, in any case. A display name may hold
spaces, `@Zombo Bot`, and the longest name that fits is the one meant. A mention that runs on into a
letter, a digit, `-` or `_` names no one, and neither does an `@` inside a word, as in an address.

A mention counts in two places:

- **The title**, anywhere in it. It holds until the title is edited.
- **The end of the last comment not written by a loop**: the run of mentions it ends with, with
  only spaces, commas and closing punctuation after them, as in `... rework it. @Zombo Bot` or
  `@a, @b`. A mention in the middle of a comment does not count. A comment is a loop's when its
  status names a model, as `tracker.py` signs every comment a session adds, so a bot's replies
  never let go of an item. A person's later comment does: unless it ends with a mention too, the
  item is open to every loop again.

An item mentioning accounts is free only to the loops whose key signs in as one of them. Other loops
never take it, not even through a session's `NEXT:`, and their `tracker.py queue` lists it as
`held for <names>`. Any account can be mentioned, a person's too: an item ending with `@ap31` is
then held for that person, and no loop takes it. An item mentioning no one is open to every loop.

The names come from the server's directory of people, which a tracker mounts as `people` in its
project (`mount people (source="../../people.os/People", ...)`), as the project template expects.
A tracker that does not mount it knows only the loop's own account, by its username and display
name. The directory is read only when some item holds an `@` where a mention would count. The
`bot-<username>` tags of 0.1.8 mean nothing now.

A loop that sees items held for other accounts writes them, with its own account, into its status. The page then marks its row with `N items for bots not run here` when
no running loop on this machine, on the same tracker, signs in as any of those accounts. A loop on
another machine may still run them, so this is a warning and nothing more.


### When the definition changes

A definition can change while a loop runs on it (item `doc-change`). A tool's sha256 is part of it,
so a changed tool is a change like any other: its files are fetched with it, wait in
`project-pending/` while it waits, and the ones it replaced stay in `project-previous/` until it
is dismissed. The diff names each tool added, removed or changed, with a changed text file's lines. `definition.json` is the
definition the person running the loop has **accepted**. The first read is accepted as it is:
starting the loop is agreeing to it. After that, the loop asks again between sessions, after a wait
for work, and when a run starts. Between sessions it asks with `GET /v1/source?since=<version>` of
`<name>.project.os`, which costs a `304` while the document has not changed. It reads the definition
again only when the document has changed, and only a definition that differs by its hash is a
change: the document written again with the same content is not one. A server that cannot be
reached between sessions is not a change either: the run goes on, and says so once.

What a change does is the loop's `acceptDefinition`. Only the machine says it, in its `defaults` or
a loop's `settings`. A project's settings may not, since it is the project that changes:

- **`"auto"`**, the default: the run goes on with the new definition at once. Its settings are taken
  again, and its system prompt is written again. The definition it replaced is kept in
  `definition-previous.json`. That is the oldest one not yet dismissed, so the change shown is all
  of it. The page marks the loop `changed` until someone dismisses it.
- **`"ask"`**: the change is kept in `definition-pending.json`, and `definition.json` is left as it
  is. The loop finishes the session it is in, then runs no more sessions. It is `held` on the page,
  marked `changed: accept?`, until the change is accepted. A run started while a change
  waits is held before its first session. Stop and kill still work while it is held. A change put
  back on the server before it was accepted is no change any more.

Under either setting:

- A repository or place in the new definition that the loop has no path for holds the loop, `held`,
  until the path is given in the loop's settings. Accepting does not give the path.
- A system the machine is not on stops the run, as it refuses a start.

To see the change and act on it:

- **On the page:** click the chip. It shows the diff: the description line by line, and the
  repositories, places, systems and settings added, removed or changed. Then **Accept** (or
  **Dismiss**, under `auto`), which is `POST /api/loops/<loop>/accept-definition`.
- **In a terminal:** `agentloop show-definition <loop>` prints the definition and the same diff.
  `agentloop accept <loop>` accepts a waiting change, or dismisses one already in use.

A loop that is not running reads its definition only when it starts, and the page judges whether
it can start on the copy it last read. So the page's **Start** reads the definition from the server
again first, as the start would, and settles it as above (`POST /api/loops/<loop>/read-definition`);
the dialog that says what keeps a loop from starting has **Read definition again** for after it is
put right on the server. `agentloop read-definition <loop>` does the same in a terminal, then shows
the definition as `show-definition` does. A `systems` set wrong and then put right is picked up so:
under `auto` at once, under `ask` as a change to accept, which a start judges the system on - the
run is held for it rather than refused. A running loop reads it itself between sessions, and is
left to.

A running loop sees what is accepted within a few seconds, and goes on. A loop's JSON gains
`definitionChange` (`{"pending", "read_at", "diff"}`, or `null`) and `acceptDefinition`. While a
change waits, `definition` and `missing` are judged on the changed definition, so its paths can be
given before it is accepted.


## Machine settings

One `settings.json`, in this OS's place for an app's settings.

| field | what it is |
| --- | --- |
| `format` | `2` |
| `accounts` | a list of accounts, below |
| `workers` | a list of workers, below |
| `defaultWorker` | the name of the worker a loop made on the page starts with; absent or `null` is the first worker (item `accounts`) |
| `loops` | a list of loops, below |
| `loopTree` | the order and the groups the page shows the loops in, below under Loops; absent shows them as `loops` lists them (item `loop-tree`) |
| `defaults` | run settings this PC changed from the app's, below |
| `install` | where the build is installed (item `build`); absent until a build is |
| `server` | the page's `host` (`127.0.0.1`) and `port` (item `ui-server`). Another `host` (`0.0.0.0`) puts the page on the network; `AGENTLOOP_HOST` and `serve --host` go before it. `names`: the Host names it may be reached by when it does, each `host` or `host:port`; absent lets in any. `tokenFile`: the path of a file holding the page's token, at least 16 characters; `AGENTLOOP_TOKEN` goes before it, and with neither a new token is printed at each start. The token itself is never a setting (item `serve-lan`, and `docs/install.md`) |
| `claude` | the path of the `claude` to run, for a PC where it is not on `PATH`; absent or `null` finds it on `PATH` (`claude.cmd` on Windows) (item `session`) |
| `codex` | the path of the `codex` to run, in the same way (item `codex-worker`) |
| `updateClis` | `false` stops AgentLoop updating the `claude` and `codex` its sessions run on; absent is `true`. See "Keeping claude and codex up to date" (item `brew-cli-updates`) |
| `overseer` | none now. In settings written earlier, `{"library": ...}` named Overseer's library folder, where `tracker.py` found the template a tracker inherits, and `{"bin": ...}` the `overseer-server` it once served tracker files with. Both are let be and mean nothing: the server a worker names hands out the template too (item `own-server`) |

The "other projects' trackers" a session's prompt names are the other documents in its tracker's
folder on the server, as `tracker.py projects` lists them.

### Keeping claude and codex up to date

AgentLoop looks for a newer version of the program its sessions run on, and installs it (item
`brew-cli-updates`):

- as `agentloop serve` starts, before it starts any loop again, for each program its accounts use;
- as a loop starts and between its items, at most every 6 hours for each program.

What it runs depends on how the program was installed:

| installed by | what runs |
| --- | --- |
| Homebrew, as the cask `claude-code@latest` or `codex` | `brew update`, then `brew upgrade` of that cask alone |
| Homebrew, as the cask `claude-code` | it is replaced by `claude-code@latest`. The first follows Claude Code's stable channel, about a week behind. Settings and logins stay |
| Homebrew, as a formula | `brew update`, then `brew upgrade` of that formula |
| Anthropic's installer (`~/.local/share/claude`) | `claude update` |
| OpenAI's installer (`~/.codex/packages`) | `codex update`, or the image's own script in the container |
| anything else, such as npm or WinGet | nothing: the loop says so once |

An update waits while any loop on this machine has a session on the program, since Homebrew deletes
the version it replaces. Where the loops are never idle together, it comes the next time serve
starts with no loop running, as after a redeploy. One that fails is a line in the output, and the
version there is kept. A `claude` you run yourself in a terminal is not seen, so an upgrade by
Homebrew can happen under it.

To turn it off, set `"updateClis": false`, or `AGENTLOOP_UPDATE_CLIS=0` where agentloop runs. A
Codex pinned with `CODEX_RELEASE` is left alone, and so is a claude where `DISABLE_UPDATES`,
`DISABLE_AUTOUPDATER` or `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` is set.

### Accounts

An account is one sign-in that sessions run on. Which workers use it, and for what, is theirs to say.

| field | what it is | today |
| --- | --- | --- |
| `name` | for the page and the commands; unique among accounts | |
| `engine` | the program its sessions run on: `"claude"`, the default, `"codex"`, or `"opencode"` for OpenCode Go. See "A Codex account" and "An OpenCode Go account" below | |
| `claude` | the Claude config folder (`~/.claude-account2`), or `null` for the default account. Refused on another engine's account | `Account` |
| `codex` | on a Codex account, its `CODEX_HOME` folder (`~/.codex-modeller`), or `null` for `~/.codex`. Refused on another engine's account | |
| `opencode` | on an OpenCode Go account, the Codex folder its sessions run in, or `null` for `~/.codex-opencode`. Refused on another engine's account | |
| `signIn` | absent or `null` for the login in its folder; `{"token": VARIABLE}` for a token made by `claude setup-token`, or `{"apiKey": VARIABLE}` for an API key, billed per use. `VARIABLE` names the environment variable that holds it where agentloop runs. It is never the secret itself. A Codex and an OpenCode Go account take only `apiKey` | |
| `limits` | absent or `null` for none, or the share of each usage window the loops may use: `{"five_hour": 0.8, "seven_day": 0.9, "overage": 0}`. A share is 0 to 1, `null` for none, and the page enters it as %. Any window the program's reports name may be given. `overage`, the extra usage, need not be given: `extraUsage` says whether it is allowed. Settings that still give it `0` load as before. See "An account's limits" below | |
| `extraUsage` | absent or `false` (the default): its sessions use no extra usage, billed past the plan's allowance. `true` lets them, as far as the account allows. See "Extra usage" below | |
| `prices` | on a Codex or an OpenCode Go account, absent or `null` for none, or what each model's tokens cost, in dollars per million: `{"<model>": {"input": 1.0, "cachedInput": 0.1, "output": 8.0}}`, all three given, the model named as Codex names it. Refused on a Claude account, whose sessions say their cost | |

`agentloop accounts add <folder>` adds one (`default` for the default account; `--engine codex` or
`opencode` for the other programs), and `--worker <name>` lets that worker use it. With no worker
yet, the first account added also makes the worker `main`, on that account for every kind of work
(`retry` on Claude only). The page's **Add an account** does the same. `agentloop accounts login
<account>` prints the command that signs one in, `agentloop accounts list` shows every account and
then each worker with its accounts, and `agentloop accounts default <worker>` sets the worker a new
loop starts with.

**An account's limits** (item `h87x`): before each session - and before a triage goes on to its
build, or a session to another item - the loop checks the account's last usage report, which every
loop that runs on it keeps (`workers/<name>/usage.json` in the data folder). Past a window's limit,
it picks another account for the work where the worker has one. Where it has none, it pauses: no
session runs, its state is `paused`, and its row and output say which window, how much is used and
when it resets. A session already running is never ended for it, so one may go a little past. The
pause ends by itself once the window resets, or once going on past it is approved: the page's **Go
on** on the loop's row, or **Go on past the limit** on the account's card
(`POST /api/accounts/<name>/approve-limit`, `{"window": ...}` or `{}` for the first), or
`agentloop approve-limit <account> [window]`. An approval is the account's, kept in
`workers/<name>/approvals.json`, so every loop on it goes on, and lasts until that window resets;
then the limit holds again. A stop or a kill ends a pause. An account's weekly limit takes the place
of the loop setting `stopAtWeeklyUse`, which stopped a loop at a share of the week and is retired: a
settings file or a project's definition that still names it loads, and it is ignored.

**Extra usage** (item `83ys`): once a 5-hour or weekly window runs out, claude goes on into the
account's extra usage by itself, billed past the plan, if the Claude account has it turned on. An
account allows none unless its `extraUsage` is `true`; the page's account **Edit** has it as "allow
paid extra usage", unticked by default. Without it:
- A loop does not use the account while its last report says extra usage is in use, until the window
  resets. **Go on past the limit** is not offered for it, and `approve-limit` and
  `POST .../approve-limit` refuse it: approving the 5-hour or weekly limit lets the loops go on up
  to 100% of that window, never past it.
- A session at work is ended on its first rate report that says it is using extra usage, its
  process tree ended as a kill ends it. What it changed stays in the working tree, and it is
  resumed once the window resets.
- That wait does not ask the account whether usage is back, since each asking would be billed; a
  wait for any other limit stops asking once an asking was answered on extra usage.

**Checking usage now** (item `zxwv`): a paused loop judges by the last report a session gave, and
no session runs while it is paused, so a reset done on the account is not seen until that report's
window resets - a restart reads the same file. **Check usage now**, on a paused loop's row and on the
card of an account past a limit (`POST /api/accounts/<name>/check-usage`), or
`agentloop check-usage <account>`, asks the account once - one short haiku reply, or on Codex and
OpenCode Go no model call at all - and keeps its report as the account's last; the paused loops read
it within seconds and go on if it is past none of its limits. It runs only when asked: if the account
is still on extra usage, that one reply is billed. The command exits 0 when the account is past none
of its limits, 1 otherwise.

The report comes with the call that used extra usage, so that one call may be billed. The only
guarantee that nothing is, is to turn extra usage off in the account's own settings.

`claude: null` means no `CLAUDE_CONFIG_DIR` in the session's environment at all, not one naming
`~/.claude`: given one, `claude` keeps its state inside it and starts as if new (the script's
`Account` handling). An account whose folder is not there has no sign-in, and is passed over where the
worker has another for the work.

**A Codex account** (item `codex-worker`): an account with `engine: "codex"` runs its sessions on
Codex CLI. [codex.md](codex.md) is a guide to setting one up. Add it on the page, choosing Codex, or
with `agentloop accounts add <folder> --engine codex` (`default` for `~/.codex`).
- **Models.** The models a project's `routes` name are Claude's, so none is passed to Codex. A
  choice of `work` names Codex's model; one that does not takes the project's `codexRoutes` route,
  and with none there Codex uses its own default (see "What fills a model or effort left out"). Such
  a session is signed `codex (high)` in the tracker, since Codex does not say which model it ran. The
  page offers the models of Codex's own catalog - Astra 6.3 (`gpt-6.3-astra`), Sol 6.2
  (`gpt-6.2-sol`), Terra 6.1 (`gpt-6.1-terra`) and Luna 6 (`gpt-6-luna`), read from codex-cli
  0.178.0 with `codex debug models --bundled` - but a choice may name any model, another provider's
  too. The run setting `model` does not apply on a Codex account; `agentloop run --model`, given for
  one run, does.
- **Custom providers, open models and MCP servers** need no setting here. They go in the
  `config.toml` of the account's Codex folder, which AgentLoop never writes.
- **Signing in.** Its login is the one in its folder, made by `codex login` with `CODEX_HOME` set to
  it, and asked of `codex login status`. On Linux with neither `DISPLAY` nor `WAYLAND_DISPLAY` set
  the login is `codex login --device-auth`, which needs no browser there. Or `signIn` is
  `{"apiKey": VARIABLE}`: each session then gets the key as `CODEX_API_KEY`, the variable `codex exec`
  reads one from (not `OPENAI_API_KEY`). `codex login status` knows nothing of that key, so such an
  account is told by its variable alone.
- **No shell snapshots.** Codex's feature `shell_snapshot` is off in every session: it writes the whole
  environment, keys included, to a file in the Codex folder, and leaves it there when a session is
  killed. Files it left in `shell_snapshots` are deleted before each session. Commands run in a login
  shell instead, so what they need goes in the login profile (`.zprofile` for zsh, as on macOS;
  `.profile` or `.bash_profile` elsewhere): `.zshrc` and `.bashrc` are not read by themselves.
- **Found:** `~/.codex` is offered to be added when it holds a login and no account is on it.
- Two accounts on one Codex folder are one account, as on one Claude folder.
- **Usage and limits** (item `codex-usage`) are read from the file Codex saves each session in, as
  it runs, and shown, paused at and waited out as a Claude account's. Windows are told by their
  length: 5 hours is `five_hour`, 7 days is `seven_day`, another is named by its own (`days_30`).
  Asking whether a limit has lifted, and **Check usage now**, go to `codex app-server`, which makes
  no model call. If it does not answer, the loop waits for the reset time.
- **Credits** bought for the account are its extra usage: once a window is full, Codex goes on by
  spending them, and an account without `extraUsage` ends the session and waits for the reset.
- **Cost.** Codex says how many tokens a session used, not what they cost. With `prices`, the cost
  is worked out for the model each call ran on. Tokens of a model with no price are shown as
  tokens, and their cost is recorded as 0. On a ChatGPT plan such a cost is what the tokens would
  have come to, not a bill. Agents a session starts are not counted.
- On an API key it has no windows, as a Claude account on one.

What guards its sessions is under "A Codex session's guard".

**An OpenCode Go account** (item `opencode-go`, an experiment): an account with `engine: "opencode"`
runs its sessions on the models of an [OpenCode Go](https://opencode.ai/docs/go/) subscription. The
program is Codex CLI, with Go as its model provider, so what is said above of a Codex account's
sessions, guard, MCP servers and program holds for it. [opencode.md](opencode.md) sets one up. What
differs:
- **Its folder** is a `CODEX_HOME` of its own, `~/.codex-opencode` unless `opencode` names another. It
  needs no login and nothing in it: the provider is in the profile AgentLoop writes before each session.
- **Signing in** is by an API key alone. `signIn` is `{"apiKey": VARIABLE}`, or absent for the key in
  `OPENCODE_API_KEY`; a session gets it as `OPENCODE_API_KEY` either way. Whether the key does is asked
  of Go's usage address, with no model call. The key is the account: two accounts on one variable
  share its usage, whatever their folders.
- **Models** come from the choice of `work`, else the project's `opencodeRoutes`, which works as
  `codexRoutes` does. A choice neither names a model for runs on `glm-5.3`. The page offers the models
  Go lists, asked for at most once a day (`opencode/models.json` in the data folder). AgentLoop
  describes them to Codex in `agentloop-models.json` in the account's folder.
- **Usage and limits** are asked of Go as a session begins, every three minutes while it works, and as it
  ends. Go has three windows: `five_hour`, `seven_day` and `monthly`, each of which `limits` may name.
  An API key here has windows, where a Claude or a Codex account's is billed per use.
- **Extra usage** is the balance of the OpenCode account, when its **Use balance** is on: a session that
  goes on with a window used up is taken to be spending it, and `extraUsage` says whether it may.
- **Cost** is worked out from Go's list prices, or the account's own `prices` over them. It is what the
  tokens would come to, not a bill, and leaves out the higher rates some models have for long
  contexts or at busy hours.

**Claude accounts** (item `accounts`):
- **Found:** `~/.claude` as the default account and every `~/.claude-account*` folder that no
  account is on yet are offered to be added, named `default` or the folder's name less `.claude-`.
  `~/.claude` named by its path is written `null`.
- **Logged in or not** is asked of claude itself: `claude auth status --json`, in the environment a
  session gets. It makes no model call, so it costs no usage, and it reads the keychain on macOS,
  where `.credentials.json` means nothing. It writes into the folder it is given, so it is never
  run on a folder that does not exist. If claude cannot answer, `.credentials.json` is looked at
  instead, except on macOS. The email and organisation it also says are never kept or shown.
- **Logging in** is a person's: the command is `claude auth login` with `CLAUDE_CONFIG_DIR` set to
  the folder (removed for the default account), written for PowerShell on Windows and sh elsewhere.
- **A token or an API key** (item `claude-container`, for a container): the account's `signIn`
  names the variable that holds it. Each session gets it as `CLAUDE_CODE_OAUTH_TOKEN` or
  `ANTHROPIC_API_KEY`, read when the session starts, and the other of the two is removed. An account
  with no `signIn` leaves both as the app was started with them. A variable that is not set keeps the
  account from being used, naming the variable. Its login is asked of `claude auth status` with
  the variable set, and no folder is needed. The secret is never written to the settings, a log,
  the page or a resume command. An account on an API key has no five-hour or weekly limit. Its
  session counts as limited only when a rate report refuses it, never by the words of an error, so
  an API rate limit is a failed session and not a wait. Its usage line says it is billed per use.
- **Logging in inside a container:** `agentloop accounts login <account> --run` runs the login in
  the terminal it is given (`docker exec -it -u <PUID>:<PGID>`). It makes the account's folder first, and
  runs `claude setup-token` for a token account. claude prints an address to open on any machine and
  reads the code back.
- **Two loops on one account** share its usage: two accounts on the same Claude folder are one
  account.
- **The last usage** an account's sessions reported - the stream's `rate_limit_info`, and when - is
  kept in `<data>/workers/<name>/usage.json`, so the page can show it before a loop runs. Nothing
  asks for it outside a session: that would be a model call.

### Workers

A worker is who a loop is to the tracker, and what runs each kind of its work.

| field | what it is | today |
| --- | --- | --- |
| `name` | for the page; unique among workers | |
| `accounts` | the names of the accounts its loops may run sessions on. A loop whose worker has none is refused at its start | `Account` |
| `overseer` | `{"server": "https://...", "keyFile": "~/.overseer/agents.key"}`, or `null`. Its sessions write to the tracker as this key's account, whichever account runs them | `Server`, `KeyFile` |
| `manager` | an Overseer username (lower case letters, digits, `-`, `_`), or absent or `null`: the loops of this worker take the items whose `owner` it is first, before those flagged `first` | |
| `assignedOnly` | absent or `false` (the default): its loops take the items for no one too. `true`: only those for the account its key signs in as. See "Only the assigned items" below | |
| `work` | for each kind of work it takes, what runs it. See "How an item gets its account" below | `$Routes` |

`defaultWorker` is the worker a loop made on the page starts with. A loop on a project whose tracker
is on a server needs a worker with `overseer`; the page offers only those, and a start without one is
refused. The server and key are the worker's, not the machine's, so one machine works trackers on two
servers through two workers, one for each (as in [the example](examples/settings.json)).
`tracker.py` reads the project template a tracker inherits from that same server, so nothing of
Overseer is needed on the machine. A run on another worker than its loop's is `agentloop run <loop>
--worker <name>`.

**Only the assigned items** (item `assigned-only`): the loops of a worker with `assignedOnly: true`
take only the items for the account its key signs in as, by their `for` column or a mention, as
"Items for one bot" above says. The page's worker **Edit** has it as "assigned items only". For them:
- An item for no one is held: `tracker.py next --assigned-only` does not offer it, also when a
  session asks to go on to it (`NEXT:`), `queue --assigned-only` lists it as for `no one`, and
  `claim --assigned-only` refuses one that is for no one by the time it is claimed.
- Quick-add requests and voice messages are left to other loops, since neither is assigned to
  anyone, whatever `transcribe` says. An item assigned to the account with a voice message still
  to be transcribed waits until another loop has done it. A loop set to `transcribeOnly` takes no
  item, and transcribes as before.
- With nothing assigned that is free to take, the loop waits or ends as on an empty queue, and its
  row and output say that this is why.

A loop already running on the worker follows a change at its next start, as with `manager`.

### How an item gets its account

A loop picks the account for each item it takes afresh, from its worker's, by the item's **row** of
`work`, then its **tags**, then the **priority** of the row's choices, then **usage**.

**The row** is the item's kind of work:

| row | on the page | what it is for | model and effort when nothing names them |
| --- | --- | --- | --- |
| `triage` | triage | an item not yet `ready`, flagged `discuss`, or with no complexity | opus, medium |
| `trivial`, `low`, `medium`, `high` | the same | building an item of that complexity | sonnet medium, sonnet high, opus medium, opus high |
| `retry` | after a failed build | a build whose model has had its go at the item | opus, medium |
| `merge` | merge conflicts | a session of its own that settles a merge | opus, medium |
| `voice` | voice messages | the call that cleans up a transcript | sonnet, medium |
| `file` | quick-adds | the call that files a quick-add request | sonnet, medium |

Those models are Claude's; the next part says what other providers get. A worker's `work` has an
entry for each row it takes:

```json
"work": {
  "triage": [{"engine": "claude"}],
  "low": [{"engine": "codex", "model": "gpt-6.2-sol", "effort": "medium"},
          {"accounts": ["claude-a"], "model": "sonnet", "effort": "high", "priority": 2}]
}
```

A row is a list of **choices**; one object alone is a list of one. A row that is absent, `null` or
empty is work the worker does not take. Each choice has:

| field | what it is |
| --- | --- |
| `engine` or `accounts` | who may run it, exactly one of the two: `engine`, any of the worker's accounts on it; or `accounts`, their names, all on one engine, since a model is a provider's. A worker's rows may name only its own accounts |
| `model`, `effort` | each optional. A name the provider takes |
| `priority` | a whole number from 1, 1 when left out. Lower goes first |

**Priority, then usage.** The choices' lowest priority with an account that is not blocked wins,
whatever any later one has left, and the next priority is used only when no account of the one before
it can be. An account in two choices of a row goes by the lower of the two. Among equals, the account
with the most usage left takes the item. An account is **blocked** when it cannot be used now: not
signed in, its program not found, refused by a usage limit or used up, or past a limit of its own
that is not approved. When every account that could take an item is blocked, the loop passes over it
for the next, and once only such items are left it waits, even with `autoStart` off, until one of
those accounts is free. A loop with only one account it can use waits on that one, with its usage
figures and **Go on**.

The score among equals, from each account's last usage report:
- **Weekly:** the weekly share left (to the account's own `seven_day` limit, if it has one) per
  share of the week left before it resets - an account that resets tomorrow with much left is used
  first - capped at 3.
- **5-hour:** each loop of this machine at work on the account is taken to use 15% of the window;
  what is left after them below 30% lowers the score in proportion.
- **Spreading:** the score is divided by 1 + 0.35 for each loop at work on the account, and the
  account the loop had for its last item counts 90%, so that two about equal take turns. A large
  imbalance still wins: 80% of the week left with two loops at work beats 40% left and idle.
- **Another loop on this tracker:** an account another loop of this machine works the same tracker
  with is left out, unless that leaves none of its priority.
- An account that has never reported is taken as half used.

Every loop of the machine says which account it is on, its tracker and whether it is at work in
`<data>/workers/auto.json`, under `auto.lock` beside it; a loop whose run lock is not held is gone,
and not counted. Only this machine's loops are seen there: another machine's use of a shared account
shows only in its usage reports. Each pick is said in the loop's output with every account's figures,
and the page's row shows `→ <account>` under the worker while it runs.

**When the account is chosen again.** A pick is made before each item begun afresh, and again after a
wait for work. A triage going on to its build and an item a session goes on to (`NEXT:`) stay on the
session's account, and happen only where it is among the first for them; a session that settles a
merge stays on its account too, and a cut-off session, or one kept for its parts, goes back to the
account it ran on when it can.

- **`retry`** is used for a build whose model has had its go, unless the row gives that same model,
  is absent, or none of its accounts is free or allowed by the tags: then the level's own row is.
- **A merge** with no session to resume uses `merge`, or else the first of `high`, `medium`,
  `triage`, `low` and `trivial` that the worker has.
- **`voice` and `file`** go by their rows. Without the row, or for a loop with `assignedOnly`, that
  work is left to other loops. With several accounts and none of the row's free, it is left for a
  later look rather than holding up the items.
- **An item in a row nobody takes** is left, and the loop's row and output say how many there are.

**A loop's rows.** A loop's `settings` may have `work`, whose rows replace the worker's whole:

```json
"settings": {"work": {"low": [{"engine": "claude", "model": "sonnet"}], "high": null}}
```

Here `low` runs as said, `high` is not taken by this loop, and every other row is the worker's. The
page's loop **Edit** has each row "as the worker's", "set here" or "not taken". A copy of a loop
merges its original's rows with its own, row by row. A loop may name any account of the machine; one
that is not its worker's is passed over, as a copy may be on another worker. `work` is refused in
`defaults` and in a project's definition, which cannot know the accounts.

**What fills a model or effort left out**, in order:

1. The project's table for the choice's engine, in its definition's `settings`: `routes` on Claude,
   `codexRoutes` or `opencodeRoutes` on the others. The row `merge` reads its `unassigned` route.
   `retry` reads the project's `escalation` on Claude, and has nothing of its own on the others.
2. For an effort on Codex and OpenCode Go, the effort of the project's `routes`; `retry` takes
   `high`'s.
3. The app's defaults: on Claude, the table above. On the others, the same effort, `retry` taking
   `high`'s; the model is none on Codex, its own default, and `glm-5.3` on OpenCode Go.

That is all a project's `routes`, `codexRoutes`, `opencodeRoutes` and `escalation` do now. A route is
`{"model": "opus", "effort": "medium"}`, both given, for `routes` and `escalation`; in `codexRoutes`
and `opencodeRoutes` either may be left out. The keys of `routes` are `triage`, `trivial`, `low`,
`medium`, `high`, `unassigned`, `voice` and `file`. A project's `trial` is passed over.

**Advice.**
- Keep `triage` on the provider that builds most `medium` and `high` items, since a build on another
  account reads the code again.
- To keep a reserve on an account, set its `limits`: the next priority takes over there.
- One account alone at priority 1 draws every loop to it.

### Which items an account may take, by their tags

The run setting `accountTags` (item `account-tag-rules`) says, for one loop, which of its tracker's
items each account may take. Tags are each project's own, so only a loop's `settings` may have it;
the page's **Edit** offers the tags of the loop's tracker, and a copy of a loop follows its
original's rules but for the accounts it has its own for (`{}` clears one).

```json
"settings": {"accountTags": {"claude-a": {"exclude": ["ui"]}, "claude-b": {"require": ["ui", "core"]}}}
```

- **`require`**: the item must have every one of these tags. An item with no tags has none of them.
- **`exclude`**: the item must have none of these.
- An account it does not name takes any item. An account or a tag that is not there is kept, and does
  nothing until it is: but no item has a required tag that the tracker has not.

The rules narrow the accounts of an item's row, before priority and usage. Items no account of the
worker may take are left, and the loop waits or ends as on an empty queue; its row and output say how
many there are.

The rules are for taking an item. A triage goes on to its own build on the account it has, whatever
tags it gave the item; so does a session cut off and taken up again. An item a session asks to go on
to (`NEXT:`) must be one its account may take. Items at `testing` are finished, voice messages
transcribed and quick-add requests filed whatever the rules are. A loop already running follows a
change at its next look.

### Loops

| field | what it is | today |
| --- | --- | --- |
| `name` | unique on this machine; the page's name for it | |
| `tracker` | the tracker's name on the server, e.g. `alice/projects/x.os`, whose definition the loop reads; the project is `x` | the script's `$Project` |
| `overseer` | absent for the worker's, or `{"server": address, "keyFile": path}`: the server and key file this loop reaches its tracker with in place of its worker's - a tracker on another server. A copy takes the loop's | |
| `worker` | a worker's name | |
| `repos` | a map from each repository the definition names, the tracker's included, to a folder on this PC | `Repos` |
| `places` | a map from each place the definition names to a folder on this PC; never checked with git, never committed | |
| `settings` | this loop's overrides of the run settings | the script's parameters |
| `like` | absent, or another loop's name: this loop is a copy of it | |

Each path in `repos` is a folder inside a git repository; the repository is its top
(`git rev-parse --show-toplevel`, as `Get-RepoTop` does), and that is what is committed. So
`orchard-docs` may be placed at `.../Orchard-Docs/shared`, and `path` is relative to it.
Two names that resolve to one repository are one repository. A name the definition uses and the loop
does not place, or a folder in no repository, is an error on start, and the page asks for it.

**A copy of a loop** (`like`) is how a second loop on a project is written without repeating the
first. It takes the other loop's `tracker`, `overseer`, `worker`, `places` and `settings`, and each repository
it does not place itself, so it is usually three keys:

```json
{"name": "agentloop-2", "like": "agentloop", "repos": {"agentloop": "~/src/AgentLoop-2"}}
```

- It may set `worker` too, to write to the tracker as someone else or to run on other accounts. Two
  loops on one worker already share its accounts, and each picks for itself. Its `settings` are laid
  over the other loop's, as any layer is, so its `work` replaces the original's row by row; its
  `places` replace the other's one by one, as its `repos` do. A `tracker` other than the other
  loop's is refused.
- The loop it names may not be a copy itself: one level only, so there is no chain and no cycle.
- A change to the original reaches its copies, and the file keeps only what a copy gives itself.
- A loop that has copies cannot be deleted or renamed; the refusal names them.

On the page, each loop's **Copy** opens a new loop with `like` set, asking for its name and the
folders of its repositories; the other fields show what is copied, greyed, and can be set here. A
repository the definition gives an address is offered a folder of the copy's own, `<repo>-<name>`
under the folder of clones (above), and **Save** clones it there. Another folder can be given, with
**Clone here** beside it; one left empty is the original's, which only suits a loop with
`transcribeOnly`. A loop's **Edit** has **Clone here** too, so that a copy made in the original's
folder can be moved to a clone of its own; there, **Save** clones nothing.

Turning **Auto** on for a loop also starts its copies that take `autoStart` from it and whose last
run ended on an empty queue, unless they share a repository with a loop that runs.

**Their order and groups on the page** are `loopTree`, which the page's **Arrange** writes (item
`loop-tree`): a list whose entries are a loop's name or a group, `{"name": ..., "loops": [...]}`,
whose own list may hold groups too, to any depth.

```json
"loopTree": [{"name": "Games", "loops": ["orchard", {"name": "Old", "loops": ["quill-2"]}]}, "quill"]
```

- Two groups side by side may not have one name. A name no loop has, or one there already, is passed over.
- A loop the tree does not name is gathered with the others of its tracker (item `loop-auto-group`).
  When those the tree does name are all in one group, it is shown there, after them: a new copy joins
  its original. Otherwise it is shown after the tree, in the order of `loops`, two or more of one
  tracker under a heading with the tracker's name. None of this is written here until a move on the
  page places it; a move also writes any other loop that would otherwise change its place.
- It arranges the rows only: `loops` keeps its order, which `serve` and the commands go by. Which
  groups are closed is each browser's own, and not kept here.

**Several loops on one project** run at once, each in its own clones, and claims keep them from
taking the same item (item `tracker-claim`). The tracker's page frames a claimed item in green,
with the name of the agent at work - its model and effort - over it. Starting one beside a loop of the project that commits
in a repository it does (their placed tops overlap) is refused, with the other loop named: each
commits in its own.

A loop that cannot start for that reason, or because the script works the project, reads `busy`
on the page, saying which. `attempts.jsonl` is the project's, appended by each of its loops under a
lock, and repeats are counted over all of them: the item is the same.

## Run settings

One set of keys, wherever they are written:

| key | default | the script's |
| --- | --- | --- |
| `work` | none: a loop's rows over its worker's `work`, each replacing the worker's whole row; `null` for one this loop does not take. Only in a loop's settings. See "How an item gets its account" | `$Routes`, `$Escalation` and `$Trial` |
| `accountTags` | `{}`: for each account, by its name, the tags an item must have, all of them, and must not have, any of them, for the account to take it in this loop. Merged per account. Only in a loop's settings. See "Which items an account may take, by their tags" | not the script's |
| `buildAfterTriage` | `["medium", "high"]` | `$BuildAfterTriage` |
| `buildInTriageUpTo` | `2` | `$BuildInTriageUpTo` |
| `askEveryMinutes` | `30` | `-AskEveryMinutes` |
| `chainUpTo` | `3` | `-ChainUpTo` |
| `repeatUpTo` | `2` | `-RepeatUpTo` |
| `chainContextUpTo` | `120000` | `-ChainContextUpTo` |
| `model` | none: every session as its choice says. A model's name runs every Claude session on it, at that model's default effort | `-Model` |
| `push` | `false` | none: the script never pushes |
| `pushTries` | `3` | none |
| `autoStart` | `false` | none: the script ends on an empty queue |
| `autoStartMinutes` | `10` | none |
| `acceptDefinition` | `"auto"`; or `"ask"`. Not in a project's settings | none: see "When the definition changes" |
| `setup` | `"auto"`; or `"off"`. Not in a project's settings | none: see "Its setup script" |
| `leftSessions` | `3` | none: see "Files left uncommitted" |
| `leftHours` | `24` | none |
| `resumeUpTo` | `2`; `0` never takes a cut-off session up | none: see "A session cut off" |
| `minFreeGB` | `10` | none |
| `scratchDir` | `null` | none |
| `transcribe` | `{"engine": "off"}`; or `"whisper"` or `"openai"`, with that engine's own keys | none: see [voice.md](voice.md) |
| `transcribeOnly` | `false`; `true` only transcribes, never taking an item into work. Needs `transcribe` on. Not in a project's settings | none: see [voice.md](voice.md) |

The rows `voice` and `file` of `work` are not sessions: each is a one-turn call, the first cleaning
up a voice message's transcript and the second working out the item a quick-add request is (see
[voice.md](voice.md)).

`buildAfterTriage` and `buildInTriageUpTo` say which items a triage may go straight on to build, in
the same session. It does so only where the session's account is in the first priority of the item's
row that has an account free, and only as far as a session can keep to that choice: on the same model
it runs at the higher effort of the two, and an item for a higher Claude model - or for any other
model of another provider - is left to a new session. A session is never moved to a lower model or
effort for such a build, and never to another account. An item at `ready` that a session asks to go
on to (`NEXT:`) is treated the same way. Current Claude models keep their cache when the effort
changes; older ones (before Opus 5.5, Sonnet 5.5, Haiku 5.5 and Fable 5.1) read the conversation
again at its full price.

A model that has had its go at building an item, and left it to be built, is followed by the row
`retry`. A build that splits its item into parts instead is recorded as a session of kind `split`,
which is no such go (item split-parts): once the parts are done, the item is built on its level's row.

A run has no limit on how many items it works, and items flagged `asked` never stop it, however
many there are (item no-limits): it goes on until nothing on its tracker can be worked, or a stop,
a kill, a failed session or an item left at the same stage `repeatUpTo` times ends it; an account's
limits pause it. The script's `-MaxIterations`, its `-StopAtWeeklyUse` and its limit of ten asked
items have no setting here: an account's weekly limit stands for `-StopAtWeeklyUse`. A `maxIterations`
or `stopAtWeeklyUse` still written in a settings file or a project's definition is accepted and
ignored.

### Files left uncommitted

Before each session the loop notes what is already changed in its repositories - the owner's work
in progress - and after it commits only what the session changed besides. A file changed before
the session and again by it holds the owner's work and the session's together, and is left out of
the commit, as the script leaves it (item leftfiles). It is not only said in the output: the loop
keeps a count of such files in `left.json` in its folder, names them in its row on the page and in
a comment on the session's item, and once one has been left `leftSessions` sessions in a row - each
session counts while the file is still changed, whether it touched it or not - or for `leftHours`
hours, the loop takes no item, `held`, until it is committed or stashed; it looks again every few
seconds, and goes on by itself. A file changed before a session and not touched by it is said once
a run in the output, and holds nothing up. Only the session's own hunks of such a file are never
committed: they were written against code that is in no commit, and a commit of them alone may not
build.

The loop's own file is the exception: the Brewfile at the top of the first repository is committed
with a session whenever it is changed, changed before the session or not, and never counts as left
(item ryvw). Sessions only add lines to it, and are told the loop commits it; one whose commit never
ran - cut off and given up, or a merge session that changed the clone - would otherwise keep every
later session's tools out of their commits, and hold the loop.

### A commit a hook refuses

A repository's commit hook - a linter's, a formatter's - may refuse the session's commit (item
commit-refused). One that changed the files itself, as a formatter does, is run again on what it
left. Otherwise the session that made the changes is resumed with what the hook printed, and a prompt
of its own, to put it right; the loop then commits again, under the message the session gave first.
It is asked twice at most. A session that cannot - the hook is broken, or complains of files that
are yours - ends with `UNFIXED: <why>`, and the loop stops with the changes uncommitted, as it does
when the commit is refused still, the hook's output shown. Each go has a line in `attempts.jsonl`, of
kind `commit`, to `fixed` or `unfixed: <why>`. A replay's repair is not covered: refused, its commits
are set aside.

Any other failure is not the session's to mend, and stops the loop with git's reason. An index
another git program holds (`index.lock`) is waited for first, ten seconds. A repository with no name
and email to commit with is said as the loop starts, before a session's work is spent.

### A session cut off

A session can end before the loop commits its work: the machine loses power, the container stops,
the process is killed, or the session fails or stops the loop. Its changes would then be in the
tree as the next session began, and look like the owner's (item smart-resume). So the loop keeps
`interrupted.json` in its folder from just before each session runs until its commit, naming the
session, its item, the kind of work, its route, and what was changed before it. A run that finds
one as it starts takes that session up before anything else - before files left too long hold it,
before items at `testing` are finished, before a pick:

- when Claude or Codex saved the session, and the account it ran on may be used, it is carried on
  there under its own id, on its own route, told it was cut off and which files it had changed, to finish its work and say COMMIT as any session does -
  and where the app's tools are now, as the system prompt it keeps names those of the build it
  began on, which after an update may refuse the tracker;
- when it did not, or that account may not be used now, a new session takes the item up as the queue
  would plan it, on an account picked as for any item, told the same of its files - but only if the queue could offer the item now; one held for a person is not taken.

Either way its commit is reckoned from what was changed before the cut-off session, so everything
it made or changed is committed with the rest, and a file that was the owner's before it is still
left. The cut-off session gets a line `interrupted` in attempts.jsonl; what it used before it was
cut off is not known, and is in no work record.

### A session whose item waits on its parts

A session may split its item into parts and leave it at `ready` or `planning`, waiting on them. Such a
session is kept, its transcript and its scratch folder both, and carried on once the parts are done
and the queue gives the same loop the item again, in this run or a later one (item split-resume). It
is told that others have worked since, and to read the item, its parts and the files again; then it
triages or builds, as the item's stage says. The loop keeps which sessions these are in
`kept-sessions.json` in its folder.

Nothing is held for it. Another loop may take the item first, with a new session, and no account is
waited for. The loop itself begins a new session, and its output says why, when:

- the account the session ran on is not free, is not one of the worker's any more, is on another
  engine now, or may not take the item by its tags or by the item's row;
- the item is now for a higher model than the session's, or for any other model of another provider
  (a higher effort is only raised, as for a triage's build);
- its context is over `chainContextUpTo`: after a long wait it is read again at its full price;
- its transcript is gone, or it is older than 14 days;
- another session has worked on the item meanwhile.

The kept session is cleared once it was carried on and finished, a new one took its place, the item
was closed or worked by others, or it is older than 14 days. One that is cut off after it was carried
on is a session cut off like any other.

### An item stays its loop's

An item belongs to the loop that claimed it until its work is upstream, whatever becomes of the
session (item held-items). A loop that is killed, crashes, fails or is stopped by its agent keeps
the item claimed: no other loop takes it, and the loop's next start goes on with it before any
other. With a project template that has the marks, the tracker shows it halted, with the loop's name
and since when; a loop whose process died without a word is marked by `serve`, within a minute, or
by its next start. Nothing lets go of it after a time: it waits for that start, or for you.

A next start carries the session on under the account it ran on, which alone holds the
conversation. If that account may not be used then, or is not free, a new session is begun on
another, told which changes in the tree are the earlier one's, the last things that one said, and
where its log is. A tracker that cannot be reached is waited for, and no other item is begun
meanwhile.

Where the loop does not go on with an item, its unfinished changes are put on a branch of the
clone, `agentloop/unfinished/<handle>`, which is not pushed, and the clone is left clean for the
next item. Files that held your own uncommitted work stay in the tree as well. That happens:

- when you **hand the item over**: beside Start, or `agentloop hand-over <loop>`. The item is free,
  and whichever loop on this machine takes it next - in whichever clone - is given the changes in
  its working tree and told what they are, or, where they no longer apply, where to look at them;
- when you **discard the work**: beside Start, or `agentloop hand-over <loop> --discard`. The item is
  free and begun again without it. The branch stays;
- when you free the item in the tracker, by its button: handed over at the loop's next start;
- when the item was closed, or another loop has it: said in the output and, if it is open, on it;
- when it has been taken up `resumeUpTo` times and never came to its commit: the item is flagged
  `asked` with a question for you, and the loop goes on with other items. A session you killed does
  not count;
- when a new session is needed and the item is held for a person or waits for another item.

What is handed over is kept in `unfinished.json`, beside the project's logs, until a build of the
item is committed. Loops on other machines do not see it: they begin from the item alone. The
branches are yours to delete, `git branch -D`.

### An account to be signed in to again

A session that is stopped because its account's login is over - expired, revoked, or not to be
renewed - holds every loop on that account (item signed-out). The loop is `held`, its row gives the
command that signs in, and it goes on by itself once the login is written anew. A loop whose worker
has another account free for the work goes on with that one instead. The item in hand stays the loop's, and the session
does not count toward `resumeUpTo`. Where no file says that you have signed in - a token or key from
a variable, a login in macOS's keychain - the account is tried again after an hour, or when you
start a loop on it.

A Codex session is ended at the first clear sign of it, as Codex itself goes on asking for a minute;
and a line Codex repeats on stderr is printed once, with how many times it was said.

On Windows, a `codex login` run as administrator writes an `auth.json` that belongs to
Administrators. It works until it expires, some days later, and then cannot be renewed. The loop's
row and the account's card warn of it beforehand. The command they give signs out first: run it in a
terminal that is not run as administrator.

### Room on the drives

No item is begun, and no session taken up, while a drive the loop writes to - its own folder, the
scratch folders, the repositories, the system's temporary folder - has less than `minFreeGB` free, or
less than a tenth of the drive where that is less (item held-items). The loop is `held` meanwhile,
says so on the page, and goes on by itself. A session that fails because a drive filled up under it is taken up again once
there is room, and a status that could not be written ends nothing.

What a session started and left running - a test, a game, a server - is ended with everything it
started once the loop is done with the session, however it ended, and again as the loop starts, for
what a crash left (item 9g45); the loop's output names each. It is known by the session's
`AGENT_SCRATCH`, which a session's commands inherit. A process started without that variable is
left alone. On Windows it is known by the job object the session runs in instead (item
left-over-processes), and ends with a loop that crashes, at once. So a loop or `agentloop serve`
started by hand from inside a session ends with that session there; on macOS and Linux it goes on.

Sessions keep what is only theirs - films, builds, notes - in a scratch folder, cleared once the
item is committed; one whose session never came to that is cleared after 14 days. `scratchDir` puts
them on another drive. Tests and builds that write to the system's temporary folder are not moved by it.

A person may ask for a new session although the first was saved (item start-afresh): on the page,
**Kill now, new session next time** beside Stop, or **Start a new session** beside Start once the
loop is not running; in a terminal `agentloop kill <loop> --fresh` or `agentloop start <loop>
--fresh`. It is kept as `fresh` in `interrupted.json` until that session begins, and **Continue
the session** beside Start takes it back. Only the conversation is dropped: the new session goes on
the same item, is told which uncommitted files are the earlier one's, and may keep or redo them.
It is planned and its account picked as for any item, and `resumeUpTo` does not count against
it. An item held for a person is still not taken, and its
changes are put on a branch.

An item is finished by the loop once it reaches `testing` (items trusted-item, autoaccept), unless
a person is to check it first: it is flagged `review` - a flag a person sets, in the project
template from version 3 - or `manual` or `asked`, which are a person's already. It is finished
once the session that moved it there has its work record written, so the record goes to History
with it, and its commit pushed (item finish-after-push), and before each pick for one that came to `testing` otherwise - moved there by
hand, or a parent moved on from `parts`. It has no setting: the flag is the choice, item by item.
On a tracker whose template is from before `review` (version 2, whose flags have `trusted` in its
place) the loop keeps the rule of then, finishing only an item flagged `trusted`, so that no
tracker loses its way to keep an item for a person before its template is upgraded. The script
finishes nothing.

With `autoStart` on (item auto-start, the Auto button in the loop's row), a loop that finds nothing
to work does not end: it stays alive, `idle`, and asks the tracker what comes next every
`autoStartMinutes`, which spends no session. It also listens for changes to its tracker on the
server's watch stream (`/v1/watch`, item instant-auto), and asks again once the tracker has changed
and then been still for ten seconds - so a new item, or an answer to a question, is taken up within
seconds, and a burst of edits is one look. The set times stay as the fallback: for a server without
the stream or a stream that dropped (it is opened again after a pause that grows), and for an item
freed by one closed in another project's tracker, which this tracker's stream does not tell of. The
page's row says `on any change` while the stream is heard. It holds its run lock and the script's
mutex while it waits, as a running loop does. An item that comes up begins a new run, its
repeats counted afresh. A stop or a kill ends the wait at once, and so does turning the setting off,
which a running loop reads from this file; everything else that ends a loop still ends it.

**Rules** (items tracker-rules, flagged-workflow-rules). A project's Rules tab holds rules, each an item to be made again and
again: a rule is spawned by its button in the page, or, with its "every" above 0, by a loop once its
next date has passed, or by a loop once it is marked as needed and no item is being worked. A loop
looks for such rules each time it looks for an item to take - between
items, and while idle every `autoStartMinutes` and as the tracker changes - and spawns them before it
picks, which costs no session. So:

- A rule is spawned only while some loop of the project runs. Any of them does it, one on a worker
  with `assignedOnly` and one with `transcribeOnly` too. A loop in a session, or waiting out a usage
  limit, does it when it next looks.
- Of two loops looking at once, one spawns the rule: the server refuses the other.
- A rule is marked as needed by the bell on its row, or by an agent with `tracker.py require <rule>
  --note <why>`. However many ask, it is spawned once, its item carrying every note, and the mark
  comes off. Say in the project's description when each rule is to be required, such as "the full
  test suite is run through the rule `full-tests`: require it when a change needs it", and write what
  the run is to do as the rule's first comment: a rule without one cannot be required by an agent.
- A needed rule waits until no loop, on any machine, is working an item of the tracker. An item whose
  loop was stopped or cut off does not hold it back. Loops do not stop taking items to make room, so
  with several busy loops it may wait until the queue is nearly empty. A rule due by its date does
  not wait, and its spawn answers the mark too.
- A rule missed while no loop ran is spawned once, not once for each interval missed, and the next
  interval counts from then.
- It is spawned whether or not the item it made last is still open.
- A rule that cannot be spawned is said in the loop's output, and left until the loop's next run.
- A rule whose first comment is a recording still marked for transcription is transcribed again in
  each item it makes, as nothing transcribes the rule itself. Write it out to avoid that.

- The item a rule makes starts at `filed`, so it is triaged first.

A template from before the tab has no rules, and nothing is done.

**When serve starts** (item autoloops-start), on every system, it first starts again the loops
nobody ended. A loop's process outlives `serve`, so a loop still running is left as it is; what
comes back is:

- a loop cut off mid-run - its process ended under it by a restart of the machine, a container
  stopped or a crash, while it was working, waiting out a limit or idle - whether or not
  `autoStart` is on;
- a loop with `autoStart` on whose last run ended on an empty queue, `autoStart` having been off
  then;
- a loop with `autoStart` on that ended to move to a newer build, and was not started on it.

A loop a person stopped or killed, or ended by turning `autoStart` off, stays stopped; so does one
that stopped on an error for you to look at, and one never started. Each run says how it ended in
its `status.json` (`endedBy`: `stop`, `kill`, `autoOff`, `empty`, `update`, `error` or `done`). The loop's row
on the page says when and why it was started again, or why it could not be - kept until you start
it yourself - and the page says which loops are waiting to come back while any are.
**Stop everything** on the page and `agentloop quit` stop every loop at once, `quit` with no `serve`
running too (item stop-everything). The time it was asked is kept in `<data>/stop-all.json`: a loop whose run began before it
is not started again by `serve`, nor on a newer build it was moving to, until a person starts it.
A `serve` running ends itself once the loops have, unless told to stay.

`agentloop serve --no-restart-loops` starts none of them. Without `serve` started at login, the
loops come back the first time you start it after a restart.

**After an update** (item autoloops-update), a loop is started on the newest build, whichever app
starts it - the page, `agentloop start`, or `serve` begun before the build: for a build
(`agentloop build`), the version `current` names at that moment. A loop already running keeps the
version it started with until it moves: one started by the page or `agentloop start` with
`autoStart` on moves to a newer build between items - never in a session, the item at work
finished and committed first - and within a minute while it waits for work. It says so, ends with
`endedBy` `update`, and hands its start to the new build (`agentloop start <loop> --after <pid>`,
which waits for the old run to end, its output in `handover.log` beside the loop's); the row says
`started again: moved to build <id>`. A newer build is a new `current` for a build, and a new
version installed over the package for one installed with pip, pipx or uv; a loop run from a clone
never moves. A loop run in a terminal with `agentloop run` is only told, once. A handover that
fails leaves the loop for `serve` to start again as it starts.

With `push` on (item git-sync), loops on several machines work one branch. Before each session the
loop fetches each clone's upstream and fast-forwards a clone that is only behind it. A clone that has
commits of its own the upstream has not - left by a loop that was stopped before its push, or made by
you - has them pushed there and then, replayed onto the upstream first if it has moved on (item
merge-conflicts). After the session's commit it fetches again, replays the clone's commits onto the
upstream if it has moved on, and pushes `HEAD` to the upstream's branch, never with `--force`. A
clone with no upstream, or on a detached HEAD, is neither pulled nor pushed. The push sends every
commit the clone has that the upstream has not, your own included.

An item is done with only once its commit is upstream, or set aside (below) (item
unpushed-finished). Until then it stays claimed, so that no loop finishes it and the items after it
wait: a loop that took one of those up would pull a clone without the work it builds on. The loop
takes no other item meanwhile:

- **What may pass by itself** - the remote out of reach, or a branch that moves on before every push -
  is tried again, after 1, 2, 5 and then every 10 minutes. The page says what the loop waits for. A
  stop ends the wait, and the next start of the loop pushes the commit before anything else.
- **Uncommitted changes in files the upstream has changed too** stop the loop, before the item is
  begun as after it, with the files named: commit them, or put them away with `git stash -u`, and
  start it again. Changes that are the same as the upstream's - files copied from another clone
  before that one pushed them - are no obstacle, and are taken from the upstream. While another
  project's loop has an item in hand in the same clone, they are waited for.
- **A push the remote will not take** - a protected branch, say - and a fault of git's stop the loop,
  saying which.

A push refused because another loop pushed first is fetched, replayed and tried again, `pushTries`
times in all before the wait above. The loops of one machine that push to the same branch take turns:
one whose push came too late keeps the turn while it replays and checks its commits again, and the
others wait for it before they push, for an hour at most.

The replay runs in a worktree of its own, `logs/<project>/loops/<loop>/sync/<repository>`, never in
the clone's working tree, which may hold your uncommitted work; the clone is then moved to its
result with `git reset --keep`. A replay that conflicts resumes the session that made the commit,
with a prompt of its own; before a session, one is run for it, on the row `merge`. It resolves
the files in that worktree and ends with `MERGED: <how>`, or leaves them and ends with `UNMERGED:
<why>`. Unresolved - or with conflict markers left, or anything changed in the clone itself - the
replay is aborted, and the commits are set aside.

A replay without a conflict can still be broken: one side adds a call of a function, the other gives
it an argument more. When both sides changed a file in common, the session checks the result in the
replay's worktree before it is pushed, and repairs what the combination broke (item
clean-replay-unchecked). The loop commits the repair on top, changes to tracked files only.
`UNMERGED: <why>` has the commits set aside, as for a conflict. A check that fails on the upstream
alone does not hold the commits back: the session files it as an item. Its line in `attempts.jsonl`
is of kind `merge`, to `checked` or `unchecked: <why>`. A replay with no file in common is pushed
unchecked. A commit made in the clone while a replay is worked on is kept: the clone is replayed
again with it.

Commits a session could not settle are set aside, and the loop goes on (item
triage-before-dirty-tree-repair). The clone's commits go to a branch, `agentloop/unpushed-<commit>`,
which is pushed; the tracker is asked what to do with it - finish it, discard it, or leave it to
you - and the clone is moved to the upstream. The question is asked on the session's item, or before
a session on the item the commits are of when that is open; otherwise on a new item,
`unpushed-<commit>`, that the item in hand names in a comment. The commits of the very item about to
start hold it: the loop takes the next. The branch is never deleted. Commits you made by hand in the
loop's clone are moved with the others.

Nothing is set aside while an item the commits are of is claimed by another loop: before a session
it then starts from what the clone has, and after one the loop stops with the commits left local. It
stops too when the question cannot be written.

### HTTPS or SSH

GitHub serves each repository at `https://github.com/<owner>/<repo>.git` and at
`git@github.com:<owner>/<repo>.git`, and a definition names one of them (item git-protocol). The
app asks which of the two this machine signs in with, afresh each time it needs to:

| Form | Signs in when |
|---|---|
| HTTPS | git holds a credential for github.com (`git credential fill`, never asking): `GIT_TOKEN` in the container, a credential manager or `.git-credentials` elsewhere |
| SSH | `ssh -T git@github.com` greets a user. Its first contact adds GitHub's host key to `known_hosts` |

- **Cloning** (**Clone here**, `agentloop add --clone`): the address is cloned in its other form
  when this machine signs in with that one and not with the one given.
- **A fetch or push that fails**, pulling before a session or pushing after it: the remote's
  address (and its `pushurl`, if it has one) is switched to the other form the same way, said in
  the log, and the fetch or push is tried once more. A public repository fetches over HTTPS with no
  credential and then fails to push, which this covers.

An address whose own form signs in, or whose other form does not either, is kept. One with a user
name or password in it, and any host but github.com, are never changed.

Nothing in the app keeps a push from rewriting the remote's history but its never using `--force`;
a ruleset on the branch that blocks force pushes and deletions, with no bypass, makes sure of it.

Read in this order, each layer overriding the one before:

1. the app's defaults (the script's values, in the package);
2. the machine's `defaults`;
3. the project's `settings`, from its definition;
4. the loop's `settings`.

The project's choice beats a machine-wide default, and a loop's own beats both. A loop's `work`
merges per row and its `accountTags` per account, as the script merges `$Routes` (a layer that names
`low` replaces `low` only), and so do the route tables a project gives; every other key replaces. An
unknown key is an error, so a misspelling does not pass silently. `loop-settings.json`
(permissions and the guard hook) is not a setting: it stays the app's, and is written for each
session with this machine's paths (item `tools`).

## Moving from format 1

A `settings.json` with `"format": 1` is read and run as before: it is converted in memory, and the
file is left as it is. **The first save writes format 2**, after copying the old file to
`settings.format1.json` beside it, never over one already there. A save is anything that writes the
settings: a change on the page, `agentloop accounts add` or `default`, `agentloop add`, or
`agentloop build` recording a new `install` path. The page says so until then. **Older builds cannot
read format 2**, so have every loop on the machine on the new build, or stopped, before the first
save; a loop with **Auto** on moves to a newer build by itself.

What becomes what:

| format 1 | format 2 |
| --- | --- |
| a worker | an account and a worker, both of its name, the worker with that one account. Two workers on one folder stay two accounts, which share their usage |
| its `engine`, folder, `signIn`, `limits`, `extraUsage`, `prices` | the account's |
| its `routes`, and the machine's `defaults` for `routes`, `codexRoutes`, `opencodeRoutes` and `escalation` | the model and effort of each row's choice, where they name one; `retry` is written on Claude only |
| its `levels` | the rows of the levels it does not take are left out; `unassigned` is `triage` |
| a loop's `routes`, `codexRoutes`, `opencodeRoutes`, `escalation` | the loop's `work` rows |
| `workerTags` | `accountTags`, name for name |
| a loop on the worker `auto` | a worker `auto` (or `auto-<loop>` where another's differs), with the accounts its `autoWorkers` allowed, the server, `manager` and `assignedOnly` of the worker it reached its tracker as, and a choice for each account in every row, all at priority 1; forced ones at 1 and the rest at 2 |
| `autoWorkers`, `trial` | gone |

An item with a complexity that is still to be planned - not yet `ready` - is now `triage`, where it
went by its level before. A loop whose project
names a model in its own table, where the loop's `codexRoutes` named only an effort, now runs the
project's model.

## Where things live

Found with `pathlib` and the environment; no dependency.

| | Windows | macOS | Linux |
| --- | --- | --- | --- |
| **config** (`settings.json`, `keys/`) | `%APPDATA%\agentloop` | `~/Library/Application Support/agentloop` | `$XDG_CONFIG_HOME/agentloop`, default `~/.config/agentloop` |
| **data** (logs, state) | `%LOCALAPPDATA%\agentloop` | `~/Library/Application Support/agentloop` | `$XDG_STATE_HOME/agentloop`, default `~/.local/state/agentloop` |

The data folder is large and is not for roaming, hence `%LOCALAPPDATA%`. `AGENTLOOP_HOME`, when
set, puts both in that one folder (`config/` and `data/` inside it); tests and a trial copy use it.
Only Windows has been tried; the macOS and Linux paths follow those systems' conventions and are
tried by item `other-os`.

### Logs, records and loop state

They stay on this machine: they hold transcripts of the owner's code.

```
<data>/logs/<project>/
    attempts.jsonl          per project: Test-Tried and repeat detection are per item
    attempts.lock           taken by each loop of the project to append to it
    <session logs>          one JSON-lines file per session, as the script's logs\<project>
    loops/<loop>/
        running.json        the session at work, for kill to end and name
        stop                made by stop; the loop ends once the item at work is done
        kill                made by kill; the loop ends at once
        system.md           AUTOTASK.md and the definition's description, once a run
        definition.json     the definition last read and accepted, also for a run that cannot
                            reach the server
        definition-pending.json   a changed definition waiting to be accepted (acceptDefinition ask)
        definition-previous.json  the definition a change used at once replaced, until dismissed
        uses.json           what each project in Uses last said of itself
        project/tools/      the project's tools fetched from its tracker for definition.json;
                            project-pending/ and project-previous/ for the other two
        session-settings.json  the settings file each session's --settings names
        scratch/            the sessions' scratch folders
        status.json         its state, the item and session at work, the run's cost, the usage
                            line, and how it ended: what the page shows of it
        started.json        the pid the runner started it as, for the moment before it says so
        output.log          what it printed this run; output.prev.log, the run before
```

A loop started from the page is a process of its own (`agentloop start`), and goes on when the
app closes; an app started again finds it from these files. It is alive while it holds its own
lock, `<data>/loops/<project>/<loop>.lock`, the OS's lock on that file, which the OS lets go of
when the loop dies.

On Windows the script's own `Local\run-agent-loop-<project>` mutex keeps the app and the script from
working one project at once. A mutex has one owner: the first of the app's loops on the project
takes it, and a later one goes on without it only while another of the app's loops on the project
is alive - otherwise the script has it, and the start is refused. A loop without the mutex tries to
take it again between items, so it holds it once the loop that had it ends. That leaves a short gap,
the first loop ended and the script started before the other retakes it, which is let be: the
script only adds a loop that ignores claims. macOS and Linux have no script, and only the loops'
own locks.

What is per loop (the files that name one running process) is under `loops/<loop>`; what is about
the project's items is above it. A loop deleted or renamed leaves its folder; the page offers to
remove it.

## A Codex session's guard

The sessions on a Codex account (see "A Codex account"), and on an OpenCode Go one, run on Codex CLI
(item `codex-engine`). Such a
session has the permissions a Claude session has: Codex's own sandbox and approvals are off, and the guard stands in front of its calls.

- **What the guard looks at:** every shell command; the files a patch names (not what it writes in
  them); and every text an MCP call is given, as if it were a command, since a server may run it.
- **Where it is set up:** `agentloop-<loop>.config.toml` in the account's Codex folder, written
  before each session with the system prompt, the effort and the guard. Codex lays it over the
  folder's `config.toml`, which AgentLoop never writes, so the model provider and the MCP servers
  named there are the session's too.
- **If the guard does not run, the session is ended.** Codex lets a call through, and says nothing,
  when its hook fails, runs out of time or is not trusted. So the guard leaves a file in the loop's
  `guard-ran` folder for each call it lets through, and the loop counts the commands and MCP calls
  in the session's stream against them. One too many ends the session and stops the loop, whose
  output says that the guard did not run. The call that gave it away has begun by then. If this
  comes after a Codex update, the update probably changed how hooks run.
- **What it does not see:** text a session types into a program it left running (Codex's
  `write_stdin`). A session that starts a shell and types a `git push` into it is not stopped. The
  guide tells sessions not to, and nothing enforces it.

Tried with codex-cli 0.178.0 on Windows and 0.179.0 on Linux, against a made-up model; macOS is untried.

## What a session is told of the machine

`system.md` holds a "Where you are" section after `AUTOTASK.md`: the OS, the shell the Bash tool
runs (and on Windows the PowerShell tool), the Python to run the tools with, the app's tools
folder, the project's tools folder, and each repository's and place's name with its folder on this
PC. `AUTOTASK-windows.md` is added after `AUTOTASK.md` on Windows only; a Codex session is given
`AUTOTASK-codex.md` in its place, and `AUTOTASK-codex-windows.md` on Windows. Where Homebrew is on, it
also names the project's Brewfile and how to add a tool to it (see "Its Brewfile").

Where `AUTOTASK.md` or the definition's description writes `{name}`, it is filled in with this
machine's value, with forward slashes: `{tools}` the app's tools folder (`{tools}/tracker.py`),
`{bundle}` the folder the project's tools were fetched into (`{bundle}/tools/look.ps1`), `{python}`
the Python the app runs on (quoted if its path holds a space), and each repository and place by its
name (`{quill}/tools/patchtest`, `{press}`). A `{word}` that is none of those is left as it is, so
code in a description comes through whole; a description can name only what its definition lists,
and a loop that does not place one is refused on start.

## Examples

Made-up projects. The tests load the settings.

- [`examples/quill.project.os`](examples/quill.project.os) - a definition: one repository, a place,
  the one system it runs on, a setting, and a tool, [`look.py`](examples/tools/quill.project/look.py),
  laid out beside it as the server keeps it.
- [`examples/settings.json`](examples/settings.json) - three accounts, two of Claude and one of
  Codex, and two workers on two servers, one with Codex for `low` beside Claude; a loop for `quill`
  with tag rules, and a copy of it on the other worker that reaches quill's server itself; a loop
  for a project with three repositories, with a row of its own; and a changed default.
