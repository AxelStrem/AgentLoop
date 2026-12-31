"""Quick-add requests (item quick-add): the loop files an item from each entry of the template's
Inbox list. The check of the filing call's answer on its own; tracker.py's inbox, inbox-heard,
take and inbox-drop on a tracker served by overseer-server on loopback; and the loop's pass over
the requests, on a bare Run whose Claude calls are stubbed, as test_voice_limit's are, with its
tracker.py calls going to that server. Skipped where no overseer-server is found."""
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from agentloop import colours, config, engine, loop, session, voice

TOOL = Path(__file__).resolve().parents[1] / "src" / "agentloop" / "tools" / "tracker.py"
DOC = "agent/proj.os"
TYPED = "2026-11-29T10:00:00.123456+00:00"
RECORDED = "2026-11-29T11:00:00+00:00"
EMPTY_OLD = "2026-11-01T09:00:00+00:00"
SOUND = "sounds/proj/memo.webm"

TRACKER = r'''<projects/project_template.os/project> project (label="Proj") {
    - name = "Proj"
    - description = "A project for tests."
    - Items {
        - {
            - added = "2026-11-01T00:00:00+00:00"
            - handle = "alpha"
            - title = "The first item"
            - labels = "core"
        }
    }
    - History {
        - {
            - added = "2026-10-01T00:00:00+00:00"
            - handle = "button"
            - title = "An old item"
            - stage = "finished"
        }
    }
    - Labels {
        - {
            - tag = "core"
            - name = "core"
        }
        - {
            - tag = "ui"
            - name = "UI"
            - title = "The page"
            div About {
                - about = "The local web page and what it draws."
            }
        }
    }
    - Milestones {
        - {
            - tag = "v1"
            - name = "First release"
            - title = "What the first release holds"
            div About {
                - about = "Everything a first user needs."
            }
        }
    }
    - Inbox {
        - {
            - added = "2026-11-29T10:00:00.123456+00:00"
            - owner = "owner"
            - text = "Make the \"go\" button\nbigger"
        }
        - {
            - added = "2026-11-29T11:00:00+00:00"
            - owner = "owner"
            - text = "![transcribe](sounds/proj/memo.webm)"
        }
        - {
            - added = "2026-11-01T09:00:00+00:00"
            - owner = "owner"
            - text = ""
        }
    }
}
'''


# The parser of the filing call's answer

def parse(answer, taken=("alpha", "button"), labels=("core", "ui"), open_items=("alpha",), milestones=("v1",)):
    return voice.parse_filing(answer, taken=set(taken), labels=set(labels), open_items=set(open_items),
                              milestones=set(milestones))


def test_a_good_answer_is_read_fenced_or_not():
    plain = parse('{"handle": "go-size", "title": "Make the go button bigger", "labels": ["ui"], "parent": "alpha", "after": []}')
    assert plain == {"handle": "go-size", "title": "Make the go button bigger", "labels": ["ui"], "milestones": [],
                     "parent": "alpha", "after": []}
    fenced = parse('Here:\n```json\n{"handle": "go-size", "title": "T", "labels": "ui, core", "milestones": "v1", "parent": null}\n```')
    assert fenced["labels"] == ["ui", "core"] and fenced["milestones"] == ["v1"]
    assert fenced["parent"] is None and fenced["after"] == []


def test_a_taken_handle_is_numbered_until_it_is_free():
    assert parse('{"handle": "button", "title": "T"}')["handle"] == "button-2"
    assert parse('{"handle": "alpha", "title": "T"}', taken=("alpha", "alpha-2"))["handle"] == "alpha-3"


@pytest.mark.parametrize("answer,why", [
    ("no json here", "no JSON object"),
    ('{"handle": "x", "title": "T"', "no JSON object"),
    ('{"handle": "Not A Handle", "title": "T"}', "handle"),
    ('{"handle": "x", "title": ""}', "title"),
    ('{"handle": "x", "title": "T", "labels": ["nope"]}', "tags the project has not: nope"),
    ('{"handle": "x", "title": "T", "milestones": ["v9"]}', "milestones the project has not: v9"),
    ('{"handle": "x", "title": "T", "milestones": 3}', "not a list"),
    ('{"handle": "x", "title": "T", "parent": "button"}', "parent"),
    ('{"handle": "x", "title": "T", "after": ["button"]}', "not open: button"),
    ('{"handle": "x", "title": "T", "labels": 3}', "not a list"),
])
def test_a_bad_answer_is_refused_saying_why(answer, why):
    with pytest.raises(ValueError, match=why):
        parse(answer)


def test_the_filing_prompt_gives_the_tags_the_milestones_the_items_and_the_request():
    prompt = voice.filing_prompt(description="A project.",
                                 labels={"ui": {"name": "UI", "title": "The page", "about": "What it\n draws."},
                                         "core": {"name": "core", "about": ""}},
                                 milestones={"v1": {"name": "First release", "title": "", "about": "All a user needs."}},
                                 items=[{"handle": "alpha", "title": "The first", "labels": "core", "milestones": "v1",
                                         "parent": ""}],
                                 text="Make it bigger", author="owner")
    assert "- ui (UI): The page - What it draws." in prompt
    assert "- core (core)\n" in prompt
    assert "## Its milestones\n\n- v1 (First release): All a user needs." in prompt
    # The model is told to choose both itself, and how to answer with them.
    assert "milestones: choose yourself" in prompt and "labels: choose yourself" in prompt
    assert '"milestones": ["..."]' in prompt
    assert "- alpha | The first | core | v1 | -" in prompt
    assert prompt.rstrip().endswith("Make it bigger")


def test_the_filing_prompt_says_when_there_are_no_milestones():
    prompt = voice.filing_prompt(description="", labels={}, items=[], text="Do it", author="owner")
    assert "The project has no tags." in prompt and "The project has no milestones." in prompt


# A tracker on overseer-server

def _server_binary() -> str | None:
    named = os.environ.get("AGENTLOOP_OVERSEER_SERVER")
    if named and Path(named).is_file():
        return named
    return shutil.which("overseer-server")


@pytest.fixture
def served(tmp_path):
    """overseer-server on loopback, serving TRACKER as agent/proj.os with the recording beside it,
    to an account `agent` reached with a key - the environment tracker.py is run with."""
    binary = _server_binary()
    if not binary:
        # CI fetches the server (tests.yml); there a missing one is a broken run, not a skip, so
        # these tests cannot quietly stop running.
        if os.environ.get("CI"):
            pytest.fail("no overseer-server in CI: AGENTLOOP_OVERSEER_SERVER names no file")
        pytest.skip("no overseer-server: set AGENTLOOP_OVERSEER_SERVER")
    root = tmp_path / "root"
    (root / "agent" / "sounds" / "proj").mkdir(parents=True)
    (root / "agent" / "proj.os").write_text(TRACKER, encoding="utf-8")
    (root / "agent" / SOUND).write_bytes(b"\x1aE\xdf\xa3 not really a recording")
    key = "osk_quickaddtest"
    (tmp_path / "agent.key").write_text(key, encoding="utf-8")
    # Another account, `second`, that the tracker is not shared with until a test shares it.
    (tmp_path / "second.key").write_text("osk_secondtest", encoding="utf-8")
    (tmp_path / "service").write_text("service-token-for-tests", encoding="utf-8")
    (tmp_path / "accounts.json").write_text(json.dumps({"accounts": [
        {"username": "agent", "name": "Agent", "password": "x", "bot": True,
         "keys": [{"name": "tests", "hash": hashlib.sha256(key.encode()).hexdigest(), "made": "2026-01-01T00:00:00Z"}]},
        {"username": "second", "name": "Second", "password": "x", "bot": True,
         "keys": [{"name": "tests", "hash": hashlib.sha256(b"osk_secondtest").hexdigest(), "made": "2026-01-01T00:00:00Z"}]},
        {"username": "owner", "name": "Owner", "password": "x"}]}), encoding="utf-8")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = open(tmp_path / "server.log", "wb")
    child = subprocess.Popen([binary, "--root", str(root), "--bind", "127.0.0.1", "--port", str(port),
                              "--token-file", str(tmp_path / "service"), "--accounts", str(tmp_path / "accounts.json")],
                             stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(urllib.request.Request(f"{url}/account/me", headers={"Authorization": f"Bearer {key}"}), timeout=2)
                break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.1)
        else:
            pytest.fail("overseer-server did not start")
        env = {"OVERSEER_URL": url, "OVERSEER_KEY_FILE": str(tmp_path / "agent.key")}
        yield SimpleNamespace(root=root, env=env, doc=root / DOC, tmp=tmp_path)
    finally:
        child.terminate()
        child.wait(timeout=10)
        log.close()


def tool(served, *args, scratch=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("OVERSEER_", "AGENT"))}
    env.update(served.env, AGENT_SCRATCH=str(scratch or served.tmp / "scratch"))
    return subprocess.run([sys.executable, str(TOOL), "--doc", DOC, *args], capture_output=True, text=True,
                          encoding="utf-8", env=env)


def shown(served, handle):
    done = tool(served, "show", handle, "--json")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_inbox_lists_what_waits_and_next_names_it(served):
    done = tool(served, "inbox", "--fetch")
    assert done.returncode == 0, done.stderr
    listed = json.loads(done.stdout)
    assert [r["added"] for r in listed["requests"]] == [EMPTY_OLD, TYPED, RECORDED]
    typed = listed["requests"][1]
    assert typed["text"] == 'Make the "go" button\nbigger' and typed["owner"] == "owner" and typed["sounds"] == []
    recorded = listed["requests"][2]
    assert recorded["sounds"][0]["path"] == SOUND and Path(recorded["sounds"][0]["file"]).is_file()
    assert listed["requests"][0]["empty"] is True
    assert {"handle": "alpha", "title": "The first item", "labels": "core", "milestones": "", "parent": ""} in listed["items"]
    assert listed["milestones"] == {"v1": {"name": "First release", "title": "What the first release holds",
                                           "about": "Everything a first user needs."}}
    assert {"alpha", "button"} <= set(listed["taken"])
    nxt = json.loads(tool(served, "next").stdout)
    assert nxt["inbox"] == [EMPTY_OLD, TYPED, RECORDED]


def test_take_files_the_item_with_the_request_and_takes_it_off(served):
    done = tool(served, "take", TYPED, "go-size", "The go button is bigger", "--labels", "ui", "--milestones", "v1",
                "--parent", "alpha")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"handle": "go-size", "filed": True}
    item = shown(served, "go-size")
    assert item["owner"] == "owner" and item["parent"] == "alpha" and item["labels"] == "ui"
    assert item["milestones"] == "v1"
    assert "auto" not in (item.get("flags") or "")
    body = item["comments"][0]["body"]
    assert body == f'From the quick-add request of {TYPED}, by owner:\n\nMake the "go" button\nbigger'
    assert TYPED not in [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]]
    # Gone, so a second take is refused, and files nothing.
    again = tool(served, "take", TYPED, "other", "Other")
    assert again.returncode != 0 and "no quick-add request" in again.stderr


def test_take_of_a_request_filed_already_only_takes_it_off(served):
    # Another loop filed it, and was cut off before it took the request off the list.
    text = served.doc.read_text(encoding="utf-8")
    first = (f'            div Talk {{\n                list Comments {{\n                    - {{\n'
             f'                        - at = "2026-11-29T12:00:00+00:00"\n                        - author = "agent"\n'
             f'                        - body = "From the quick-add request of {TYPED}, by owner:\\n\\nMake it"\n'
             f'                    }}\n                }}\n            }}\n')
    text = text.replace('            - labels = "core"\n        }\n    }\n    - History',
                        '            - labels = "core"\n        }\n        - {\n            - added = "2026-11-29T12:00:00+00:00"\n'
                        '            - handle = "go-size"\n            - title = "Filed"\n' + first + '        }\n    }\n    - History', 1)
    served.doc.write_text(text, encoding="utf-8")
    time.sleep(0.3)
    done = tool(served, "take", TYPED, "go-size-again", "Again")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"handle": "go-size", "filed": False}
    assert tool(served, "show", "go-size-again").returncode != 0
    assert TYPED not in [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]]


def test_take_refuses_what_file_refuses_and_leaves_the_request(served):
    done = tool(served, "take", TYPED, "alpha", "Taken")
    assert done.returncode != 0 and "taken" in done.stderr
    done = tool(served, "take", TYPED, "fresh", "Fresh", "--labels", "nope")
    assert done.returncode != 0 and "no such tag" in done.stderr
    done = tool(served, "take", TYPED, "fresh", "Fresh", "--milestones", "v9")
    assert done.returncode != 0 and "no such milestone v9" in done.stderr and "v1" in done.stderr
    assert TYPED in [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]]


def test_inbox_heard_writes_the_transcript_into_the_request(served, tmp_path):
    words = tmp_path / "words.md"
    words.write_text("Make the go button bigger, @owner says.", encoding="utf-8")
    done = tool(served, "inbox-heard", RECORDED, SOUND, f"@{words.as_posix()}")
    assert done.returncode == 0, done.stderr
    recorded = next(r for r in json.loads(tool(served, "inbox").stdout)["requests"] if r["added"] == RECORDED)
    assert recorded["text"] == f"![transcribed]({SOUND})\n> Make the go button bigger, `@owner` says."
    assert recorded["sounds"] == []
    again = tool(served, "inbox-heard", RECORDED, SOUND, f"@{words.as_posix()}")
    assert again.returncode != 0 and "marked for transcription" in again.stderr


def test_inbox_drop_takes_only_an_empty_request_off(served):
    assert tool(served, "inbox-drop", TYPED).returncode != 0
    assert tool(served, "inbox-drop", EMPTY_OLD).returncode == 0
    assert [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]] == [TYPED, RECORDED]


def test_a_tracker_with_no_inbox_has_no_requests(served):
    text = served.doc.read_text(encoding="utf-8")
    start = text.index("    - Inbox {")
    served.doc.write_text(text[:start] + "}\n", encoding="utf-8")
    time.sleep(0.3)
    done = tool(served, "inbox")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"requests": []}
    assert "inbox" not in json.loads(tool(served, "next").stdout)


# The loop's pass

def answered(text: str) -> session.SessionResult:
    return session.SessionResult(final={"is_error": False, "result": text, "subtype": "success"},
                                 rate={"status": "allowed"}, model="claude-sonnet-5-5")


FILING = {TYPED: '{"handle": "go-size", "title": "The go button is bigger", "labels": ["ui"], "milestones": ["v1"], '
                 '"parent": "alpha"}',
          RECORDED: '{"handle": "spoken", "title": "A spoken request", "labels": [], "parent": null}'}


def bare_run(served, monkeypatch, *, transcribe=True, filing=None):
    """A Run with only what quick_add reads, its tracker.py calls going to the served tracker. The
    clean-up call answers with clear words; the filing call with `filing`'s answer for the request
    its prompt holds. Each prompt is kept in `run.prompts`."""
    run = object.__new__(loop.Run)
    folder = served.tmp / "loop"
    folder.mkdir()
    run.project = "proj"
    run.loop_dir = folder
    run.log_dir = folder
    run.status_file = folder / "status.json"
    run.stop_file = folder / "stop"
    run.kill_file = folder / "kill"
    run.status = {"state": "running"}
    run.settings = {**config.DEFAULTS, "transcribe": {"engine": "whisper" if transcribe else "off"}}
    run.lines = []
    run.out = run.lines.append
    run.paint = colours.plain
    run.killed = False
    run.variables = {}
    run.clock = SimpleNamespace(now=time.time, sleep=lambda seconds: None)
    run.inbox_failed = {}
    run.inbox_left = set()
    run.claimed = set()
    run.kept = set()
    run.requests_claimed = set()
    run.claims_file = loop.claims_path(folder)
    run.run_cost = 0.0
    run.started_at = "20261129-000000"
    run.program = "claude"
    run.tracker = DOC
    run.tracker_env = dict(served.env)
    run.overseer = None
    run.loop = SimpleNamespace(name="l", overseer=None)
    run.project_env = {}
    run.on_start = None
    run.project_def = SimpleNamespace(description="A project for tests.")
    run.worker = SimpleNamespace(name="acct", claude=None, routes={}, prices={}, sign_in=None, sign_in_kind="login", extra_usage=False,
                                 assigned_only=False)
    run.prompts = []
    answers = {**FILING, **(filing or {})}

    def run_session(spec, on_event=None, on_start=None):
        run.prompts.append(spec.prompt)
        if spec.prompt.startswith(voice.FILING_RULES):
            return answered(answers[TYPED] if 'Make the "go" button' in spec.prompt else answers[RECORDED])
        return answered("Please file a spoken request.")

    monkeypatch.setattr(session, "run_session", run_session)
    monkeypatch.setattr(engine.CLAUDE, "remove_transcript", lambda *a, **k: None)
    monkeypatch.setattr(session, "session_variables", lambda **k: {})
    monkeypatch.setattr(voice, "transcribe", lambda path, setting: {"text": "file a spoken request", "language": "en"})
    return run


def test_the_loop_drops_the_old_empty_request_then_files_one_a_pass(served, monkeypatch):
    run = bare_run(served, monkeypatch)
    assert run.quick_add() is True
    assert [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]] == [TYPED, RECORDED]
    assert run.prompts == []
    # The typed request: one filing call, filed with what it answered, its text the first comment.
    assert run.quick_add() is True
    item = shown(served, "go-size")
    assert item["title"] == "The go button is bigger" and item["owner"] == "owner" and item["parent"] == "alpha"
    assert item["labels"] == "ui" and item["milestones"] == "v1"
    assert item["comments"][0]["body"].endswith('Make the "go" button\nbigger')
    assert [w["kind"] for w in item.get("work") or []] == ["file"]
    assert len(run.prompts) == 1 and "- alpha | The first item" in run.prompts[0]
    assert "- ui (UI): The page - The local web page and what it draws." in run.prompts[0]
    assert "- v1 (First release): What the first release holds - Everything a first user needs." in run.prompts[0]
    # The recorded one: transcribed, cleaned up, written into it, then filed with the transcript.
    assert run.quick_add() is True
    spoken = shown(served, "spoken")
    body = spoken["comments"][0]["body"]
    assert f"![transcribed]({SOUND})" in body and "> Please file a spoken request." in body
    assert sorted(w["kind"] for w in spoken.get("work") or []) == ["file", "voice"]
    assert json.loads(tool(served, "inbox").stdout)["requests"] == []
    assert run.quick_add() is False
    assert not list((run.loop_dir / "quick-add" / "tracker-sounds").rglob("*.webm"))


def test_a_bad_answer_leaves_the_request_for_the_next_run(served, monkeypatch):
    run = bare_run(served, monkeypatch, filing={TYPED: '{"handle": "go-size", "title": "T", "labels": ["nope"]}'})
    tool(served, "inbox-drop", EMPTY_OLD)
    assert run.quick_add() is False
    assert "nope" in run.inbox_failed[TYPED]
    assert any("was not filed - the filing call answered badly" in line for line in run.lines)
    assert TYPED in [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]]
    assert tool(served, "show", "go-size").returncode != 0
    # Not tried again this run: the next pass goes on to the recorded one.
    assert run.quick_add() is True
    assert tool(served, "show", "spoken").returncode == 0


def test_a_loop_that_does_not_transcribe_leaves_the_recorded_request(served, monkeypatch):
    run = bare_run(served, monkeypatch, transcribe=False)
    tool(served, "inbox-drop", EMPTY_OLD)
    assert run.quick_add() is True
    assert tool(served, "show", "go-size").returncode == 0
    assert run.quick_add() is False
    assert run.inbox_left == {RECORDED}
    assert RECORDED in [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]]
    assert sum("left for a loop that transcribes" in line for line in run.lines) == 1


def test_a_recorded_request_ahead_of_a_typed_one_does_not_hold_it_up(served, monkeypatch):
    # A request with a recording older than the typed one: a loop that does not transcribe passes
    # over it, and files the typed one all the same.
    earlier = "2026-11-29T09:00:00+00:00"
    text = served.doc.read_text(encoding="utf-8")
    text = text.replace('    - Inbox {\n', '    - Inbox {\n        - {\n            - added = "' + earlier + '"\n'
                        '            - owner = "owner"\n            - text = "Also this ![transcribe](' + SOUND + ')"\n'
                        '        }\n', 1)
    served.doc.write_text(text, encoding="utf-8")
    time.sleep(0.3)
    run = bare_run(served, monkeypatch, transcribe=False)
    tool(served, "inbox-drop", EMPTY_OLD)
    assert [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]] == [earlier, TYPED, RECORDED]
    assert run.quick_add() is True
    assert tool(served, "show", "go-size").returncode == 0
    assert run.quick_add() is False
    assert run.inbox_left == {earlier, RECORDED}
    assert [r["added"] for r in json.loads(tool(served, "inbox").stdout)["requests"]] == [earlier, RECORDED]
    assert all(p.startswith(voice.FILING_RULES) for p in run.prompts) and len(run.prompts) == 1


def test_hear_files_a_request_before_the_pick_and_asks_again(served, monkeypatch):
    run = bare_run(served, monkeypatch, transcribe=False)
    asked = []
    run.read_next = lambda *args: asked.append(args) or {"handle": "go-size", "inbox": [RECORDED]}
    got = run.hear({"signal": "empty", "inbox": [EMPTY_OLD, TYPED, RECORDED]})
    assert got == {"handle": "go-size", "inbox": [RECORDED]}
    assert asked == [()]
    # What is left is one this loop leaves: next time it asks nothing more.
    run.inbox_left.add(RECORDED)
    run.quick_add = lambda: pytest.fail("filed again")
    assert run.hear({"signal": "empty", "inbox": [RECORDED]}) == {"signal": "empty", "inbox": [RECORDED]}


# Claiming a request (item quick-add-claim-race): loops sharing one key and account cannot be told
# apart by it, so the template's claim button on the request decides which of them files it.

CLAIM_BUTTON = "            button claim (hidden=true) {\n"


def _server_template() -> Path | None:
    """The project template in the library beside the server (a release's, or a checkout's), or None
    when none is found."""
    binary = _server_binary()
    if not binary:
        return None
    return next((p / "library" / "projects" / "project_template.os" for p in Path(binary).resolve().parents
                 if (p / "library" / "projects" / "project_template.os").is_file()), None)


def _request_claim_start(text: str) -> int | None:
    """Where the request's own claim button begins in a template's text, or None when the Request div
    has none. The Request div ends at the next div of its level: the item's button, further down,
    is not the request's."""
    begin = text.index("div Request")
    end = text.find("\n        div ", begin)
    at = text.find(CLAIM_BUTTON, begin, end if end >= 0 else len(text))
    return at if at >= 0 else None


def _template_lacks_request_claim() -> bool:
    # Read from the template's text, not decided from an `unclaimable` answer, which would hide a real
    # fault in tracker.py. With no template found the tests run.
    template = _server_template()
    return template is not None and _request_claim_start(template.read_text(encoding="utf-8")) is None


# CI tests against the latest Overseer release, which can be older than a feature built across both
# projects: the tests that need the claim button on the request skip until the next release has it.
needs_request_claim = pytest.mark.skipif(
    _template_lacks_request_claim(),
    reason="the server's template has no claim button on quick-add requests (overseer:request-claim): "
           "not in an Overseer release yet")


def inboxed(served):
    return {r["added"]: r for r in json.loads(tool(served, "inbox").stdout)["requests"]}


@needs_request_claim
def test_of_two_claims_of_one_request_one_is_refused(served):
    first = tool(served, "inbox-claim", TYPED)
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout) == {"added": TYPED, "claimed": True}
    second = tool(served, "inbox-claim", TYPED)
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout) == {"added": TYPED, "claimed": False, "refused": "another agent is working on it"}
    # Another request is free all the same.
    assert json.loads(tool(served, "inbox-claim", RECORDED).stdout)["claimed"] is True


@needs_request_claim
def test_a_claimed_request_is_marked_in_inbox_and_left_out_of_next(served):
    assert tool(served, "inbox-claim", TYPED).returncode == 0
    listed = inboxed(served)
    assert listed[TYPED]["claimed"] is True and "claimed" not in listed[RECORDED]
    assert json.loads(tool(served, "next").stdout)["inbox"] == [EMPTY_OLD, RECORDED]
    done = tool(served, "inbox-release", TYPED)
    assert done.returncode == 0, done.stderr
    assert "claimed" not in inboxed(served)[TYPED]
    assert json.loads(tool(served, "next").stdout)["inbox"] == [EMPTY_OLD, TYPED, RECORDED]
    # Claimed again once let go of; a release of what is not claimed, or gone, is quiet.
    assert json.loads(tool(served, "inbox-claim", TYPED).stdout)["claimed"] is True
    assert tool(served, "inbox-release", RECORDED).returncode == 0
    assert tool(served, "inbox-drop", EMPTY_OLD).returncode == 0
    assert tool(served, "inbox-release", EMPTY_OLD).returncode == 0


@needs_request_claim
def test_a_claimed_request_is_taken_off_by_take(served):
    assert tool(served, "inbox-claim", TYPED).returncode == 0
    done = tool(served, "take", TYPED, "go-size", "The go button is bigger")
    assert done.returncode == 0, done.stderr
    assert TYPED not in inboxed(served)


@needs_request_claim
def test_a_template_with_no_claim_button_files_unclaimed(served):
    # A tracker on a template from before the button: its claim is answered `unclaimable`, and the
    # request is filed as it was before there was one.
    template = _server_template()
    if template is None:
        pytest.skip("no Overseer library beside the server to make an old template from")
    text = template.read_text(encoding="utf-8")
    start = _request_claim_start(text)
    end = text.index("\n            }\n", text.index("set (path=\"../worker_by\")", start)) + len("\n            }\n")
    # The item's button stays: only the request's is taken out.
    assert (text[:start] + text[end:]).count("button claim (hidden=true)") == text.count("button claim (hidden=true)") - 1
    (served.root / "agent" / "old_template.os").write_text(text[:start] + text[end:], encoding="utf-8")
    served.doc.write_text(served.doc.read_text(encoding="utf-8").replace(
        "<projects/project_template.os/project>", "<old_template.os/project>", 1), encoding="utf-8")
    time.sleep(0.3)
    done = tool(served, "inbox-claim", TYPED)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {"added": TYPED, "claimed": True, "unclaimable": True}
    assert "claimed" not in inboxed(served)[TYPED]
    gone = tool(served, "inbox-claim", "2026-11-29T23:59:00+00:00")
    assert gone.returncode != 0 and "no quick-add request" in gone.stderr


@needs_request_claim
def test_a_request_another_loop_holds_is_passed_over(served, monkeypatch):
    run = bare_run(served, monkeypatch)
    tool(served, "inbox-drop", EMPTY_OLD)
    # Another loop on the same key claimed the typed one: this one files the recorded one instead.
    assert json.loads(tool(served, "inbox-claim", TYPED).stdout)["claimed"] is True
    assert run.quick_add() is True
    assert tool(served, "show", "spoken").returncode == 0
    assert tool(served, "show", "go-size").returncode != 0
    assert run.quick_add() is False
    assert inboxed(served)[TYPED]["claimed"] is True and TYPED not in run.inbox_failed
    assert not run.claims_file.exists()


@needs_request_claim
def test_a_claim_lost_between_the_list_and_the_press_pays_for_nothing(served, monkeypatch):
    # The loop read the list while the request was free; another loop on the same key pressed
    # first. Its own press is refused, and it neither calls claude nor files.
    run = bare_run(served, monkeypatch, transcribe=False)
    tool(served, "inbox-drop", EMPTY_OLD)
    listed = run._inbox(run.loop_dir, fetch=False)
    assert "claimed" not in next(r for r in listed["requests"] if r["added"] == TYPED)
    run._inbox = lambda folder, fetch: listed
    assert json.loads(tool(served, "inbox-claim", TYPED).stdout)["claimed"] is True
    assert run.quick_add() is False
    assert run.prompts == []
    assert any(f"The quick-add request of {TYPED} is being filed by another loop" in line for line in run.lines)
    assert tool(served, "show", "go-size").returncode != 0 and TYPED not in run.inbox_failed
    # The other loop's claim stands.
    assert inboxed(served)[TYPED]["claimed"] is True


@needs_request_claim
def test_a_failed_filing_lets_go_of_the_request(served, monkeypatch):
    run = bare_run(served, monkeypatch, filing={TYPED: '{"handle": "go-size", "title": "T", "labels": ["nope"]}'})
    tool(served, "inbox-drop", EMPTY_OLD)
    seen = []
    write = run._write_claims
    run._write_claims = lambda: (write(), seen.append(json.loads(run.claims_file.read_text(encoding="utf-8"))
                                                       if run.claims_file.exists() else None))
    assert run.quick_add() is False
    # Held in claims.json while it was worked, then let go of.
    assert seen[0]["requests"] == [TYPED] and seen[-1] is None
    assert "claimed" not in inboxed(served)[TYPED]
    assert not run.requests_claimed


@needs_request_claim
def test_release_left_lets_go_of_a_request_a_dead_run_held(served, tmp_path):
    assert json.loads(tool(served, "inbox-claim", TYPED).stdout)["claimed"] is True
    folder = tmp_path / "dead"
    folder.mkdir()
    loop.write_json(loop.claims_path(folder), {"tracker": DOC, "env": served.env, "handles": [], "requests": [TYPED]})
    assert loop.release_left(folder) == [f"the quick-add request of {TYPED}"]
    assert "claimed" not in inboxed(served)[TYPED]
    assert not loop.claims_path(folder).exists()


# A request held for editing (item quick-add-hold): its writer releases it, and only then is it a loop's.

def hold(served, added, held=True):
    """Writes `held` on a request, as the page does."""
    text = served.doc.read_text(encoding="utf-8")
    line = f'            - added = "{added}"\n'
    assert text.count(line) == 1
    text = text.replace(line + "            - held = true\n", line)
    served.doc.write_text(text.replace(line, line + "            - held = true\n") if held else text, encoding="utf-8")
    time.sleep(0.3)


@pytest.fixture
def holding(served):
    """`served` on a template whose requests can be held: the server's own when it has the hold
    (overseer:request-hold), else a copy of it with the field and the claim's refusal put in, so
    that these tests run before an Overseer release has them."""
    template = _server_template()
    if template is None:
        pytest.skip("no Overseer library beside the server to read the template from")
    text = template.read_text(encoding="utf-8")
    start = _request_claim_start(text)
    if "held for editing" not in text[start:text.index("\n            }\n", start)]:
        first = "            button claim (hidden=true) {\n                on click {\n"
        assert text.startswith(first, start)
        refusal = ('                    if (cond=$(../held == true && ../text != "")) {\n'
                   '                        refuse = "held for editing"\n'
                   '                    }\n')
        text = (text[:start] + "            bool held (hidden=true) = false\n" + first + refusal
                + text[start + len(first):])
        (served.root / "agent" / "holding_template.os").write_text(text, encoding="utf-8")
        served.doc.write_text(served.doc.read_text(encoding="utf-8").replace(
            "<projects/project_template.os/project>", "<holding_template.os/project>", 1), encoding="utf-8")
        time.sleep(0.3)
    return served


@needs_request_claim
def test_a_held_request_is_offered_only_once_released(holding, monkeypatch):
    run = bare_run(holding, monkeypatch)
    hold(holding, TYPED)
    hold(holding, RECORDED)
    assert list(inboxed(holding)) == [EMPTY_OLD]
    assert json.loads(tool(holding, "next").stdout)["inbox"] == [EMPTY_OLD]
    tool(holding, "inbox-drop", EMPTY_OLD)
    # Neither transcribed nor filed while held.
    assert run.quick_add() is False and run.prompts == []
    assert "inbox" not in json.loads(tool(holding, "next").stdout)
    hold(holding, TYPED, held=False)
    assert json.loads(tool(holding, "next").stdout)["inbox"] == [TYPED]
    assert run.quick_add() is True
    assert tool(holding, "show", "go-size").returncode == 0
    assert tool(holding, "show", "spoken").returncode != 0


@needs_request_claim
def test_a_request_held_between_the_list_and_the_claim_is_passed_over(holding, monkeypatch):
    run = bare_run(holding, monkeypatch, transcribe=False)
    tool(holding, "inbox-drop", EMPTY_OLD)
    real, listed = run._inbox, run._inbox(run.loop_dir, fetch=False)
    hold(holding, TYPED)
    refused = json.loads(tool(holding, "inbox-claim", TYPED).stdout)
    assert refused == {"added": TYPED, "claimed": False, "refused": "held for editing"}
    run._inbox = lambda folder, fetch: listed
    assert run.quick_add() is False
    assert run.prompts == [] and TYPED not in run.inbox_failed and TYPED not in run.inbox_left
    assert any(f"The quick-add request of {TYPED} is held for editing" in line for line in run.lines)
    assert not any("another loop" in line for line in run.lines)
    # Released, the same run files it.
    run._inbox = real
    hold(holding, TYPED, held=False)
    assert run.quick_add() is True
    assert tool(holding, "show", "go-size").returncode == 0


@needs_request_claim
def test_a_held_empty_request_a_day_old_is_dropped(holding, monkeypatch):
    run = bare_run(holding, monkeypatch)
    hold(holding, EMPTY_OLD)
    assert run.quick_add() is True
    assert list(inboxed(holding)) == [TYPED, RECORDED] and run.prompts == []


@needs_request_claim
def test_a_claimed_request_stays_listed_though_held(holding):
    # The loop that claimed it reads the list again after transcribing it, and takes a request
    # missing from it for one that is gone, whose claim it need not let go of.
    assert json.loads(tool(holding, "inbox-claim", RECORDED).stdout)["claimed"] is True
    hold(holding, RECORDED)
    assert inboxed(holding)[RECORDED]["claimed"] is True
    assert RECORDED not in json.loads(tool(holding, "next").stdout)["inbox"]
