"""A worker that takes only the items for its own account (item assigned-only): what tracker.py's
`next`, `queue` and `claim` make of `--assigned-only`, on the stub server of test_tracker.py, and
what the loop passes them and leaves to other loops."""
import json
from argparse import Namespace

import pytest

from agentloop import config, loop
from test_tracker import DOC, StubServer, tracker


def _item(handle, title="An item", assignee="", said=""):
    talk = f"""            div Talk {{
                list Comments {{
                    - {{
                        - at = "2026-10-02T00:00:00+00:00"
                        - author = "owner"
                        - body = "{said}"
                    }}
                }}
            }}
""" if said else ""
    return f"""        - {{
            - added = "2026-10-01T00:00:00+00:00"
            - handle = "{handle}"
            - title = "{title}"
            - stage = "ready"
            - assignee = "{assignee}"
{talk}        }}
"""


@pytest.fixture
def server():
    server = StubServer()
    server.people = lambda t: [("agent", "Agent Bot"), ("someone", "Some One")]
    items = (_item("mine", assignee="agent") + _item("named", title="For @Agent Bot to do") +
             _item("told", said="Rework it. @agent") + _item("theirs", title="For @someone"))
    server.texts[DOC] = server.texts[DOC].replace("    - Items {\n", "    - Items {\n" + items, 1)
    return server


def _next(server, capsys, prefer=None, assigned_only=True):
    tracker.next_item(tracker.Tracker(DOC, server), Namespace(owner=None, prefer=prefer, assigned_only=assigned_only))
    return json.loads(capsys.readouterr().out)


def _claim(server, handle, capsys, **more):
    args = {"handle": handle, "worker": None, "hold_only": False, "assigned_only": True, **more}
    tracker.claim(tracker.Tracker(DOC, server), Namespace(**args))
    return json.loads(capsys.readouterr().out)


def test_only_items_for_the_account_are_free(server):
    q = tracker.Queue(tracker.Tracker(DOC, server), assigned_only=True)
    assert {f["handle"] for _, f in q.free} == {"mine", "named", "told"}
    assert [f["handle"] for _, f in q.unassigned] == ["alpha"]
    assert {f["handle"] for _, f, _ in q.others} == {"theirs", "gamma"}
    # Without it the item for no one is free, as ever.
    q = tracker.Queue(tracker.Tracker(DOC, server))
    assert {f["handle"] for _, f in q.free} == {"mine", "named", "told", "alpha"} and q.unassigned == []


def test_next_does_not_go_on_to_an_item_for_no_one(server, capsys):
    assert _next(server, capsys, prefer="alpha", assigned_only=False)["preferred"] is True
    said = _next(server, capsys, prefer="alpha")
    assert said["handle"] != "alpha" and said["preferred"] is False


def test_next_signals_when_every_item_is_for_no_one(capsys):
    # No item has an assignee or a mention: the account is asked all the same.
    server = StubServer()
    server.texts[DOC] = server.texts[DOC].replace('            - assignee = "someone"\n', "")
    said = _next(server, capsys)
    assert said["signal"] and said["me"] == "agent" and said["unassigned"] == ["alpha", "gamma"]


def test_queue_lists_what_is_for_no_one(server, capsys):
    tracker.queue(tracker.Tracker(DOC, server), Namespace(owner=None, assigned_only=True))
    out = capsys.readouterr().out
    assert any(line.split()[:4] == ["no", "one", "filed", "alpha"] for line in out.splitlines())


def test_claim_refuses_an_item_for_no_one(server, capsys):
    said = _claim(server, "alpha", capsys)
    assert said["claimed"] is False and said["refused"].startswith("it is for no one")
    assert _claim(server, "theirs", capsys)["refused"].startswith("it is for someone")
    assert server.events == [] and server.sets == []


@pytest.mark.parametrize("handle", ["mine", "named", "told"])
def test_claim_takes_an_item_for_the_account_by_column_or_mention(server, capsys, handle):
    assert _claim(server, handle, capsys)["claimed"] is True


def bare_run(assigned_only=True, **settings):
    run = object.__new__(loop.Run)
    run.worker = config.Worker("main", manager="boss", assigned_only=assigned_only)
    run._choices = lambda row: [row]
    run.settings = {**config.DEFAULTS, "transcribe": {"engine": "whisper"}, **settings}
    run.status = {}
    # No tag rules here (item account-tag-rules), which are read from the settings.
    run._takers = lambda **more: None
    run.asked = []
    run.read_tracker = lambda *args: run.asked.append(args)
    return run


def test_the_loop_passes_it_to_next_and_claim():
    run = bare_run()
    run.read_next("--prefer", "x")
    run.claim("x")
    assert run.asked == [("next", "--prefer", "x", "--owner", "boss", "--assigned-only"), ("claim", "x", "--assigned-only")]
    run = bare_run(assigned_only=False)
    run.read_next()
    run.claim("x")
    assert run.asked == [("next", "--owner", "boss"), ("claim", "x")]


def test_the_loop_leaves_requests_and_voice_messages_to_others():
    run = bare_run()
    run.quick_add = run.transcribe = lambda *args: pytest.fail("not this loop's")
    run.status = {"state": "running"}
    answer = {"handle": "mine", "inbox": ["2026-10-01"], "unheard": ["told"]}
    assert run.hear(answer) == answer and not run.transcribing()


def test_a_loop_that_only_transcribes_still_does():
    run = bare_run(transcribeOnly=True)
    assert run.transcribing() and not run.assigned_only()
