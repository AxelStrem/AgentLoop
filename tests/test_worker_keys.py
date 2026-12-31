"""Workers with Overseer keys of their own on one auto loop (item rww3): a session has its worker's
key while the loop goes on with its own, an account that may not work the tracker is left out of the
pick, and a comment is by the account whose key wrote it - on overseer-server, with two accounts."""
import json
from types import SimpleNamespace

import pytest

from agentloop import accounts, config, loop, session

from test_choose import NOW, a_loop, auto_run, home, rate, reach, worker  # noqa: F401 - home is a fixture
from test_quick_add import DOC, served, tool  # noqa: F401 - served is a fixture
from test_resume import done, repo  # noqa: F401 - repo is a fixture

KEY = "OVERSEER_KEY_FILE"
LOOPS = "AGENTLOOP_LOOP_KEY_FILE"
MAY = {"account": "second", "edit": True, "text": True}


def test_which_key_a_session_has():
    ours, theirs = {"server": "http://s", "keyFile": "a"}, {"server": "http://s/", "keyFile": "b"}
    assert config.session_overseer(a_loop(), worker("w", overseer=theirs), ours) is theirs
    assert config.session_overseer(a_loop(), worker("w"), ours) is ours
    # A loop that names its own key has it everywhere, and no session goes to another server.
    assert config.session_overseer(a_loop(overseer=ours), worker("w", overseer=theirs), ours) is ours
    assert config.session_overseer(a_loop(), worker("w", overseer={**theirs, "server": "http://t"}), ours) is ours


def test_the_sessions_variables_name_the_loops_key_only_where_it_is_another(home, tmp_path):
    made = lambda own, loops: session.session_variables(author="m", scratch=tmp_path, tracker=DOC, item="p:x",
                                                        overseer=own, loop_overseer=loops)
    other = {**reach(home), "keyFile": str(home / "b.key")}
    assert made(reach(home), reach(home))[LOOPS] is None
    both = made(other, reach(home))
    assert both[KEY] == str((home / "b.key").resolve()) and both[LOOPS] == str((home / "agents.key").resolve())


@pytest.fixture
def two_keys(tmp_path, monkeypatch, repo, home):
    """An auto loop over w1, whose key is the loop's, and w2, with a key of its own; `answers` are
    what the server says of that one's access, the last again and again, None for no answer."""
    (tmp_path / "run").mkdir()
    (home / "b.key").write_text("k2")
    real = session.session_variables
    items = [{"handle": h, "stage": "ready", "complexity": "low", "title": "T"} for h in ("one", "two")]
    run = auto_run(tmp_path, monkeypatch, repo, home, [lambda spec: done()] * 2, items)
    monkeypatch.setattr(session, "session_variables", real)
    run.overseer = reach(home)
    run.tracker_env = {"OVERSEER_URL": "http://127.0.0.1:1", KEY: str(home / "agents.key")}
    run.machine.settings.workers[1].overseer = {**reach(home), "keyFile": str(home / "b.key")}
    run.answers, run.probes = [MAY], []
    # A clock that moves only when it is slept on.
    clock = SimpleNamespace(at=NOW)
    run.clock = SimpleNamespace(now=lambda: clock.at, sleep=lambda seconds: setattr(clock, "at", clock.at + seconds))

    def run_tracker(tracker, env, *args):
        assert args == ("access",)
        run.probes.append(env[KEY])
        said = run.answers.pop(0) if len(run.answers) > 1 else run.answers[0]
        return SimpleNamespace(returncode=1 if said is None else 0, stdout=json.dumps(said).encode(), stderr=b"")

    monkeypatch.setattr(loop, "_run_tracker", run_tracker)
    for name in ("w1", "w2"):
        accounts.save_usage(name, rate(used5=0.1, used7=0.5), NOW - 60)
    return run


def test_each_session_has_its_workers_key_and_the_loop_keeps_its_own(two_keys, home):
    run = two_keys
    assert run._loop() == 0
    given = [(spec.variables[KEY], spec.variables[LOOPS]) for spec in run.specs]
    shared, own = str((home / "agents.key").resolve()), str((home / "b.key").resolve())
    assert given == [(shared, None), (own, shared)]
    assert run.tracker_env[KEY] == str(home / "agents.key") and run.overseer == reach(home)
    # Asked of the other key alone, and once while the answer holds.
    assert run.probes == [own]


def test_an_account_that_may_not_work_the_tracker_is_left_out_until_it_may(two_keys):
    run = two_keys
    accounts.save_usage("w1", rate(used5=0.1, used7=0.9), NOW - 60)
    run.answers = [{**MAY, "edit": False}, {**MAY, "text": False}, {"account": None, "edit": False, "text": False}, None, MAY]
    for why in ("its account, second, cannot edit this tracker", "its account, second, cannot read this tracker's text",
                "the server refuses its key"):
        assert run._choose() is None and run.worker.name == "w1"
        assert f"Left out: w2 ({why})" in run.lines[-1]
        assert not run._may_go_back(run.machine.settings, "w2")
        run.clock.sleep(loop.ACCESS_HOLDS)
    # No answer leaves the last one standing, and is asked for again sooner.
    assert run._choose() is None and run.worker.name == "w1"
    run.clock.sleep(loop.ACCESS_RETRY)
    assert run._choose() is None and run.worker.name == "w2"
    assert len(run.probes) == 5


def test_a_server_that_does_not_answer_leaves_no_one_out(two_keys):
    two_keys.answers = [None]
    assert two_keys._refused_accounts(two_keys.machine.settings, {}) == {}


# On a server

def as_second(served, *args, key="second.key"):
    return tool(SimpleNamespace(tmp=served.tmp, env={**served.env, KEY: str(served.tmp / key), "AGENT_AUTHOR": "codex (high)"}), *args)


def share(served, *ticks):
    """agent's tracker shared with `second`, with these ticks."""
    entry = "".join(f"            - {tick} = true\n" for tick in ticks)
    (served.root / "agent" / "sharing.os").write_text(f"""div sharing {{
    list Shares {{
        - {{
            - document = "projects.os, proj.os"
            - with = "second"
{entry}        }}
    }}
}}
""", encoding="utf-8")


def said(done):
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_server_says_what_an_account_may_do(served):
    asked = lambda **more: said(as_second(served, "access", **more))
    assert json.loads(tool(served, "access").stdout) == {"account": "agent", "edit": True, "text": True}
    assert asked() == {"account": "second", "edit": False, "text": False}
    share(served)
    assert asked() == {"account": "second", "edit": False, "text": False}
    share(served, "edit")
    assert asked() == {"account": "second", "edit": True, "text": False}
    share(served, "edit", "read_source")
    assert asked() == {"account": "second", "edit": True, "text": True}
    (served.tmp / "gone.key").write_text("osk_revoked")
    assert asked(key="gone.key") == {"account": None, "edit": False, "text": False}


def test_a_session_comments_as_its_worker_on_an_item_the_loop_claimed(served):
    share(served, "edit", "read_source")
    assert json.loads(tool(served, "claim", "alpha", "--loop", "l").stdout)["claimed"]
    noted = as_second(served, "move", "alpha", "testing", "--note", "Built.")
    assert noted.returncode == 0, noted.stderr
    text = served.doc.read_text(encoding="utf-8")
    assert 'stage = "testing"' in text and 'author = "second"' in text and 'assignee = "agent"' in text
    assert tool(served, "release", "alpha").returncode == 0
