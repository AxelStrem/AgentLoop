"""`agentloop serve`: the web server behind the page.

It listens on loopback unless the person asks for another address (`--host`, `AGENTLOOP_HOST` or
`server.host`; item serve-lan), as a container must. Any program on the PC can still open a loopback
port, and any page in the browser can send it requests, so every request must carry a token: the
one `AGENTLOOP_TOKEN` or the file `server.tokenFile` names holds, else one printed with the address.
`/?token=...` or the sign-in form trades it for a cookie, and the page's requests carry that. A
wrong token is answered at most once a second, server-wide, so that it cannot be guessed quickly.

On loopback, a request whose Host is not this server's (DNS rebinding) is refused. Listening more
widely, any Host is let in unless `server.names` lists the names the page is reached by: a rebound
page runs under the attacker's name, so the browser never sends it this server's cookie, and the
sign-in alone keeps it out - while a required list would shut out a container reached by an address
nobody thought to list. A request whose Origin is another site's is refused either way, a change
must be sent as JSON (which a form on another site cannot send without a preflight, never answered
here), and no CORS header is ever sent. The cookie is `Secure` when a proxy says the page was
served over HTTPS.

The routes answer JSON. A setting's secret is never served, only the paths in the settings: the key
file is a path there, and no file is read but the page's own.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import sys
import threading
import time
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, unquote, urlsplit

from agentloop import accounts, build, choose, cliupdate, clones, config, definition, engine, keys, loginstart, opencode, runner, session, setup, signin, usage, work
from agentloop import loop as loop_mod

HOST = "127.0.0.1"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
# Addresses that listen on every interface, which a printed address cannot name.
EVERYWHERE = ("0.0.0.0", "::", "")
DEFAULT_PORT = 8765
# The shortest token a person may set: once the page is on a network, the sign-in is its only wall.
MIN_TOKEN = 16
# What a page that is not signed in may still fetch: the sign-in form and what it needs.
PUBLIC = ("/signin.html", "/signin.js", "/page.css")
PAGE = Path(__file__).resolve().parent / "page"
# A request body larger than any settings file.
MAX_BODY = 1 << 20
CHANGES = ("POST", "PUT", "DELETE")
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Refused(Exception):
    """An answer other than 200, with the error said to the page."""

    def __init__(self, status: int, message: str, **more: Any):
        super().__init__(message)
        self.status = status
        self.more = more


class _Answered(Refused):
    """The answer is sent already: nothing more is sent."""

    def __init__(self) -> None:
        super().__init__(0, "")


def version(path: Path) -> str:
    """The file's version, which a change must name: the hash of its bytes, or "" for none."""
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        return ""


def address(settings: config.Settings, port: int | None = None, host: str | None = None) -> tuple[str, int]:
    """The host and port to listen on: `host`, else `AGENTLOOP_HOST`, else the settings'
    `server.host`, else loopback; and `port`, else `server.port`, else the default."""
    server = settings.raw.get("server") or {}
    host = host or os.environ.get("AGENTLOOP_HOST") or server.get("host") or HOST
    if not isinstance(host, str):
        raise config.ConfigError(settings.path.name, "server.host", "an address to listen on, as text")
    if port is None:
        port = int(server.get("port") or DEFAULT_PORT)
    return host.strip().strip("[]"), port


def names(settings: config.Settings) -> list[str] | None:
    """The settings' `server.names`: the names the page is reached by when it listens widely, or
    None to let in any."""
    given = (settings.raw.get("server") or {}).get("names")
    if given is None:
        return None
    if not isinstance(given, list) or not all(isinstance(n, str) and n.strip() for n in given):
        raise config.ConfigError(settings.path.name, "server.names", "a list of names, each host or host:port")
    return [n.strip().lower() for n in given]


def set_token(settings: config.Settings) -> str | None:
    """The token the person set: `AGENTLOOP_TOKEN`, else what the file `server.tokenFile` names
    holds (the settings keep its path, never the token); None for one made up at each start."""
    token = os.environ.get("AGENTLOOP_TOKEN")
    where = "AGENTLOOP_TOKEN"
    if not token:
        path = (settings.raw.get("server") or {}).get("tokenFile")
        if not path:
            return None
        where = "server.tokenFile"
        try:
            token = config.expand(path).read_text(encoding="utf-8")
        except OSError as error:
            raise config.ConfigError(settings.path.name, where, f"the file cannot be read ({type(error).__name__})") from None
    token = token.strip()
    # It goes into a cookie as it is: none of what a cookie's value cannot hold.
    if len(token) < MIN_TOKEN or not re.fullmatch(r"[A-Za-z0-9!#$%&'*+\-.^_`|~/=?@:]+", token):
        raise config.ConfigError(settings.path.name, where,
                                 f"a token of at least {MIN_TOKEN} characters, without spaces, quotes, commas, semicolons or backslashes")
    return token


class Server(ThreadingHTTPServer):
    daemon_threads = True

    # How long a wrong token waits for its answer, one at a time across the server.
    wrong_wait = 1.0

    def __init__(self, port: int = DEFAULT_PORT, token: str | None = None, the_runner: runner.Runner | None = None,
                 log: Callable[[str], None] | None = None, host: str = HOST, names: list[str] | None = None):
        self.token = token or secrets.token_urlsafe(32)
        # A token the person set is not printed: they have it already.
        self.token_set = token is not None
        self.host = host
        self.wide = host not in LOOPBACK
        self.names = names
        self.wrong_lock = threading.Lock()
        if ":" in host:
            self.address_family = socket.AF_INET6
        self.runner = the_runner or runner.Runner()
        self.log = log
        # The runner keeps the processes it started in a dict, so what changes a loop is done one
        # at a time for each loop, while a status, which only reads, waits for none of it: a kill
        # holds the lock for as long as the loop takes to end, and the whole page reads the status
        # of every loop. A change to the settings reads, checks and writes them under one lock.
        self.loop_locks: dict[str, threading.Lock] = {}
        self.locks_lock = threading.Lock()
        self.settings_lock = threading.Lock()
        # Everything asked to stop (item stop-everything): what was asked before this server began
        # ends the loops, and not the server. `ended` is the asking whose loops have all ended.
        self.began = time.time()
        self.ended: float | None = None
        self.asked = threading.Event()
        super().__init__((host, port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    @property
    def url(self) -> str:
        """The address to open the page at on this machine, with the token unless the person set
        it. A server on every interface is opened on loopback."""
        host = HOST if self.host in EVERYWHERE or self.host == "localhost" else self.host
        shown = f"[{host}]" if ":" in host else host
        return f"http://{shown}:{self.port}/" + ("" if self.token_set else f"?token={self.token}")

    def hosts(self) -> set[str] | None:
        """The Host headers let in; None for any, when listening widely with no names listed."""
        if not self.wide:
            return {f"127.0.0.1:{self.port}", f"localhost:{self.port}", f"[::1]:{self.port}"}
        if self.names is None:
            return None
        let = set()
        for name in self.names:
            let.add(name)
            # A name given without a port is reached on this one too, or through a proxy on the
            # scheme's own port.
            if not re.search(r":\d+$", name):
                let.add(f"{name}:{self.port}")
        return let

    @property
    def cookie(self) -> str:
        # Cookies are per host, not per port: two servers on one PC each keep their own.
        return f"agentloop-{self.port}"

    def loop_lock(self, name: str) -> threading.Lock:
        with self.locks_lock:
            return self.loop_locks.setdefault(name, threading.Lock())

    def stopping_all(self) -> dict | None:
        """What was asked of every loop at once, while some have yet to end or the server is to."""
        asked = runner.stop_all_asked()
        if asked is None or (asked["at"] == self.ended and not self._to_quit(asked)):
            return None
        return {"kill": bool(asked.get("kill")), "quit": self._to_quit(asked)}

    def _to_quit(self, asked: dict) -> bool:
        return bool(asked.get("quit")) and asked["at"] >= self.began

    def follow_stop_all(self, every: float = runner.SWEEP_EVERY) -> None:
        """Ends the loops when everything is asked to stop, from the page or by `agentloop quit`,
        and then the server when that was asked too. Runs until then, in a thread of its own."""
        clear = 0
        while True:
            self.asked.wait(every)
            self.asked.clear()
            asked = runner.stop_all_asked()
            if asked is None:
                continue
            if asked["at"] != self.ended:
                try:
                    left = self.runner.stop_all(asked)
                except (config.ConfigError, OSError) as error:
                    if self.log:
                        self.log(f"agentloop serve: the loops could not all be stopped: {type(error).__name__}")
                    continue
                # Seen ended twice: a loop may have been between two processes the first time.
                clear = 0 if left else clear + 1
                if clear < 2:
                    continue
                clear = 0
                self.ended = asked["at"]
            if self._to_quit(asked):
                self.shutdown()
                return

    def follow_halted(self, every: float = 60.0) -> None:
        """Marks in the tracker the items of loops that died without a word (`Runner.mark_halted`),
        in a thread of its own."""
        while True:
            time.sleep(every)
            try:
                self.runner.mark_halted()
            except (config.ConfigError, OSError, ValueError):
                pass  # Looked at again the next time.

    def close(self) -> None:
        """Ends the server. The loops go on: each is a process of its own."""
        self.shutdown()
        self.server_close()


# Routes: (method, pattern, handler's name). A pattern's groups are the handler's arguments.
ROUTES = [
    ("GET", r"/api/loops", "loops"),
    ("POST", r"/api/loops", "add_loop"),
    ("POST", r"/api/loops/from-tracker", "add_from_tracker"),
    ("PUT", r"/api/loop-tree", "put_loop_tree"),
    ("POST", r"/api/definition", "read_definition"),
    ("POST", r"/api/clone", "clone"),
    ("POST", r"/api/keys", "save_key"),
    ("GET", r"/api/loops/([^/]+)", "get_loop"),
    ("PUT", r"/api/loops/([^/]+)", "put_loop"),
    ("DELETE", r"/api/loops/([^/]+)", "delete_loop"),
    ("POST", r"/api/loops/([^/]+)/start", "start"),
    ("POST", r"/api/loops/([^/]+)/stop", "stop"),
    ("POST", r"/api/loops/([^/]+)/kill", "kill"),
    ("POST", r"/api/loops/([^/]+)/give-back", "give_back"),
    ("POST", r"/api/loops/([^/]+)/auto-start", "auto_start"),
    ("POST", r"/api/loops/([^/]+)/accept-definition", "accept_definition"),
    ("POST", r"/api/loops/([^/]+)/read-definition", "read_loop_definition"),
    ("POST", r"/api/loops/([^/]+)/setup", "setup_again"),
    ("POST", r"/api/loops/([^/]+)/clone", "clone_for_loop"),
    ("GET", r"/api/loops/([^/]+)/tags", "loop_tags"),
    ("POST", r"/api/stop-all", "stop_all"),
    ("POST", r"/api/stop-all/stay", "stay"),
    ("POST", r"/api/output", "output"),
    ("GET", r"/api/settings", "get_settings"),
    ("PUT", r"/api/settings", "put_settings"),
    ("GET", r"/api/accounts", "get_accounts"),
    ("POST", r"/api/accounts", "add_account"),
    ("POST", r"/api/accounts/default", "default_account"),
    ("GET", r"/api/usage", "get_usage"),
    ("GET", r"/api/opencode-models", "get_opencode_models"),
    ("GET", r"/api/about", "about"),
    ("POST", r"/api/accounts/([^/]+)/approve-limit", "approve_limit"),
    ("POST", r"/api/accounts/([^/]+)/check-usage", "check_usage"),
]


def account_usage(account: config.Account) -> dict | None:
    """An account's last usage as the page shows it: when it was reported, what, and its line; and
    the limit of its own it is past, if any, and its approvals (item h87x)."""
    last = accounts.last_usage(account.name)
    its = engine.of(account)
    name = its.account_name(its.account(account))
    if not last:
        if its.per_use(account):
            return {"at": None, "rate": None, "line": usage.per_use_line(name)}
        return None
    over = accounts.over_limit(account)
    now = time.time()
    return {"at": last[0], "rate": last[1], "line": usage.usage_line(last[1], name),
            "resets": usage.usage_resets(last[1]),
            "over": dataclasses.asdict(over) | {"name": usage.window_name(over.window)} if over else None,
            "approved": {k: v for k, v in accounts.approvals(account.name).items() if v > now}}


class Handler(BaseHTTPRequestHandler):
    server: Server
    server_version = "agentloop"
    sys_version = ""

    def do_GET(self) -> None:
        self._handle("GET")

    def do_POST(self) -> None:
        self._handle("POST")

    def do_PUT(self) -> None:
        self._handle("PUT")

    def do_DELETE(self) -> None:
        self._handle("DELETE")

    # The log names the path, never the query: the token is in it.
    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        if self.server.log:
            self.server.log(f"{self.command} {urlsplit(self.path).path} {int(code) if str(code).isdigit() else code}")

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _handle(self, method: str) -> None:
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        try:
            self._admit(method, path, parse_qs(parts.query))
            if path.startswith("/api/"):
                self._route(method, path)
            elif method == "GET":
                self._static(path)
            else:
                raise Refused(HTTPStatus.METHOD_NOT_ALLOWED, "Not allowed here.")
        except _Answered:
            pass
        except Refused as refused:
            self._json({"error": str(refused), **refused.more}, refused.status)
        except definition.Refusals as refused:
            # Each field wrong at once, for the form to mark them all (item loop-from-url).
            self._json({"error": "\n".join(str(p) for p in refused.problems), "where": refused.where, "field": refused.field,
                        "problems": [{"field": p.field, "message": p.message} for p in refused.problems]},
                       HTTPStatus.BAD_REQUEST)
        except config.ConfigError as error:
            self._json({"error": str(error), "where": error.where, "field": error.field}, HTTPStatus.BAD_REQUEST)
        except definition.Unreachable as error:
            # Its text names the exception's type only, never the address.
            self._json({"error": f"The tracker's server: {error}."}, HTTPStatus.BAD_GATEWAY)
        except runner.RunnerError as error:
            self._json({"error": str(error)}, HTTPStatus.CONFLICT)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as error:
            # The type alone: an exception's text can name a path or a value of the settings.
            self._json({"error": f"The server failed ({type(error).__name__})."}, HTTPStatus.INTERNAL_SERVER_ERROR)

    # Who may reach it

    def _admit(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        host = self.headers.get("Host", "").lower()
        hosts = self.server.hosts()
        if hosts is not None and host not in hosts:
            raise Refused(HTTPStatus.FORBIDDEN, "Not this server's address.")
        origin = self.headers.get("Origin")
        if origin is not None and not self._our_origin(origin, host, hosts):
            raise Refused(HTTPStatus.FORBIDDEN, "Requests from another site are refused.")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Refused(HTTPStatus.FORBIDDEN, "Requests from another site are refused.")
        if method in CHANGES and self.headers.get_content_type() != "application/json":
            raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "A change is sent as application/json.")
        given = query.get("token", [None])[0]
        if method == "GET" and path == "/" and given is not None:
            # The token for a cookie, and the address without it, so that it stays out of the
            # browser's history and the address bar.
            self._check(given)
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Set-Cookie", self._cookie_line())
            self.send_header("Location", "/")
            self.send_header("Content-Length", "0")
            self._common_headers()
            self.end_headers()
            raise _Answered()
        if method == "POST" and path == "/api/signin":
            self._check(self._body().get("token"))
            self.send_response(HTTPStatus.OK)
            self.send_header("Set-Cookie", self._cookie_line())
            body = b"{}"
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._common_headers()
            self.end_headers()
            self.wfile.write(body)
            raise _Answered()
        if method == "GET" and path in PUBLIC:
            return
        token = self._token()
        if method == "GET" and path in ("/", "/index.html") and not (token is not None and self._same(token)):
            # Not signed in, or with the cookie of a token since changed: to the form, which takes
            # the token the person set or the one printed.
            if token is not None:
                self._wait_wrong()
            self.send_response(HTTPStatus.SEE_OTHER)
            self.send_header("Location", "/signin.html")
            self.send_header("Content-Length", "0")
            self._common_headers()
            self.end_headers()
            raise _Answered()
        self._check(token)

    def _our_origin(self, origin: str, host: str, hosts: set[str] | None) -> bool:
        """Whether the request comes from this server's own page."""
        parts = urlsplit(origin.lower())
        if parts.scheme not in (("http", "https") if self.server.wide else ("http",)):
            return False
        if hosts is not None:
            return parts.netloc in hosts
        # Any name, so the page's own is the one the browser asked for: the Host, or the one a proxy
        # was asked for and passes on, having put its own upstream address in the Host.
        forwarded = self.headers.get("X-Forwarded-Host", "").split(",")[0].strip().lower()
        return bool(parts.netloc) and parts.netloc in (host, forwarded)

    def _check(self, token: Any) -> None:
        """Refuses a request without the token, and answers a wrong one only after a wait, one at a
        time across the server, so that it cannot be guessed quickly from the network."""
        if isinstance(token, str) and self._same(token):
            return
        if token is not None:
            self._wait_wrong()
        raise Refused(HTTPStatus.UNAUTHORIZED, "Sign in with the token: the one you set, or the one agentloop serve printed.")

    def _wait_wrong(self) -> None:
        with self.server.wrong_lock:
            time.sleep(self.server.wrong_wait)

    def _cookie_line(self) -> str:
        # Secure when the page was served over HTTPS by a proxy in front of this server, which says
        # so: the header can only keep the person's own cookie off plain HTTP, so it is trusted.
        secure = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower() == "https"
        return f"{self.server.cookie}={self.server.token}; HttpOnly; SameSite=Strict; Path=/" + ("; Secure" if secure else "")

    def _token(self) -> str | None:
        bearer = self.headers.get("Authorization", "")
        if bearer.startswith("Bearer "):
            return bearer[len("Bearer "):]
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        morsel = cookies.get(self.server.cookie)
        return morsel.value if morsel else None

    def _same(self, token: str | None) -> bool:
        return token is not None and hmac.compare_digest(token.encode(), self.server.token.encode())

    # Answers

    def _common_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")

    def _send(self, body: bytes, content_type: str, status: int = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        self._send(json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Refused(HTTPStatus.BAD_REQUEST, "No length to the request.") from None
        if length > MAX_BODY:
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The request is too large.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise Refused(HTTPStatus.BAD_REQUEST, "The request is not JSON.") from None
        if not isinstance(data, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, "The request is a JSON object.")
        return data

    def _static(self, path: str) -> None:
        name = "index.html" if path == "/" else path.lstrip("/")
        target = (PAGE / name).resolve()
        if not target.is_relative_to(PAGE) or not target.is_file():
            raise Refused(HTTPStatus.NOT_FOUND, "No such page.")
        self._send(target.read_bytes(), TYPES.get(target.suffix.lower(), "application/octet-stream"))

    def _route(self, method: str, path: str) -> None:
        allowed = False
        for verb, pattern, name in ROUTES:
            match = re.fullmatch(pattern, path)
            if match:
                if verb == method:
                    getattr(self, f"route_{name}")(*match.groups())
                    return
                allowed = True
        if allowed:
            raise Refused(HTTPStatus.METHOD_NOT_ALLOWED, f"{method} is not allowed on {path}.")
        raise Refused(HTTPStatus.NOT_FOUND, f"No such route: {path}.")

    # The settings, changed under the server's lock and only from the version the page read

    def _change_settings(self, change: Callable[[dict], None], expected: str | None = None) -> config.Settings:
        path = config.paths().settings
        with self.server.settings_lock:
            if expected is not None and expected != version(path):
                raise Refused(HTTPStatus.CONFLICT, "The settings were changed since they were read; read them again.",
                              version=version(path))
            settings = config.load_settings(path)
            raw = json.loads(json.dumps(settings.raw))
            change(raw)
            return config.save_settings(raw, path)

    # Loops

    def _loop_dict(self, machine: config.Machine, found: config.Loop) -> dict:
        # A loop on a tracker shows the definition it last read: the page never waits on the
        # server, and the loop reads it again when it starts (item doc-read).
        folder = loop_mod.loop_dir(found.project, found.name)
        loaded = definition.project_for(machine, found, folder, read=False)
        project = loaded.project
        status = self.server.runner.status(found.name)
        # A change to the definition, to show: waiting to be accepted, or used at once and not yet
        # dismissed (item doc-change). What it places is asked for before it is accepted.
        changed = definition.change(folder, found.tracker)
        waiting = definition.pending(folder, found.tracker) if changed and changed["pending"] else None
        placing = definition.project(found.tracker, waiting["definition"]) if waiting else project
        return {
            "name": found.name,
            "project": found.project,
            "worker": found.worker,
            "like": found.like,
            "repos": found.repos,
            "places": found.places,
            "settings": found.settings,
            "effective": config.loop_settings(machine, found, project),
            # What a choice in its rows of `work` gets where it names no model or effort.
            "fills": work.fills(project.settings if project else None),
            "tracker": {"server": found.tracker},
            # The host of the server the loop reaches its tracker on, when it is its own and not
            # its worker's (item loop-from-url); null for the worker's.
            "server": urlsplit(str(found.overseer["server"])).netloc or str(found.overseer["server"]) if found.overseer else None,
            "definitionRead": loaded.read_at,
            "about": project.about if project else {},
            # What the loop places, as its definition last read names them; null before it has
            # read one.
            # And where each repository can be cloned from, and the folder clones are offered under
            # (item copied-loop-waits-needs-clone).
            "definition": {"repos": placing.repos, "places": placing.places,
                           "addresses": {entry["name"]: {"url": clones.without_credentials(entry["url"]), "branch": entry.get("branch", "")}
                                         for entry in placing.raw["repos"] if entry.get("url")},
                           "clones": clones.base(found.project).as_posix()} if placing else None,
            "definitionChange": changed,
            "acceptDefinition": config.accept_mode(machine, found),
            # The project's setup script, as the accepted definition names it for this system, and
            # how its last run went (item project-setup).
            "setup": setup.state(found.project, config.setup_tool(project.raw) if project else None,
                                 config.setup_mode(machine, found)),
            "status": status.as_dict(),
            "missing": self._missing(machine, found, placing),
        }

    def _missing(self, machine: config.Machine, found: config.Loop, project: config.Project | None) -> list[dict]:
        """What keeps the loop from starting, each with its field, judged as the loop judges it
        (config.place_repos), for the page to ask for before it starts it. A loop on a tracker
        that has not read its definition yet is judged on its worker alone."""
        problems: list[config.ConfigError] = []
        if project is not None:
            try:
                config.check_system(project)
            except config.ConfigError as error:
                problems.append(error)
        worker = machine.settings.worker(found.worker)
        overseer = config.overseer_for(machine.settings, found)
        if worker is None:
            problems.append(config.ConfigError(f'loop "{found.name}"', "worker", f"no worker named {found.worker}"))
        elif found.overseer and not config.expand(found.overseer["keyFile"]).is_file():
            problems.append(config.ConfigError(f'loop "{found.name}"', "overseer.keyFile",
                                               f"{found.project}'s tracker is on a server, and the loop's key file is not there"))
        elif not (overseer and config.expand(overseer["keyFile"]).is_file()):
            # As loop.Run refuses it; the key file is looked for, never read.
            problems.append(config.ConfigError(f'loop "{found.name}"', "worker",
                                               f"{found.project}'s tracker is on a server, and {worker.name} names no file holding the agents' key"))
        if worker is not None and not worker.accounts:
            problems.append(config.ConfigError(f'loop "{found.name}"', "worker", f"{worker.name} has no accounts to run a session on"))
        if project is None:
            return [{"field": p.field, "message": p.message} for p in problems]
        try:
            problems += config.missing(found, project, runner.remembered_top)
        except config.ConfigError as error:
            problems.append(error)
        return [{"field": p.field, "message": p.message} for p in problems]

    def _machine_loop(self, name: str) -> tuple[config.Machine, config.Loop]:
        machine = config.load_machine()
        found = machine.settings.loop(name)
        if found is None:
            raise Refused(HTTPStatus.NOT_FOUND, f"No loop named {name}.")
        return machine, found

    def route_loops(self) -> None:
        machine = config.load_machine()
        self._json({"version": version(machine.settings.path),
                    "loops": [self._loop_dict(machine, found) for found in machine.settings.loops],
                    "tree": machine.settings.loop_tree,
                    "loginStart": self._login_start(),
                    "stopAll": self.server.stopping_all()})

    def route_put_loop_tree(self) -> None:
        """The order and the groups the page shows the loops in (item loop-tree), whole, and only
        from the version the page read."""
        body = self._body()
        if not isinstance(body.get("version"), str) or not isinstance(body.get("tree"), list):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"version": ..., "tree": [...]}.')
        settings = self._change_settings(lambda raw: raw.update(loopTree=body["tree"]), body["version"])
        self._json({"version": version(settings.path), "tree": settings.loop_tree})

    @staticmethod
    def _login_start() -> dict:
        """Whether serve starts at login here (item loginstart), which the note on loops waiting
        to come back names when it does not; `supported` is false where it cannot, as in a
        container."""
        try:
            found = loginstart.status()
        except OSError:
            return {"on": False, "supported": False}
        return {"on": found.on, "supported": found.unsupported is None}

    def route_get_loop(self, name: str) -> None:
        machine, found = self._machine_loop(name)
        self._json(self._loop_dict(machine, found))

    def route_add_loop(self) -> None:
        body = self._body()
        new = body.get("loop")
        if not isinstance(new, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"loop": {...}}.')
        self._change_settings(lambda raw: raw.setdefault("loops", []).append(new), body.get("version"))
        self.route_get_loop(new["name"])

    def _tracker_form(self) -> dict:
        body = self._body()
        for key in ("address", "worker"):
            if not isinstance(body.get(key), str):
                raise config.ConfigError(definition.NEW, key, "missing")
        if body.get("keyFile") is not None and not isinstance(body["keyFile"], str):
            raise config.ConfigError(definition.NEW, "keyFile", "the key file's path")
        return body

    def route_read_definition(self) -> None:
        """The definition a tracker's address leads to, for the form adding a loop from it to show
        and ask for its paths (item loop-from-url). Nothing is written."""
        body = self._tracker_form()
        self._json(definition.preview(config.load_settings(), body["address"], body.get("keyFile"), body["worker"]))

    def route_clone(self) -> None:
        """A repository of the tracker's definition cloned into the folder the form gives it, or
        that folder used as it is when it is a clone of it already (item clone):
        {"address", "keyFile", "worker", "repo", "folder"}, answered {"folder", "cloned"}."""
        body = self._tracker_form()
        for key in ("repo", "folder"):
            if not isinstance(body.get(key), str):
                raise config.ConfigError(definition.NEW, key, "missing")
        self._json(definition.clone(config.load_settings(), body["address"], body.get("keyFile"), body["worker"],
                                    body["repo"], body["folder"]))

    def route_clone_for_loop(self, name: str) -> None:
        """A repository cloned for a loop there is, or for the copy of it being made: {"repo",
        "folder"}, answered as `route_clone` answers. Nothing is changed in the settings: the form
        saves the folder."""
        body = self._body()
        for key in ("repo", "folder"):
            if not isinstance(body.get(key), str):
                raise config.ConfigError(f'loop "{name}"', key, "missing")
        machine, found = self._machine_loop(name)
        self._json(definition.clone_for(machine.settings, found, body["repo"], body["folder"]))

    def route_save_key(self) -> None:
        """A pasted key checked against its server and written to a file only this person can read
        (item paste-key): {"key", "server"}, or {"key", "address", "worker"} for the server a loop
        added from that address would reach. Answers the account and the file's path, never the key."""
        body = self._body()
        if not isinstance(body.get("key"), str):
            raise config.ConfigError(keys.WHERE, "key", "missing")
        if isinstance(body.get("server"), str) and body["server"].strip():
            server = body["server"].strip()
        elif isinstance(body.get("address"), str):
            server = keys.server_for(config.load_settings(), body["address"], str(body.get("worker") or ""))
        else:
            raise config.ConfigError(keys.WHERE, "server", "the server the key is for")
        try:
            account, path = keys.save(server, body["key"])
        except keys.PrivacyError as error:
            raise Refused(HTTPStatus.INTERNAL_SERVER_ERROR, f"The key file could not be made private: {error}.") from None
        self._json({"account": account, "path": config.home_relative(path)})

    def route_add_from_tracker(self) -> None:
        """A loop on a tracker added from its address, checked whole before it is saved (item
        loop-from-url)."""
        body = self._tracker_form()
        for key in ("repos", "places", "settings"):
            if body.get(key) is not None and not isinstance(body[key], dict):
                raise config.ConfigError(definition.NEW, key, "an object")
        expected = body.get("version")

        def save(new: dict) -> None:
            self._change_settings(lambda raw: raw.setdefault("loops", []).append(new), expected)

        new = definition.add(config.load_settings(), name=body.get("name") or "", address=body["address"],
                             key_file=body.get("keyFile"), worker=body["worker"], repos=body.get("repos") or {},
                             places=body.get("places") or {}, run_settings=body.get("settings") or None, save=save)
        self.route_get_loop(new["name"])

    def route_put_loop(self, name: str) -> None:
        body = self._body()
        new = body.get("loop")
        if not isinstance(new, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"loop": {...}}.')

        def change(raw: dict) -> None:
            loops = raw.get("loops") or []
            index = next((i for i, l in enumerate(loops) if isinstance(l, dict) and l.get("name") == name), None)
            if index is None:
                raise Refused(HTTPStatus.NOT_FOUND, f"No loop named {name}.")
            if new.get("name", name) != name:
                self._refuse_copied(name, "renamed")
                with self.server.loop_lock(name):
                    if self.server.runner.status(name).alive:
                        raise Refused(HTTPStatus.CONFLICT, f"{name} is running; it is renamed once it has stopped.")
            loops[index] = new
            if raw.get("loopTree") and isinstance(new.get("name"), str):
                raw["loopTree"] = config.renamed_tree(raw["loopTree"], name, new["name"])

        self._change_settings(change, body.get("version"))
        self.route_get_loop(new.get("name", name))

    def route_delete_loop(self, name: str) -> None:
        body = self._body()

        def change(raw: dict) -> None:
            loops = raw.get("loops") or []
            if not any(isinstance(l, dict) and l.get("name") == name for l in loops):
                raise Refused(HTTPStatus.NOT_FOUND, f"No loop named {name}.")
            self._refuse_copied(name, "deleted")
            with self.server.loop_lock(name):
                status = self.server.runner.status(name)
                if status.alive:
                    raise Refused(HTTPStatus.CONFLICT, f"{name} is running; it is deleted once it has stopped.")
                if status.cutOff:
                    raise Refused(HTTPStatus.CONFLICT, f"{name} still has {status.cutOff['item']}, unfinished: hand it over or discard its work first, "
                                  "in the menu beside Start.")
            raw["loops"] = [l for l in loops if not (isinstance(l, dict) and l.get("name") == name)]
            if raw.get("loopTree"):
                # Else a later loop of the same name would come up in the old one's place.
                raw["loopTree"] = config.known_tree(raw["loopTree"], [l["name"] for l in raw["loops"]])

        self._change_settings(change, body.get("version"))
        self._json({"deleted": name})

    def _refuse_copied(self, name: str, done: str) -> None:
        # The copies would name a loop that is not there: said here, with their names, rather than
        # as the settings' own refusal of each copy's `like`.
        copies = config.load_settings().copies(name)
        if copies:
            raise Refused(HTTPStatus.CONFLICT, f"{name} cannot be {done}: {', '.join(copies)} "
                          f"{'is a copy' if len(copies) == 1 else 'are copies'} of it. Delete them first, or make them loops of their own.")

    def _fresh(self) -> bool | None:
        """What a start or a kill says of the session cut off (item start-afresh): true for a new
        one in its place, false to carry it on, None where it says nothing."""
        fresh = self._body().get("fresh")
        if fresh is not None and not isinstance(fresh, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "fresh is true or false.")
        return fresh

    def route_stop_all(self) -> None:
        """Every loop stopped, or killed, and then the server ended when `quit` (item
        stop-everything): asked here, and done by `follow_stop_all`."""
        given = self._body()
        kill, leave = given.get("kill", False), given.get("quit", False)
        if not isinstance(kill, bool) or not isinstance(leave, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "kill and quit are true or false.")
        runner.ask_stop_all(kill=kill, quit=leave)
        self.server.asked.set()
        self._json({"stopAll": self.server.stopping_all()})

    def route_stay(self) -> None:
        self._body()
        runner.stay_open()
        self._json({"stopAll": self.server.stopping_all()})

    def _not_quitting(self) -> None:
        if (self.server.stopping_all() or {}).get("quit"):
            raise Refused(HTTPStatus.CONFLICT, "AgentLoop is closing: choose Keep it open first.")

    def route_start(self, name: str) -> None:
        self._not_quitting()
        fresh = self._fresh()
        with self.server.loop_lock(name):
            self._json(self.server.runner.start(name, fresh=fresh).as_dict())

    def route_stop(self, name: str) -> None:
        self._body()
        with self.server.loop_lock(name):
            self._json(self.server.runner.stop(name).as_dict())

    def route_kill(self, name: str) -> None:
        fresh = bool(self._fresh())
        with self.server.loop_lock(name):
            killed = self.server.runner.kill(name, fresh=fresh)
        self._json(dataclasses.asdict(killed))

    def route_give_back(self, name: str) -> None:
        """The page's Hand over, or Discard, of the unfinished item of a loop that is stopped (item held-items)."""
        discard = self._body().get("discard", False)
        if not isinstance(discard, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, "discard is true or false.")
        with self.server.loop_lock(name):
            given = self.server.runner.give_back(name, discard=discard)
        self._json(dataclasses.asdict(given))

    def route_auto_start(self, name: str) -> None:
        """The page's toggle: one setting of one loop, read by the loop itself if it is running
        (`Run._auto_start`), so with no version to match and no stop asked of it."""
        on = self._body().get("on")
        if not isinstance(on, bool):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"on": true} or {"on": false}.')

        def change(raw: dict) -> None:
            found = next((l for l in raw.get("loops") or [] if isinstance(l, dict) and l.get("name") == name), None)
            if found is None:
                raise Refused(HTTPStatus.NOT_FOUND, f"No loop named {name}.")
            found["settings"] = {**(found.get("settings") or {}), "autoStart": on}

        self._change_settings(change)
        self.route_get_loop(name)

    def route_accept_definition(self, name: str) -> None:
        """The page's Accept, or Dismiss: as `agentloop accept` does. A loop that is running sees
        the files and goes on, so nothing is asked of it here."""
        self._body()
        _, found = self._machine_loop(name)
        definition.accept(loop_mod.loop_dir(found.project, found.name), found.tracker)
        self.route_get_loop(name)

    def route_read_loop_definition(self, name: str) -> None:
        """The page's Start, and its Read definition again: the loop's definition read from the
        server and settled against its copy, as a start would, so that a copy it cannot start on -
        `systems` set wrong, then put right on the server - does not keep it from starting (item
        4rw6). A loop that is running reads it itself between sessions, and is left to."""
        self._body()
        machine, found = self._machine_loop(name)
        with self.server.loop_lock(name):
            if not self.server.runner.status(name).alive:
                definition.refresh(machine, found, loop_mod.loop_dir(found.project, found.name))
        self.route_get_loop(name)

    def route_loop_tags(self, name: str) -> None:
        """The tags of the loop's tracker, `{"tags": {tag: its name}}`, for the page's form to offer
        in accountTags (item account-tag-rules). On its own, as it waits on the tracker's server,
        which the list of loops never does."""
        machine, found = self._machine_loop(name)
        tags = loop_mod.project_tags(machine, found)
        if tags is None:
            raise Refused(HTTPStatus.BAD_GATEWAY, "The tracker's tags could not be read.")
        self._json({"tags": tags})

    def route_setup_again(self, name: str) -> None:
        """The page's Rerun setup: the setup's last run forgotten, so that a loop that is running
        runs the script before its next session; one that is stopped is started to run it alone,
        and ends (item project-setup)."""
        self._not_quitting()
        self._body()
        machine, found = self._machine_loop(name)
        loaded = definition.project_for(machine, found, loop_mod.loop_dir(found.project, found.name), read=False)
        if loaded.project is None or config.setup_tool(loaded.project.raw) is None:
            raise Refused(HTTPStatus.BAD_REQUEST, f"{found.project}'s definition names no setup script for this system.")
        if config.setup_mode(machine, found) == "off":
            raise Refused(HTTPStatus.BAD_REQUEST, f"{name} has setup off; set it to auto in the loop's settings first.")
        with self.server.loop_lock(name):
            setup.forget(found.project)
            if not self.server.runner.status(name).alive:
                self.server.runner.start(name, setup=True)
        self.route_get_loop(name)

    def route_output(self) -> None:
        """What the loops print and how they stand, for all the page's panes in one short request:
        a stream for each would hold a connection for as long as its pane is open, and a browser
        has six for a host, all tabs together, so that six panes left it none to send anything
        else on, a reload included (item slow-ui). `{"loops": {name: id or null}}` is answered
        with, for each loop still there, the whole lines since `id`, the id to go on from, its
        status, and `reset` when a new run's output begins."""
        asked = self._body().get("loops")
        if not isinstance(asked, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"loops": {name: id or null}}.')
        loops = {}
        for name, last in asked.items():
            try:
                loops[name] = self._output(name, last)
            except runner.RunnerError:
                # Deleted while its pane was open: the other panes still want theirs.
                continue
        self._json({"loops": loops})

    def _output(self, name: str, last: Any) -> dict:
        path = runner.output_path(name)
        # An id is `<file>:<offset>`: a browser coming back after a new run began is given the new
        # run's output from the top, however long it is by then.
        file_id: int | None = None
        offset = 0
        said = re.fullmatch(r"(\d+):(\d+)", last) if isinstance(last, str) else None
        if said:
            file_id, offset = int(said.group(1)), int(said.group(2))
        reset = False
        identity, text, offset_after = read_output(path, offset)
        if (file_id is not None and identity is not None and identity != file_id) or offset_after < offset:
            # Another file: a new run moved the last one's output aside.
            reset = True
            identity, text, offset_after = read_output(path, 0)
        if identity is not None:
            file_id = identity
        return {"text": text, "reset": reset, "id": None if file_id is None else f"{file_id}:{offset_after}",
                "status": self.server.runner.status(name).as_dict()}

    # Settings

    def route_get_settings(self) -> None:
        path = config.paths().settings
        with self.server.settings_lock:
            settings = config.load_settings(path)
            # The app's own run settings too, beneath every layer: the page says where a value is from.
            # And the Codex models a choice on Codex is offered (item codex-models), and what one that
            # names no model or effort gets, where the project says nothing of it.
            self._json({"version": version(path), "settings": settings.raw, "appDefaults": config.DEFAULTS,
                        "codexModels": engine.CODEX_MODELS, "fills": work.fills(None), **self._format(settings)})

    @staticmethod
    def _format(settings: config.Settings) -> dict:
        """Whether the file is still of the format before this one, which the first save writes anew,
        and where that save keeps it (config.save_settings), for the page to say before it saves."""
        return {"converted": settings.converted,
                "keptAs": config.home_relative(settings.path.with_name(config.OLD_COPY)) if settings.converted else None}

    def route_put_settings(self) -> None:
        body = self._body()
        new = body.get("settings")
        if not isinstance(new, dict) or not isinstance(body.get("version"), str):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"version": ..., "settings": {...}}.')

        def change(raw: dict) -> None:
            raw.clear()
            raw.update(new)

        settings = self._change_settings(change, body["version"])
        self._json({"version": version(settings.path), "settings": settings.raw, **self._format(settings)})

    # Accounts

    def route_get_accounts(self) -> None:
        """The accounts, each with its login as its program says it, and apart from them the workers."""
        settings = config.load_settings()

        def login(account: config.Account) -> dict:
            its = engine.of(account)
            try:
                program = its.find_program(its.setting(settings))
            except session.SessionError:
                return dataclasses.asdict(engine.Login("unknown", its.name, detail=f"{its.name} was not found"))
            return dataclasses.asdict(dataclasses.replace(its.status(program, its.account(account), sign_in=account.sign_in),
                                                          trouble=signin.trouble(settings, account)))

        # Each program answers in a second or two for each account, so all are asked at once.
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(settings.accounts))) as pool:
            logins = list(pool.map(login, settings.accounts))
        listed = []
        for account, said in zip(settings.accounts, logins):
            its = engine.of(account)
            listed.append({
                "name": account.name,
                "engine": its.name,
                "claude": account.claude,
                "codex": account.codex,
                "opencode": account.opencode,
                "workers": [w.name for w in settings.workers if account.name in w.accounts],
                "login": {**said, "line": engine.Login(**said).line()},
                # How it signs in, naming a secret's variable and never the secret.
                "signIn": its.sign_in_line(its.account(account), account.sign_in),
                "loginCommand": signin.how(account),
                # Why a pick passes it over whatever its usage, when it does (choose.no_sign_in).
                "unusable": choose.no_sign_in(account),
                "usage": account_usage(account),
            })
        default = settings.default_worker
        workers = [{
            "name": worker.name,
            "overseer": worker.overseer,
            "manager": worker.manager,
            "assignedOnly": worker.assigned_only,
            "accounts": worker.accounts,
            "default": default is not None and worker.name == default.name,
        } for worker in settings.workers]
        found = [{"name": f.name, "engine": its.name, its.name: f.account}
                 for its in engine.ENGINES.values() for f in its.found(settings.accounts)]
        self._json({"version": version(settings.path), "accounts": listed, "workers": workers, "found": found})

    def route_get_usage(self) -> None:
        """Each account's last usage alone, read from its file and never from claude, so that the page
        can ask for it as often as it polls."""
        settings = config.load_settings()
        self._json({"accounts": {account.name: account_usage(account) for account in settings.accounts}})

    def route_get_opencode_models(self) -> None:
        """The models OpenCode Go has, for the page to offer in an OpenCode Go route (item opencode-go),
        asked for apart from the settings, which are not to wait for an answer from the net. None
        while no account is on it: nothing is asked of Go for a machine that does not use it."""
        used = any(engine.of(account) is engine.OPENCODE for account in config.load_settings().accounts)
        self._json({"models": opencode.models(engine.OPENCODE.base) if used else []})

    def route_about(self) -> None:
        """What this server runs, for the page's top bar (item ba7s): the build the server was
        started from, which a newer build made since does not change until it is started again."""
        self._json({**build.about(), "line": build.describe()})

    def route_approve_limit(self, name: str) -> None:
        """The page's Go on past the limit (item h87x): as `agentloop approve-limit`. The loops on
        the account read the approval between sessions, so nothing is asked of them here."""
        window = self._body().get("window")
        if window is not None and not isinstance(window, str):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"window": name} or {}.')
        account = config.load_settings().account(name)
        if account is None:
            raise Refused(HTTPStatus.NOT_FOUND, f"No account named {name}.")
        try:
            over = accounts.approve(account, window)
        except ValueError as error:
            raise Refused(HTTPStatus.CONFLICT, str(error)) from None
        self._json({"approved": over.window, "until": over.until(time.time()), "usage": account_usage(account)})

    def route_check_usage(self, name: str) -> None:
        """The page's Check usage now (item zxwv): as `agentloop check-usage`. It waits for the
        account's answer, up to `usage.PROBE_TIMEOUT`; the server answers other requests meanwhile.
        The loops paused on the account read the report it keeps as they poll."""
        settings = config.load_settings()
        account = settings.account(name)
        if account is None:
            raise Refused(HTTPStatus.NOT_FOUND, f"No account named {name}.")
        try:
            checked = accounts.check_usage(account, engine.of(account).setting(settings))
        except ValueError as error:
            raise Refused(HTTPStatus.CONFLICT, str(error)) from None
        self._json({"reported": checked.reported, "line": checked.line, "usage": account_usage(account)})

    def route_add_account(self) -> None:
        body = self._body()
        named = body.get("engine") or engine.CLAUDE.name
        its = engine.ENGINES.get(named) if isinstance(named, str) else None
        folder = body.get(its.name) if its else None
        if its is None or (folder is not None and not isinstance(folder, str)):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"claude": folder or null, "name": ...}, or {"engine": "codex", "codex": ...}, or the same with opencode.')
        name = body.get("name") or its.suggest_name(folder)
        if not isinstance(name, str):
            raise Refused(HTTPStatus.BAD_REQUEST, "An account's name is text.")
        worker = body.get("worker")
        if worker is not None and not isinstance(worker, str):
            raise Refused(HTTPStatus.BAD_REQUEST, "The worker it is added to is named as text.")
        with self.server.settings_lock:
            accounts.add_account(name, folder, its=its, worker=worker)
        self._json({"added": name})

    def route_default_account(self) -> None:
        body = self._body()
        name = body.get("worker")
        if not isinstance(name, str):
            raise Refused(HTTPStatus.BAD_REQUEST, 'Send {"worker": name}.')
        with self.server.settings_lock:
            accounts.set_default(name)
        self._json({"default": name})


def read_output(path: Path, offset: int) -> tuple[int | None, str, int]:
    """The output file's identity, what it holds from `offset` on up to its last whole line, and
    the offset after that, as `Runner.output` reads it; but from the one file the identity is of,
    so that a new run, which moves the last run's file aside, is told from more of the same."""
    try:
        with open(path, "rb") as f:
            identity = os.fstat(f.fileno()).st_ino or None
            size = f.seek(0, os.SEEK_END)
            if offset > size:
                return identity, "", 0
            f.seek(offset)
            data = f.read()
    except FileNotFoundError:
        return None, "", offset
    whole = data.rfind(b"\n") + 1
    return identity, data[:whole].decode("utf-8", errors="replace"), offset + whole


def serve(port: int | None = None, open_browser: bool = False, host: str | None = None,
          restart_loops: bool = True) -> int:
    """Serves the page until Ctrl-C or SIGTERM; the loops it started go on. With `restart_loops`,
    the default, the loops nobody ended are started again first (`restart_loops_left`): on every
    system, so that a machine restarted, or a container stopped, has its loops back once serve is
    (items docker-image, autoloops-start)."""
    settings = config.load_settings()
    host, port = address(settings, port, host)
    token = set_token(settings)
    try:
        server = Server(port, token=token, host=host, names=names(settings),
                        log=lambda line: print(line, file=sys.stderr, flush=True))
    except OSError as error:
        print(f"agentloop serve: the port could not be opened ({type(error).__name__}); is another server on it?", file=sys.stderr)
        return 1
    if server.wide:
        print(f"Listening on {host}, port {server.port}: anyone who can reach it is asked for the token.", flush=True)
    print(f"Serving the page at {server.url}" + (" - sign in with the token you set" if server.token_set else ""), flush=True)

    def restart() -> None:
        if restart_loops:
            restart_loops_left(server.runner)

    if cliupdate.enabled():
        # claude and codex first, while no session is on them (item brew-cli-updates).
        cliupdate.then(restart, lambda line: print(line, flush=True))
    else:
        restart()
    if open_browser:
        import webbrowser

        webbrowser.open(server.url)
    previous = _end_on_sigterm()
    threading.Thread(target=server.follow_stop_all, daemon=True).start()
    threading.Thread(target=server.follow_halted, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if previous is not None:
            signal.signal(signal.SIGTERM, previous)
        server.server_close()
        _say_left(server.runner)
    return 0


def _say_left(the_runner: runner.Runner) -> None:
    """The loops that go on without the page, and how to end them: closing it does not."""
    try:
        alive = [status.name for status in the_runner.statuses() if status.alive]
    except (config.ConfigError, OSError):
        return
    if alive:
        print(f"The page is closed. {len(alive)} loop{'' if len(alive) == 1 else 's'} still running: {', '.join(alive)}. "
              "To stop them too: agentloop quit", flush=True)
    else:
        print("AgentLoop has ended; no loop is running.", flush=True)


def restart_loops_left(the_runner: runner.Runner) -> list[str]:
    """Starts again each loop nobody ended (`Runner.come_back`), saying so and why, which the page
    shows on its row too; one that cannot start is said, kept for the page, and left. Its next start
    lets go of the item its last run had claimed, as after any loop that died."""
    started = []
    try:
        found = the_runner.come_back()
    except config.ConfigError as error:
        print(f"agentloop serve: no loop was started again: {error}", file=sys.stderr, flush=True)
        return started
    for name, why in found:
        try:
            the_runner.start(name, why=why)
        except (runner.RunnerError, config.ConfigError, OSError) as error:
            reason = str(error) if isinstance(error, (runner.RunnerError, config.ConfigError)) else type(error).__name__
            print(f"agentloop serve: {name} could not be started again ({why}): {reason}", file=sys.stderr, flush=True)
            try:
                the_runner.not_restarted(name, why, reason)
            except (runner.RunnerError, config.ConfigError, OSError):
                pass
            continue
        started.append(name)
        print(f"Started {name} again: {why}.", flush=True)
    return started


def _end_on_sigterm():
    """SIGTERM ends serve as Ctrl-C does: `docker stop` sends it, and a process with no handler for
    it that is the container's first - or is reached only through tini - would otherwise be waited
    for and then killed. The handler it replaced, or None where none can be set (not the main
    thread)."""
    if threading.current_thread() is not threading.main_thread():
        return None

    def interrupt(signum, frame):
        raise KeyboardInterrupt

    try:
        return signal.signal(signal.SIGTERM, interrupt)
    except (ValueError, OSError):
        return None
