"""The Overseer key a loop's sessions write with (items rww3, work-pick): its worker's, or the loop's own,
whichever account runs them, and a comment is by the account whose key wrote it - on overseer-server,
with two accounts."""
import json
from types import SimpleNamespace

from agentloop import session

from test_choose import ITEM, auto_run, home, reach, reports  # noqa: F401 - home is a fixture
from test_quick_add import DOC, served, tool  # noqa: F401 - served is a fixture
from test_resume import done, repo  # noqa: F401 - repo is a fixture

KEY = "OVERSEER_KEY_FILE"


def test_a_session_has_the_key_it_is_given(home, tmp_path):
    made = session.session_variables(author="m", scratch=tmp_path, tracker=DOC, item="p:x", overseer=reach(home))
    assert made[KEY] == str((home / "agents.key").resolve())


def test_every_session_has_the_loops_key_whichever_account_runs_it(tmp_path, monkeypatch, repo, home):
    (tmp_path / "run").mkdir()
    real = session.session_variables
    run = auto_run(tmp_path, monkeypatch, repo, home, [lambda spec: done()] * 2, [{**ITEM, "handle": h} for h in ("one", "two")])
    monkeypatch.setattr(session, "session_variables", real)
    run.overseer = reach(home)
    reports(w1=0.5, w2=0.5)
    assert run._loop() == 0
    assert len({spec.variables["CLAUDE_CONFIG_DIR"] for spec in run.specs}) == 2
    assert [spec.variables[KEY] for spec in run.specs] == [str((home / "agents.key").resolve())] * 2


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


def test_a_comment_is_by_the_account_whose_key_wrote_it(served):
    share(served, "edit", "read_source")
    assert json.loads(tool(served, "claim", "alpha", "--loop", "l").stdout)["claimed"]
    noted = as_second(served, "move", "alpha", "testing", "--note", "Built.")
    assert noted.returncode == 0, noted.stderr
    text = served.doc.read_text(encoding="utf-8")
    assert 'stage = "testing"' in text and 'author = "second"' in text and 'assignee = "agent"' in text
    assert tool(served, "release", "alpha").returncode == 0
