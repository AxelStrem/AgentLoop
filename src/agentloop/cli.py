"""The `agentloop` command. A subcommand in _STUBS is a stub until its item is built."""

import argparse
import json
import sys
import textwrap
from pathlib import Path

# The subcommand and the item that builds it.
_STUBS: dict[str, str] = {}


class _Version(argparse.Action):
    """argparse's own version action wants the text when the parser is made; this reads the build
    record only when the flag is given."""

    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, **kwargs)

    def __call__(self, parser, namespace, values, option_string=None):
        from agentloop import build

        print(build.describe())
        parser.exit()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentloop", description="The agent loop that works the project trackers.")
    # The same line as the version subcommand; the flag is what an install guide, or a release's
    # check that the installed command runs, reaches for first (item package).
    parser.add_argument("--version", action=_Version, help="print the version and exit")
    sub = parser.add_subparsers(dest="command", metavar="command")
    serve = sub.add_parser("serve", help="serve the web page, on 127.0.0.1 unless told otherwise")
    serve.add_argument("--host", help="the address to listen on; AGENTLOOP_HOST, else the settings' server.host, "
                                      "else 127.0.0.1. Another address puts the page on the network, behind its token")
    serve.add_argument("--port", type=int, help="the port; the settings' server.port when left out, else 8765; 0 for any free one")
    serve.add_argument("--open", action="store_true", help="open the page in the browser")
    # Starting the loops nobody ended is what serve does (item autoloops-start); --restart-loops,
    # which asked for it before, is still accepted, since the Docker image and older docs pass it.
    serve.add_argument("--restart-loops", action="store_true", help=argparse.SUPPRESS)
    serve.add_argument("--no-restart-loops", action="store_true",
                       help="do not start again, first, the loops nobody ended: those cut off mid-run, by a restart "
                            "or a container stopped, and those with Auto start on that ended on an empty queue")
    # Given by a login start (item loginstart), which has no terminal to print to.
    serve.add_argument("--log", type=Path, metavar="FILE", help="write what serve prints to this file, appended")
    login_start = sub.add_parser("login-start", help="start agentloop serve at login, so that the loops nobody ended come "
                                                     "back after a restart; status exits 0 when on, 1 when off")
    login_start.add_argument("action", choices=["on", "off", "status"])
    run = sub.add_parser("run", help="run one loop in the terminal, as run-agent-loop.ps1 does")
    run.add_argument("loop", help="the loop's name, in the settings; add names it after its project")
    run.add_argument("--model", help="every session on this model, at its default effort (model)")
    run.add_argument("--worker", help="this run on another worker of the settings than the loop's")
    run.add_argument("--colour", choices=["auto", "always", "never"], default="auto",
                     help="the script's colours, as ANSI codes: auto gives them to a terminal unless NO_COLOR is set")
    run.add_argument("--dry", action="store_true",
                     help="stop where the first session would begin: the item picked, its system prompt and prompt written, no session run")
    run.add_argument("--item", help="with --dry, this item and not the queue's next")
    # Given by the runner: the output is a log file, written in UTF-8 a line at a time.
    run.add_argument("--managed", action="store_true", help=argparse.SUPPRESS)
    # Given by the runner for the page's Rerun setup: the setup script run again, no session.
    run.add_argument("--setup-only", action="store_true", help=argparse.SUPPRESS)
    setup = sub.add_parser("setup", help="run the setup script a loop's project names for this system, if it is due, and no session")
    setup.add_argument("loop")
    setup.add_argument("--again", action="store_true", help="run it whether or not it is due")
    setup.add_argument("--colour", choices=["auto", "always", "never"], default="auto", help=argparse.SUPPRESS)
    start = sub.add_parser("start", help="start a loop as a process of its own, which goes on when this ends")
    start.add_argument("loop")
    start.add_argument("--fresh", action="store_true", help="if its last session was cut off, begin a new one on the item rather than "
                       "carry it on; its uncommitted changes are kept")
    # Given by a loop moving to a newer build (item autoloops-update): start once that run has
    # ended, and say why on the page.
    start.add_argument("--after", type=int, help=argparse.SUPPRESS)
    start.add_argument("--why", help=argparse.SUPPRESS)
    stop = sub.add_parser("stop", help="stop a loop once the item at work is done, as stop-agent-loop.ps1 does")
    stop.add_argument("loop")
    kill = sub.add_parser("kill", help="stop a loop now, its session ended, as kill-agent-loop.ps1 does")
    kill.add_argument("loop")
    kill.add_argument("--fresh", action="store_true", help="have the next start begin a new session on the item rather than carry this one on; "
                      "its uncommitted changes are kept")
    give = sub.add_parser("hand-over", help="let go of the unfinished item of a loop that is stopped: the next loop on this machine to take it "
                          "goes on from its changes, which are kept on a branch")
    give.add_argument("loop")
    give.add_argument("--discard", action="store_true", help="have the item begun again without them; the branch is kept")
    leave = sub.add_parser("quit", help="stop every loop once its item at work is done, and then the page; works with no page running")
    leave.add_argument("--kill", action="store_true", help="end the sessions at work now; the next start carries them on")
    leave.add_argument("--keep-page", action="store_true", help="stop the loops alone")
    status = sub.add_parser("status", help="what each loop is doing, or one")
    status.add_argument("loop", nargs="?")
    status.add_argument("--json", action="store_true", help="as JSON")
    show_def = sub.add_parser("show-definition", help="the definition a loop on a tracker runs on, and what changed in it")
    show_def.add_argument("loop")
    accept = sub.add_parser("accept", help="accept a loop's changed definition, or dismiss one already used")
    accept.add_argument("loop")
    read_def = sub.add_parser("read-definition", help="read a stopped loop's definition from its tracker again, as a start "
                                                      "would, and show what changed")
    read_def.add_argument("loop")
    approve = sub.add_parser("approve-limit", help="let the loops on an account go on past one of its usage limits until that window resets")
    approve.add_argument("account")
    approve.add_argument("window", nargs="?", help="five_hour, seven_day, ...; the first it is past when left out. Extra usage (overage) is never approved: an account's extraUsage setting allows it")
    check = sub.add_parser("check-usage", help="ask an account for its usage now, as the page's Check usage now: one short "
                                               "haiku reply, billed past the plan if the account is still on extra usage; no model call on Codex or OpenCode Go")
    check.add_argument("account")
    build = sub.add_parser("build", help="make a runnable copy of the app at another path")
    build.add_argument("--to", help="where to build; the settings' install field when left out")
    sub.add_parser("version", help="print the version")
    tracker = sub.add_parser("tracker", help="tracker.py on a loop's tracker, with its server and key: as a session runs it, "
                                             "for a project's script run by hand - agentloop tracker <loop> append ...")
    tracker.add_argument("loop")
    tracker.add_argument("args", nargs=argparse.REMAINDER, help="the command and its arguments, as tracker.py takes them")
    acc = sub.add_parser("accounts", help="this machine's Claude, Codex and OpenCode Go accounts: list them, add one, log one in")
    acc_sub = acc.add_subparsers(dest="action", metavar="action")
    acc_sub.add_parser("list", help="the accounts, whether each is logged in, the folders found not yet added, and the workers on them (the default)")
    add = acc_sub.add_parser("add", help="add an account on a Claude config folder, or with --engine codex on a Codex one")
    add.add_argument("folder", help="the config folder, or default for the default account (~/.claude, ~/.codex or ~/.codex-opencode)")
    add.add_argument("--engine", choices=["claude", "codex", "opencode"], default="claude",
                     help="what its sessions run on; opencode is Codex on OpenCode Go's models")
    add.add_argument("--name", help="the account's name; the one list suggests when left out")
    add.add_argument("--worker", help="the worker that is to use it too; with no worker yet, one is made for it, main")
    login = acc_sub.add_parser("login", help="print the command that logs an account in, for this OS's shell, or run it")
    login.add_argument("account")
    login.add_argument("--run", action="store_true",
                       help="run it in this terminal (docker exec -it): claude prints an address to open on any machine and reads the code back")
    default = acc_sub.add_parser("default", help="the worker a new loop starts with")
    default.add_argument("worker")
    review = sub.add_parser("review", help="what a loop run did and cost and where it stumbled, as review-run.py prints it")
    review.add_argument("project", help="the project, by its name: its tracker's, without .os")
    review.add_argument("run", nargs="?", help="the run, by when it started (20261008-213004); the latest when left out")
    review.add_argument("--all", action="store_true", help="every run in the logs")
    review.add_argument("--loop", help="the loop whose repositories and worker find the tracker; the project's first when left out")
    new = sub.add_parser("add", help="add a loop on a tracker from its address, asking where its repositories are")
    new.add_argument("address", help="Overseer's address of the tracker (https://host/doc/alice/projects/x.os), or its name there")
    new.add_argument("--key-file", help="the file holding the agents' key for that server; the worker's when left out")
    new.add_argument("--key-stdin", action="store_true",
                     help="read the agents' key from standard input - asked for unseen on a terminal - and keep it in a "
                          "file only you can read, in the config folder's keys/; never on the command line")
    new.add_argument("--worker", help="the worker it is on, whose work says which accounts run it; the default worker when left out")
    new.add_argument("--name", help="the loop's name; the project's when left out")
    new.add_argument("--repo", action="append", metavar="NAME=PATH", help="where a repository the project names is; asked for when left out")
    new.add_argument("--place", action="append", metavar="NAME=PATH", help="where a place the project names is; asked for when left out")
    new.add_argument("--clone", action="store_true",
                     help="clone each repository the definition gives an address into its --repo path, when that "
                          "folder is missing or empty; one that is a clone of it already is used as it is")
    voice = sub.add_parser("voice", help="speech to text for voice messages: set up local Whisper, or try an engine on a recording")
    voice_sub = voice.add_subparsers(dest="action", metavar="action")
    vsetup = voice_sub.add_parser("setup", help="make local Whisper's own Python environment, install faster-whisper "
                                               "into it, and download the model")
    vsetup.add_argument("--model", default="large-v3", help="the Whisper model to download (default large-v3)")
    vsetup.add_argument("--cpu", action="store_true", help="leave the CUDA libraries out, for a machine without an NVIDIA GPU")
    vsetup.add_argument("--dry-run", action="store_true", help="print the commands, and run none")
    vtry = voice_sub.add_parser("try", help="transcribe one recording, and print its language and text")
    vtry.add_argument("file", type=Path, help="the recording: webm, ogg, opus, m4a, mp3, wav or flac")
    vtry.add_argument("--engine", choices=["whisper", "openai"], default="whisper")
    vtry.add_argument("--model", help="whisper: large-v3 by default; openai: gpt-transcribe by default")
    vtry.add_argument("--device", choices=["auto", "cuda", "cpu"], help="whisper: auto by default")
    vtry.add_argument("--compute-type", help="whisper: float16 on cuda and int8 on cpu by default")
    vtry.add_argument("--language", help="the language's code, such as ru; detected when left out")
    vtry.add_argument("--key-file", help="openai: the file holding the API key")
    imp = sub.add_parser("import-psd1", help="export a script's projects/<name>.psd1 as the definition and tools to put "
                                              "beside its tracker, and say how to add its loop")
    imp.add_argument("file", type=Path, help="the .psd1, with its brief <name>.md and tools folder <name>/ beside it")
    imp.add_argument("--out", type=Path, required=True, help="an empty folder, laid out as the tracker's folder on the server")
    imp.add_argument("--tracker-description", type=Path, metavar="FILE",
                     help="a file holding the tracker's own description; read from the tracker with the .psd1's "
                          "Server and KeyFile when left out")
    return parser


def _voice(args: argparse.Namespace) -> int:
    """`agentloop voice`: local Whisper's setup, or one recording transcribed (item voice-engines).
    `try` takes its settings from its flags; the loop's own come from the `transcribe` setting."""
    from agentloop import voice

    if args.action == "setup":
        return voice.setup(args.model, args.cpu, args.dry_run)
    if args.action == "try":
        settings = {"engine": args.engine, "model": args.model, "device": args.device,
                    "computeType": args.compute_type, "language": args.language, "keyFile": args.key_file}
        try:
            got = voice.transcribe(args.file, {k: v for k, v in settings.items() if v})
        except voice.VoiceError as error:
            print(f"agentloop voice try: {error}", file=sys.stderr)
            return 1
        print(f"language  {got['language'] or '(not said)'}")
        print(got["text"])
        return 0
    print("agentloop voice: say setup or try", file=sys.stderr)
    return 2


def _import_psd1(args: argparse.Namespace) -> int:
    """`agentloop import-psd1`: the export written (item def-export), then what is left to do - the
    files put on the server, and the loop added from its tracker."""
    from agentloop import config, psd1

    try:
        description = args.tracker_description.read_text(encoding="utf-8") if args.tracker_description else None
        done = psd1.import_psd1(args.file, args.out, description)
    except config.ConfigError as error:
        print(f"agentloop import-psd1: {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"agentloop import-psd1: {type(error).__name__}: {error.strerror or error}", file=sys.stderr)
        return 2
    report = done.report
    print(f"definition  {report.definition}")
    if report.tools:
        print(f"tools       {report.tools_dir} ({len(report.tools)})")
    print()
    for line in report.steps(done.converted.server):
        print(line)
    print()
    print("Then add its loop on this machine, from its tracker:")
    print(f"  {done.add_line()}")
    if done.converted.claude:
        print(f"Its sessions ran on the account in {done.converted.claude}: add it "
              f"(agentloop accounts add {done.converted.claude}), and give add the --worker that uses it.")
    return 0


def _accounts(args: argparse.Namespace) -> int:
    from agentloop import accounts, config, engine, session, signin

    try:
        settings = config.load_settings()
        if args.action == "add":
            its = engine.ENGINES[args.engine]
            folder = its.normalize(args.folder)
            name = args.name or its.suggest_name(folder)
            first = not settings.workers
            made = accounts.add_account(name, folder, its=its, worker=args.worker)
            print(f"account {name}  {its.name}  {folder or '(default account)'}")
            on = accounts.FIRST_WORKER if first else args.worker
            if first:
                print(f"worker  {on}  made with it, for every kind of work")
            elif on is None:
                print(f"No worker uses it yet. Name it in a worker's accounts, on the page or in {made.path.name}, and its work's rows by engine "
                      "take it from there; or next time add it with --worker <name>.")
            elif not accounts.rows_of(made, on, name):
                print(f"worker  {on}  may use it, but no row of its work runs on {its.name}: give one a choice that does.")
            else:
                print(f"worker  {on}  uses it for {', '.join(accounts.rows_of(made, on, name))}")
            return 0
        if args.action == "login":
            account = settings.account(args.account)
            if account is None:
                raise config.ConfigError(settings.path.name, "accounts", f'no account named "{args.account}"')
            its = engine.of(account)
            if args.run:
                return accounts.run_login(its.find_program(its.setting(settings)), account)
            print(signin.how(account))
            return 0
        if args.action == "default":
            accounts.set_default(args.worker)
            return 0
        # Each program looked for once, before anything is said: a missing one is the whole answer,
        # unless another is there to say the rest of it.
        programs: dict[engine.Engine, str] = {}
        absent: dict[engine.Engine, session.SessionError] = {}
        for its in {engine.of(account) for account in settings.accounts} or {engine.CLAUDE}:
            try:
                programs[its] = its.find_program(its.setting(settings))
            except session.SessionError as error:
                absent[its] = error
        if absent and not programs:
            raise next(iter(absent.values()))
        for account in settings.accounts:
            its = engine.of(account)
            folder = its.account(account)
            if its in absent:
                login = engine.Login("unknown", its.name, detail=str(absent[its]))
            else:
                login = its.status(programs[its], folder, sign_in=account.sign_in)
            print(f"  {account.name:<16} {its.name:<8} {folder or '(default account)':<28} {login.line()}")
            print(f"  {'':<16} {its.sign_in_line(folder, account.sign_in)}")
            wrong = signin.trouble(settings, account)
            if wrong:
                print(f"  {'':<16} {wrong}")
            if login.state != "in" or wrong:
                print(f"  {'':<16} log in with: {signin.how(account)}")
        for its in engine.ENGINES.values():
            on = "" if its is engine.CLAUDE else f" --engine {its.name}"
            for f in its.found(settings.accounts):
                print(f"  {f.name:<16} {its.name:<8} {f.account or '(default account)':<28} not added: agentloop accounts add {f.account or 'default'}{on}")
        default = settings.default_worker
        for worker in settings.workers:
            mark = "*" if default and worker.name == default.name else " "
            print(f"{mark} worker {worker.name}: {', '.join(worker.accounts) or 'no accounts'}")
        return 0
    except (config.ConfigError, session.SessionError) as error:
        print(f"agentloop accounts: {error}", file=sys.stderr)
        return 2


def _review(args: argparse.Namespace) -> int:
    """Runs review-run.py on the app's logs of the project, and on its tracker for where each item
    is now: as a subprocess, as the loop runs the tools. Only ever when someone asks for it."""
    import subprocess

    from agentloop import config, loop, review, session, tools

    try:
        machine = config.load_machine()
        given = review.arguments(machine, args.project, args.loop)
    except (config.ConfigError, loop.LoopError) as error:
        print(f"agentloop review: {error}", file=sys.stderr)
        return 2
    if given.why_no_tracker:
        print(f"agentloop review: {given.why_no_tracker}; where each item is now is left out", file=sys.stderr)
    cmd = [sys.executable, str(tools.path("review-run.py")), args.project, *([args.run] if args.run else []),
           *(["--all"] if args.all else []), "--logs", str(given.logs), *(["--tracker", given.tracker] if given.tracker else [])]
    return subprocess.run(cmd, env=session.build_env(given.env)).returncode


def _run(args: argparse.Namespace) -> int:
    from agentloop import colours, config, loop, session

    if args.item and not args.dry:
        print("agentloop run: --item is for --dry; a loop takes its items from the queue", file=sys.stderr)
        return 2

    if args.managed:
        # A log file is written in the locale's encoding otherwise, which on Windows cannot hold
        # every character a session prints; and with \n line ends on every OS, as a session's log is.
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8", errors="replace", newline="\n", line_buffering=True)
    # Started by the runner, its output goes to the log the page draws in colour.
    choice = "always" if args.managed else args.colour
    paint = colours.ansi if colours.wanted(choice, sys.stdout) else colours.plain
    try:
        machine = config.load_machine()
        found = loop.find_loop(machine, args.loop)
        # Started by the runner, it may meet a page asking whether its lock is free, for
        # the moment that takes: so it tries for a little while before it gives up.
        run = loop.Run(machine, found, out=lambda line: print(line, flush=True), paint=paint, worker=args.worker,
                       overrides={"model": args.model},
                       lock_wait=2.0 if args.managed else 0.0, setup_only=args.setup_only,
                       again=getattr(args, "again", False) or (args.managed and args.setup_only),
                       managed=bool(args.managed))
        return run.dry(args.item) if args.dry else run.run()
    except (config.ConfigError, loop.LoopError, session.SessionError) as error:
        # Red, as the script writes what keeps it from starting.
        red = colours.ansi if colours.wanted(choice, sys.stderr) else colours.plain
        print(red(f"agentloop run: {error}", "Red"), file=sys.stderr)
        return 2


def _tracker(args: argparse.Namespace) -> int:
    """tracker.py on a loop's tracker, as a person runs it (item bench-record): a project's script
    keeping its results in the tracker - `append` - when it runs by hand and not in a session. It
    is given what a session reaches the server with - the server, the key file, the tracker, the
    copies kept of it, and where tracker.py and its Python are - and nothing that says a loop runs
    it, so what it files is not flagged auto; its comments are signed by the person."""
    import getpass
    import os
    import tempfile
    import subprocess

    from agentloop import config, loop, session, tools

    try:
        machine = config.load_machine()
        found = loop.find_loop(machine, args.loop)
        overseer = config.overseer_for(machine.settings, found)
    except (config.ConfigError, loop.LoopError) as error:
        print(f"agentloop tracker: {error}", file=sys.stderr)
        return 2
    if not overseer:
        print(f"agentloop tracker: loop {args.loop} names no Overseer server, nor does its worker", file=sys.stderr)
        return 2
    try:
        author = getpass.getuser()
    except (KeyError, OSError):
        author = "someone"
    given = session.session_variables(author=author, scratch=Path(tempfile.gettempdir()), tracker=found.tracker,
                                      item="", overseer=overseer)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("OVERSEER_", "AGENT_", "AGENTIC_", "AGENTLOOP_TRACKER", "AGENTLOOP_PYTHON"))}
    env.update({k: v for k, v in given.items() if v is not None and k.startswith(("OVERSEER_", "AGENTLOOP_"))
                and k != "OVERSEER_ITEM"})
    env["AGENT_AUTHOR"] = author
    rest = args.args[1:] if args.args[:1] == ["--"] else args.args
    return subprocess.run([sys.executable, str(tools.path("tracker.py")), *rest], env=env).returncode


def _runner(args: argparse.Namespace) -> int:
    import json

    from agentloop import config, runner

    r = runner.Runner()
    try:
        if args.command == "status":
            found = [r.status(args.loop)] if args.loop else r.statuses()
            if args.json:
                print(json.dumps([s.as_dict() for s in found], indent=2))
            else:
                for s in found:
                    print(s.line())
            return 0
        if args.command == "quit":
            return _quit(r, args.kill, args.keep_page)
        if args.command == "start":
            s = r.start_after(args.loop, args.after, args.why) if args.after else r.start(args.loop, why=args.why, fresh=args.fresh or None)
            print(f"Started {args.loop} on {s.project}; its output goes to {runner.output_path(args.loop)}")
            return 0
        if args.command == "stop":
            r.stop(args.loop)
            print(f"The loop {args.loop} will stop once the item at work is done.")
            return 0
        if args.command == "hand-over":
            given = r.give_back(args.loop, discard=args.discard)
            print(f"{given.item} is " + ("free for any loop to take" if given.freed else f"let go of at the next start of {args.loop}, as the tracker could not be reached")
                  + (", and its next session on this machine goes on from the changes." if given.handed_over else ", to be begun again."))
            for branch in given.branches:
                print(f"  The changes are on the branch {branch}")
            if given.stuck:
                print(f"  Still in the working tree too, as a program has them open: {', '.join(given.stuck)}")
            return 0
        killed = r.kill(args.loop, fresh=args.fresh)
        how = ", its session ended" if killed.ended_session else " - it was between sessions, or waiting"
        print(f"The loop {args.loop} is stopped{how}.")
        if killed.session:
            print(f"The session at work was {killed.item}'s; its changes are uncommitted. To carry it on by hand:")
            print(f"  {killed.resume}")
        if args.fresh:
            print("The next start begins a new session on it." if killed.fresh else "No session was cut off, so the next start picks an item as usual.")
        return 0
    except (config.ConfigError, runner.RunnerError) as error:
        print(f"agentloop {args.command}: {error}", file=sys.stderr)
        return 1


def _quit(r, kill: bool, keep_page: bool) -> int:
    """`quit` (item stop-everything): every loop ended, waited for here. A page's server sees what
    was asked in the same file, and ends by itself once the loops have."""
    import time

    from agentloop import runner

    asked = runner.ask_stop_all(kill=kill, quit=not keep_page)
    told: list[str] | None = None
    clear = 0
    try:
        while clear < 2:
            left = r.stop_all(asked)
            clear = 0 if left else clear + 1
            if left and left != told:
                told = left
                print(f"Waiting for {len(left)} to finish: {', '.join(left)}", flush=True)
            if clear < 2:
                time.sleep(runner.SWEEP_EVERY)
    except KeyboardInterrupt:
        print("\nNot waited for: the loops still stop once their items are done. To end them now: agentloop quit --kill")
        return 0
    print("Every loop has ended." + ("" if keep_page else " A page that is open closes by itself in a few seconds."))
    return 0


def _pairs(given: list[str] | None, flag: str) -> dict[str, str]:
    """`--repo name=path` given again and again, as {name: path}."""
    from agentloop import config

    found: dict[str, str] = {}
    for pair in given or []:
        name, sep, path = pair.partition("=")
        if not sep or not name.strip() or not path.strip():
            raise config.ConfigError("the new loop", flag.lstrip("-"), f"{flag} {pair}: give it as name=path")
        found[name.strip()] = path.strip()
    return found


def _interactive() -> bool:
    return sys.stdin.isatty()


def _read_key() -> str:
    """The agents' key from standard input: asked for, unseen, on a terminal; else the first line
    of what is piped in. Never an argument, which other people on the machine can see."""
    if _interactive():
        import getpass

        return getpass.getpass("the agents' key (not shown): ")
    return sys.stdin.readline()


class CloneFailed(Exception):
    """A repository `agentloop add` was asked to clone could not be; it has said why."""


def _add(args: argparse.Namespace) -> int:
    """`add` (item loop-from-url): a loop on a tracker added from its address, as the page's form
    adds one - the definition read and shown, then a path asked for each repository and place it
    names, on a terminal; given as flags, where there is none."""
    from agentloop import config, definition, keys

    def refused(error: config.ConfigError) -> int:
        problems = getattr(error, "problems", None) or [error]
        for problem in problems:
            print(f"agentloop add: {problem.field}: {problem.message}" if problem.field else f"agentloop add: {problem}", file=sys.stderr)
        return 2

    try:
        settings = config.load_settings()
        worker = args.worker or (settings.default_worker.name if settings.default_worker else "")
        repos, places = _pairs(args.repo, "--repo"), _pairs(args.place, "--place")
        if args.key_stdin:
            if args.key_file:
                raise config.ConfigError(keys.WHERE, "key", "--key-stdin or --key-file, not both")
            server = keys.server_for(settings, args.address, worker)
            account, path = keys.save(server, _read_key())
            args.key_file = config.home_relative(path)
            print(f"key     signs in as {account}; kept in {args.key_file}")
        shown = definition.preview(settings, args.address, args.key_file, worker)
    except config.ConfigError as error:
        return refused(error)
    except definition.Unreachable as error:
        print(f"agentloop add: the tracker's server: {error}", file=sys.stderr)
        return 2
    except keys.PrivacyError as error:
        print(f"agentloop add: the key file could not be made private: {error}", file=sys.stderr)
        return 2

    print(f"{shown['tracker']} on {shown['server']}" + ("" if shown["ownServer"] else f", as worker {worker} reaches it"))
    if shown["summary"]["lead"]:
        print("")
        print(textwrap.fill(shown["summary"]["lead"], 100))
    if shown["summary"]["headings"]:
        print("")
        print("Its description: " + "; ".join(shown["summary"]["headings"]))
    print("")
    print(f"systems: {', '.join(shown['systems']) if shown['systems'] else 'every system'}")
    if shown["systemProblem"]:
        print(f"agentloop add: systems: {shown['systemProblem']}", file=sys.stderr)
        return 2
    from agentloop import clones

    asked = [("repos", e, repos, "Sessions run here. " if i == 0 else "") for i, e in enumerate(shown["repos"])]
    asked += [("places", e, places, "") for e in shown["places"]]
    for kind, entry, given, more in asked:
        line = f"  {'repository' if kind == 'repos' else 'place':<10} {entry['name']}"
        about = more + (entry.get("about") or "")
        print(line + (f" - {about}" if about else "") + (f": {given[entry['name']]}" if entry["name"] in given else ""))
        if entry.get("url"):
            print(f"{'':13}cloned from {clones.without_credentials(entry['url'])}"
                  + (f", branch {entry['branch']}" if entry.get("branch") else ""))
    print("")

    def cloned_into(entry: dict, folder: str, interactive: bool) -> bool:
        """The repository cloned into `folder`, or that folder used as it is; False, said, when it
        is refused or the clone fails (item clone)."""
        try:
            done = clones.clone(entry["name"], config.expand(folder), entry["url"], entry.get("branch", ""),
                                interactive=interactive)
        except config.ConfigError as error:
            print(f"agentloop add: {error.field or 'clone'}: {error.message}", file=sys.stderr)
            return False
        print(f"{entry['name']}: cloned into {folder}" if done else f"{entry['name']}: {folder} is a clone of it already, used as it is")
        return True

    def ask(kind: str, entry: dict, given: dict[str, str]) -> None:
        if kind == "repos" and entry.get("url"):
            ask_clone(entry, given)
            return
        what = "a folder inside a git repository" if kind == "repos" else "a folder; never committed"
        answer = input(f"{entry['name']} ({what}): ").strip()
        if answer:
            given[entry["name"]] = answer

    def ask_clone(entry: dict, given: dict[str, str]) -> None:
        """A repository with an address: a folder asked for, beside the others already given or
        under the home folder, and cloned into when it is missing or empty (item clone)."""
        while True:
            default = clones.default_folder(clones.base(shown["project"]), entry["name"], list(repos.values()))
            answer = input(f"{entry['name']} (a folder to clone it into, or where it is cloned already) [{default.as_posix()}]: ").strip()
            folder = answer or default.as_posix()
            try:
                found = clones.state(entry["name"], config.expand(folder), entry["url"])
            except config.ConfigError as error:
                # A folder holding anything else is refused by name, and another asked for.
                print(f"agentloop add: {error.field}: {error.message}", file=sys.stderr)
                continue
            if found == clones.EMPTY:
                yes = input(f"clone {clones.without_credentials(entry['url'])} into {folder}? [Y/n]: ").strip().lower()
                if yes not in ("", "y", "yes"):
                    continue
            if not cloned_into(entry, folder, True):
                # A clone that fails stops the add: nothing is retried another way.
                raise CloneFailed()
            given[entry["name"]] = folder
            return

    if args.clone:
        # The paths given, each cloned into before the add checks them (item clone).
        for kind, entry, given, _ in asked:
            if kind == "repos" and entry.get("url") and entry["name"] in given:
                if not cloned_into(entry, given[entry["name"]], _interactive()):
                    return 2
    left = [(kind, entry, given) for kind, entry, given, _ in asked if entry["name"] not in given]
    if left and not _interactive():
        flags = " ".join(f"--{'repo' if kind == 'repos' else 'place'} {entry['name']}=<path>" for kind, entry, _ in left)
        print(f"agentloop add: say where each is on this machine: {flags}", file=sys.stderr)
        if any(kind == "repos" and entry.get("url") for kind, entry, _ in left):
            print("agentloop add: and --clone, to clone a repository the definition gives an address into its path",
                  file=sys.stderr)
        return 2
    try:
        for kind, entry, given in left:
            ask(kind, entry, given)
    except CloneFailed:
        return 2
    name = args.name or shown["project"]
    while True:
        try:
            new = definition.add(settings, name=name, address=args.address, key_file=args.key_file, worker=worker,
                                 repos=repos, places=places)
            break
        except definition.Unreachable as error:
            print(f"agentloop add: the tracker's server: {error}", file=sys.stderr)
            return 2
        except config.ConfigError as error:
            refused(error)
            problems = getattr(error, "problems", None) or [error]
            # A path or the name, asked again on a terminal; anything else is not the person's
            # answer to put right here.
            again = [p.field for p in problems if p.field == "name" or p.field.split(".", 1)[0] in ("repos", "places")]
            if not _interactive() or len(again) != len(problems):
                return 2
            for field in again:
                if field == "name":
                    name = input("name (lower case letters, digits, - and _): ").strip()
                    continue
                kind, _, which = field.partition(".")
                entry = next((e for k, e, _g, _m in asked if k == kind and e["name"] == which), None)
                if entry is None:
                    return 2
                (repos if kind == "repos" else places).pop(which, None)
                try:
                    ask(kind, entry, repos if kind == "repos" else places)
                except CloneFailed:
                    return 2
    print(f"loop    {new['name']}  on {new['tracker']}" + (f" ({shown['server']})" if "overseer" in new else ""))
    print(f"Start it with: agentloop start {new['name']}")
    return 0


def _approve_limit(args: argparse.Namespace) -> int:
    """`approve-limit` (item h87x): as the page's Go on past the limit."""
    from agentloop import accounts, config, usage

    try:
        settings = config.load_settings()
    except config.ConfigError as error:
        print(f"agentloop approve-limit: {error}", file=sys.stderr)
        return 2
    account = settings.account(args.account)
    if account is None:
        known = ", ".join(a.name for a in settings.accounts) or "none"
        print(f"agentloop approve-limit: no account named {args.account}. The accounts are: {known}", file=sys.stderr)
        return 2
    try:
        over = accounts.approve(account, args.window)
    except ValueError as error:
        print(f"agentloop approve-limit: {error}", file=sys.stderr)
        return 1
    lapses = usage.clock(over.until(usage.Clock().now()))
    print(f"{account.name}'s loops go on past its {usage.window_name(over.window)} limit until {lapses}, when it resets.")
    return 0


def _check_usage(args: argparse.Namespace) -> int:
    """`check-usage` (item zxwv): as the page's Check usage now. 0 when the account is past none of
    its limits now, 1 when it still is, or the account could not be asked."""
    from agentloop import accounts, config, engine

    try:
        settings = config.load_settings()
    except config.ConfigError as error:
        print(f"agentloop check-usage: {error}", file=sys.stderr)
        return 2
    account = settings.account(args.account)
    if account is None:
        known = ", ".join(a.name for a in settings.accounts) or "none"
        print(f"agentloop check-usage: no account named {args.account}. The accounts are: {known}", file=sys.stderr)
        return 2
    try:
        checked = accounts.check_usage(account, engine.of(account).setting(settings))
    except ValueError as error:
        print(f"agentloop check-usage: {error}", file=sys.stderr)
        return 1
    print(checked.line)
    return 0 if checked.reported and checked.over is None else 1


def _definition(args: argparse.Namespace) -> int:
    """`show-definition` and `accept` (item doc-change): what a loop on a tracker keeps of its
    definition, read from its folder, never from the server. `read-definition` reads it from the
    server first, as a start would, then shows it as `show-definition` does (item 4rw6)."""
    from agentloop import config, definition, loop

    try:
        machine = config.load_machine()
        found = loop.find_loop(machine, args.loop)
    except (config.ConfigError, loop.LoopError) as error:
        print(f"agentloop {args.command}: {error}", file=sys.stderr)
        return 2
    folder = loop.loop_dir(found.project, found.name)
    if args.command == "read-definition":
        # A running loop reads it itself between sessions; two settling one folder would race.
        if found.name in loop.alive_loops(found.project):
            print(f"agentloop read-definition: {found.name} is running, and reads its definition itself between sessions.",
                  file=sys.stderr)
            return 1
        try:
            definition.refresh(machine, found, folder)
        except definition.Unreachable as why:
            print(f"agentloop read-definition: {found.tracker}'s definition could not be read ({why}).", file=sys.stderr)
            return 1
        except config.ConfigError as error:
            print(f"agentloop read-definition: {error}", file=sys.stderr)
            return 1
        print(f"Read {found.tracker}'s definition again.")
    if args.command == "accept":
        done = definition.accept(folder, found.tracker)
        print({"accepted": f"The change to {found.project}'s definition is accepted; {found.name} goes on with it.",
               "dismissed": f"The change to {found.project}'s definition, already in use, is no longer shown.",
               None: f"Nothing to accept: {found.name}'s definition has not changed since it was accepted."}[done])
        return 0
    held = definition.kept(folder, found.tracker)
    if held is None:
        print(f"{found.name} has not read {found.tracker}'s definition yet: it does when it starts.")
        return 0
    raw = held["definition"]
    print(f"{found.tracker}, read {held.get('read_at')}; acceptDefinition {config.accept_mode(machine, found)}")
    for part, what in (("repos", "repository"), ("places", "place")):
        for e in raw.get(part) or []:
            print(f"  {what} {e['name']}" + (f" - {e['about']}" if e.get("about") else ""))
    print(f"  systems: {', '.join(raw['systems']) if raw.get('systems') else 'every system'}")
    if raw.get("systems") and config.this_system() not in raw["systems"]:
        print(f"  (not {config.this_system()}: a run does not start here on this definition)")
    print(f"  settings: {json.dumps(raw.get('settings') or {})}")
    print("")
    print(raw.get("description") or "")
    shown = definition.change(folder, found.tracker)
    if shown is None:
        print("")
        print("No change since this loop accepted it.")
        return 0
    print("")
    if shown["pending"]:
        print(f"A change read {shown['read_at']} waits to be accepted (agentloop accept {found.name}); no session runs until it is:")
    else:
        print(f"Changed, and in use since {shown['read_at']} (agentloop accept {found.name} stops showing it):")
    for line in definition.diff_lines(shown["diff"]) or ["  (nothing that is shown)"]:
        print(line)
    return 0


# The size past which serve's log is moved aside to <name>.1 as serve starts.
_LOG_KEEP = 1_000_000


def _log_to(path: Path) -> None:
    """What serve prints goes to `path` from here on, a line at a time: serve started at login has
    no terminal, and its console on Windows is hidden."""
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size > _LOG_KEEP:
            path.replace(path.with_name(path.name + ".1"))
    except OSError:
        pass
    out = open(path, "a", encoding="utf-8", buffering=1, errors="replace")
    from datetime import datetime

    out.write(f"--- serve started {datetime.now().astimezone().isoformat(timespec='seconds')}\n")
    sys.stdout = sys.stderr = out


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return 2
    if args.command == "version":
        from agentloop import build

        print(build.describe())
        return 0
    if args.command == "build":
        from agentloop import build

        return build.run(args.to)
    if args.command == "import-psd1":
        return _import_psd1(args)
    if args.command == "run":
        return _run(args)
    if args.command == "setup":
        # A run that sets the project up and ends, in the terminal (item project-setup).
        args.managed = args.dry = False
        args.item = args.model = args.worker = None
        args.setup_only = True
        return _run(args)
    if args.command == "voice":
        return _voice(args)
    if args.command == "tracker":
        return _tracker(args)
    if args.command == "accounts":
        return _accounts(args)
    if args.command == "review":
        return _review(args)
    if args.command == "login-start":
        from agentloop import loginstart

        return loginstart.run(args.action)
    if args.command == "serve":
        from agentloop import config, server

        if args.log is not None:
            try:
                _log_to(args.log)
            except OSError as error:
                print(f"agentloop serve: the log could not be opened ({type(error).__name__})", file=sys.stderr)
                return 2
        try:
            return server.serve(args.port, args.open, args.host, not args.no_restart_loops)
        except config.ConfigError as error:
            print(f"agentloop serve: {error}", file=sys.stderr)
            return 2
    if args.command == "add":
        return _add(args)
    if args.command in ("show-definition", "accept", "read-definition"):
        return _definition(args)
    if args.command == "approve-limit":
        return _approve_limit(args)
    if args.command == "check-usage":
        return _check_usage(args)
    if args.command in ("start", "stop", "kill", "hand-over", "quit", "status"):
        return _runner(args)
    print(f"agentloop {args.command}: not built yet (item {_STUBS[args.command]})", file=sys.stderr)
    return 2
