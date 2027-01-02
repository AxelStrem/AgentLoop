"""Rules (item tracker-rules): the loop spawns a tracker's rules into its open items once they are
due. tracker.py's `next` and `spawn` on a tracker served by overseer-server on loopback, and the
loop's part on a bare Run. Most run on a small rule of this file's own, put into a copy of the
server's template, since the server here or in CI may be older than the template's Rules tab; one
runs on the shipped template, and is skipped until the server's has it."""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from agentloop import loop
from test_quick_add import DOC, TOOL, TYPED, _server_template, bare_run, served, shown, tool  # noqa: F401 - served is a fixture
from test_transcribe_only import Clock, stop_after
from test_transcribe_only import bare_run as transcribing_run

PAST = "2026-01-02T00:00:00+00:00"

# What a loop needs of the template's rule: the schedule in days alone, the mark that it is needed, and
# the press that checks them, copies the rule, sets its next time and clears the mark in one write. `broken` is a rule whose button refuses for
# another reason.
RULE = '''        div RuleOfTests (layout="vertical") {
            timestamp added = "2026-01-01T00:00:00Z"
            string handle = ""
            string title = ""
            string stage = "filed"
            string labels = ""
            int every = 0
            timestamp next_at = "2026-01-01T00:00:00Z"
            int spawned = 0
            bool broken = false
            bool wanted = false
            div Talk {
                list Comments (entry=<Comment>) { }
            }
            timestamp touched_at = "2026-01-01T00:00:00Z"
            button spawn_due (hidden=true) {
                on click {
                    if (cond=$(../broken == true)) {
                        refuse = "this rule is broken"
                    }
                    if (cond=$((../every <= 0 || now() < ../next_at)
                               && (../wanted == false || /project/Items.filter(|x| x/working == true && x/halted == "").count() > 0))) {
                        refuse = "not due yet"
                    }
                    inc (path="../spawned") = 1
                    prepend (list="/project/Items", from="..") {
                        - added = $(now())
                        - touched_at = $(now())
                        - handle = $(../handle + "-" + ../spawned)
                        - stage = "filed"
                    }
                    each (in=$(../Talk/Comments), as="c") {
                        if (cond=$(../Talk/Comments.count() > 1)) {
                            remove (path="../Talk/Comments[-1]")
                        }
                    }
                    if (cond=$(../wanted == true)) {
                        set (path="../wanted") = false
                    }
                    if (cond=$(../every > 0)) {
                        set (path="../next_at") = $(date_add_days(now(), ../every))
                    }
                }
            }
        }

'''


def rule(handle, *fields, comments=()):
    said = "".join(f'''                    - {{
                        - at = "2026-11-0{n}T00:00:00+00:00"
                        - author = "owner"
                        - body = "{body}"
                    }}
''' for n, body in enumerate(comments, 1))
    talk = f"            div Talk {{\n                list Comments {{\n{said}                }}\n            }}\n" if said else ""
    lines = "".join(f"            - {f}\n" for f in (f'handle = "{handle}"', f'title = "Do {handle}"', *fields))
    return f"        - {{\n{lines}{talk}        }}\n"


WEEKLY = rule("weekly", "every = 7", f'next_at = "{PAST}"', comments=("What to do", "Only this time"))


def with_rules(served, *rules, own=True):
    """The served tracker given those rules, on the copy of the template with this file's rule in
    it, or with `own` False on the shipped one."""
    if own:
        template = _server_template()
        if template is None:
            pytest.skip("no Overseer library beside the server to make a template with rules from")
        text = template.read_text(encoding="utf-8")
        for before, more in (("        div Topic (", RULE),
                             ("        list Items (entry=<Item>",
                              '        list RulesOfTests (entry=<RuleOfTests>, key="handle") { }\n')):
            assert text.count(before) == 1
            text = text.replace(before, more + before)
        # The shipped list, where there is one, makes way for this file's.
        text = text.replace("        list Rules (", "        list ShippedRules (").replace("list RulesOfTests", "list Rules")
        (served.root / "agent" / "rules_template.os").write_text(text, encoding="utf-8")
    tracker = served.doc.read_text(encoding="utf-8")
    if own:
        # Written out, as tracker.py asks only a library template whether it declares the list.
        tracker = tracker.replace("    - Inbox {\n", "    - Discussion {\n    }\n    - Inbox {\n", 1)
        tracker = tracker.replace("<projects/project_template.os/project>", "<rules_template.os/project>", 1)
    served.doc.write_text(tracker.replace("    - Inbox {\n", "    - Rules {\n" + "".join(rules) + "    }\n    - Inbox {\n", 1),
                          encoding="utf-8")
    time.sleep(0.3)


def nexts(served, *args):
    done = tool(served, "next", *args)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def spawned(served, handle):
    done = tool(served, "spawn", handle)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def bodies(item):
    return [c["body"] for c in item["comments"]]


def test_next_names_the_rules_that_are_due_and_no_others(served):
    ahead = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    with_rules(served, WEEKLY, rule("unwritten", "every = 1"), rule("ahead", "every = 7", f'next_at = "{ahead}"'),
               rule("off", "every = 0", f'next_at = "{PAST}"'), rule("by-hand", f'next_at = "{PAST}"'))
    said = nexts(served)
    assert said["rules"] == ["weekly", "unwritten"] and said["handle"] == "alpha"
    # On the signal too: no item is for this account.
    said = nexts(served, "--assigned-only")
    assert said["signal"] and said["rules"] == ["weekly", "unwritten"]


def test_a_tracker_with_no_rules_names_none(served):
    assert "rules" not in nexts(served)
    done = tool(served, "spawn", "weekly")
    assert done.returncode != 0 and "no rule weekly" in done.stderr


def test_spawn_copies_the_rule_and_its_comments_and_sets_the_next_time(served):
    with_rules(served, WEEKLY)
    assert spawned(served, "weekly") == {"rule": "weekly", "spawned": True, "handle": "weekly-1"}
    item = shown(served, "weekly-1")
    assert item["title"] == "Do weekly" and bodies(item) == ["What to do", "Only this time"]
    # Only the first comment is left on the rule, and it is not due again.
    assert served.doc.read_text(encoding="utf-8").count("Only this time") == 1
    assert "rules" not in nexts(served)
    assert spawned(served, "weekly") == {"rule": "weekly", "spawned": False, "refused": "not due yet"}


def test_two_presses_at_once_spawn_one_item(served):
    with_rules(served, WEEKLY)
    env = {**os.environ, **served.env}
    both = [subprocess.Popen([sys.executable, str(TOOL), "--doc", DOC, "spawn", "weekly"], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env) for _ in range(2)]
    ended = [child.communicate(timeout=60) for child in both]
    assert [child.returncode for child in both] == [0, 0], ended
    said = [json.loads(out) for out, _ in ended]
    assert sorted(s["spawned"] for s in said) == [False, True]
    assert next(s for s in said if not s["spawned"])["refused"] == "not due yet"
    assert shown(served, "weekly-1") and tool(served, "show", "weekly-2").returncode != 0


def test_no_item_or_topic_is_given_a_rules_handle(served):
    with_rules(served, WEEKLY)
    for args in (("file", "weekly", "Taken"), ("take", TYPED, "weekly", "Taken"), ("topic", "weekly", "Taken")):
        done = tool(served, *args)
        assert done.returncode != 0 and "weekly is taken" in done.stderr, args
    assert "weekly" in json.loads(tool(served, "inbox").stdout)["taken"]


# Rules marked as needed (item flagged-workflow-rules)

TESTS = rule("full-tests", comments=("Run every test",))


def require(served, handle, note, **env):
    return tool(SimpleNamespace(**{**vars(served), "env": {**served.env, **env}}), "require", handle, "--note", note)


def working(served, *fields):
    """alpha as a loop working it leaves it, with these fields besides, or free again without any."""
    text = served.doc.read_text(encoding="utf-8")
    text = "".join(line for line in text.splitlines(True) if not line.strip().startswith(("- working =", "- halted =")))
    more = "".join(f"            - {f}\n" for f in fields)
    named = '            - handle = "alpha"\n'
    assert text.count(named) == 1
    served.doc.write_text(text.replace(named, named + more), encoding="utf-8")
    time.sleep(0.3)


def test_a_needed_rule_waits_until_nothing_is_worked_and_carries_every_note(served, tmp_path):
    with_rules(served, TESTS, WEEKLY.replace(PAST, "2099-01-01T00:00:00+00:00"))
    working(served, "working = true")
    first = require(served, "full-tests", "the parser changed", OVERSEER_ITEM="alpha")
    assert first.returncode == 0 and "full-tests: marked as needed" in first.stdout, first.stderr
    why = tmp_path / "why.md"
    why.write_text("so did `the page`", encoding="utf-8")
    second = require(served, "full-tests", f"@{why}")
    assert second.returncode == 0 and "marked as needed already" in second.stdout, second.stderr
    # Held while alpha is worked, by next and by the button alike.
    assert "rules" not in nexts(served)
    assert spawned(served, "full-tests")["refused"] == "not due yet"
    working(served)
    assert nexts(served)["rules"] == ["full-tests"]
    assert spawned(served, "full-tests") == {"rule": "full-tests", "spawned": True, "handle": "full-tests-1"}
    assert bodies(shown(served, "full-tests-1")) == ["Run every test", "<#alpha>: the parser changed", "so did `the page`"]
    # The mark is off, and the rule keeps only what is to be done every time.
    assert "rules" not in nexts(served)
    assert spawned(served, "full-tests")["refused"] == "not due yet"
    listed = tool(served, "rule", "full-tests").stdout
    assert "Run every test" in listed and "parser" not in listed and "needed" not in listed


def test_an_item_whose_loop_stopped_does_not_hold_a_needed_rule(served):
    with_rules(served, TESTS)
    working(served, "working = true", 'halted = "2026-12-01T00:00:00+00:00"')
    assert require(served, "full-tests", "why").returncode == 0
    assert nexts(served)["rules"] == ["full-tests"]
    assert spawned(served, "full-tests")["spawned"] is True


def test_a_rule_due_by_its_date_does_not_wait_and_answers_the_mark(served):
    with_rules(served, WEEKLY)
    working(served, "working = true")
    assert require(served, "weekly", "why").returncode == 0
    assert nexts(served)["rules"] == ["weekly"]
    assert spawned(served, "weekly")["spawned"] is True
    working(served)
    assert "rules" not in nexts(served)


def test_two_presses_at_once_spawn_a_needed_rule_once(served):
    with_rules(served, TESTS)
    assert require(served, "full-tests", "why").returncode == 0
    env = {**os.environ, **served.env}
    both = [subprocess.Popen([sys.executable, str(TOOL), "--doc", DOC, "spawn", "full-tests"], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, env=env) for _ in range(2)]
    ended = [child.communicate(timeout=60) for child in both]
    assert sorted(json.loads(out)["spawned"] for out, _ in ended) == [False, True], ended


def test_require_refuses_what_it_cannot_mark_and_writes_nothing(served):
    with_rules(served, TESTS, rule("bare"))
    before = served.doc.read_text(encoding="utf-8")
    for handle, note, said in (("nothing", "why", "the rules are full-tests, bare"), ("bare", "why", "has no comment yet"),
                               ("full-tests", "  ", "why the rule is needed")):
        done = require(served, handle, note)
        assert done.returncode != 0 and said in done.stderr, done.stderr
    assert served.doc.read_text(encoding="utf-8") == before


def test_require_on_a_template_without_the_mark_says_so_and_writes_nothing(served, monkeypatch):
    older = RULE.replace("            bool wanted = false\n", "").replace("../wanted == false", "true").replace(
        """                    if (cond=$(../wanted == true)) {
                        set (path="../wanted") = false
                    }
""", "")
    assert "wanted" not in older
    monkeypatch.setitem(globals(), "RULE", older)
    with_rules(served, TESTS)
    before = served.doc.read_text(encoding="utf-8")
    done = require(served, "full-tests", "why")
    assert done.returncode != 0 and "needs updating" in done.stderr, done.stdout
    assert served.doc.read_text(encoding="utf-8") == before


def test_rule_lists_the_rules_and_show_points_to_it(served):
    assert "has no rules" in tool(served, "rule").stdout
    with_rules(served, TESTS, WEEKLY)
    require(served, "full-tests", "why")
    lines = tool(served, "rule").stdout.splitlines()
    assert len(lines) == 2
    assert "Do full-tests (no schedule, needed" in lines[0] and "Do weekly (every 7 days, next 2026-01-02)" in lines[1]
    assert "tracker.py rule weekly" in tool(served, "show", "weekly").stderr


def test_a_rule_in_full_prints_no_stage(served):
    with_rules(served, rule("old", 'stage = "ready"', 'labels = "ui"'))
    said = tool(served, "rule", "old").stdout
    assert "Do old" in said and "ui" in said
    assert "stage" not in said and "ready" not in said


def _shipped_rules(field="        list Rules (") -> bool:
    template = _server_template()
    return template is not None and field in template.read_text(encoding="utf-8")


@pytest.mark.skipif(not _shipped_rules("            bool wanted ("), reason="the server's template has no mark on a rule "
                                                                    "(overseer:rule-wanted): not in the Overseer the tests are given yet")
def test_the_shipped_templates_needed_rule_is_spawned_once_nothing_is_worked(served):
    with_rules(served, TESTS, own=False)
    working(served, "working = true")
    assert require(served, "full-tests", "why").returncode == 0
    assert "rules" not in nexts(served) and spawned(served, "full-tests")["refused"] == "not due yet"
    working(served)
    assert nexts(served)["rules"] == ["full-tests"]
    assert bodies(shown(served, spawned(served, "full-tests")["handle"])) == ["Run every test", "why"]
    assert "rules" not in nexts(served) and spawned(served, "full-tests")["refused"] == "not due yet"


@pytest.mark.skipif(not _shipped_rules(), reason="the server's template has no Rules tab (overseer:tracker-rules): "
                                                 "not in the Overseer the tests are given yet")
def test_the_shipped_templates_rule_is_spawned(served):
    with_rules(served, WEEKLY, own=False)
    assert nexts(served)["rules"] == ["weekly"]
    said = spawned(served, "weekly")
    assert said["spawned"] is True
    assert bodies(shown(served, said["handle"])) == ["What to do", "Only this time"]
    assert spawned(served, "weekly")["refused"] == "not due yet"
    assert "rules" not in nexts(served)


# The loop

def looping(served, monkeypatch, **worker):
    run = bare_run(served, monkeypatch)
    run.rules_failed = set()
    vars(run.worker).update(worker)
    # next as the tracker says it, without the rest a real run keeps of its answer.
    run.read_next = lambda *args: run.read_tracker("next", *args, *(("--assigned-only",) if run.assigned_only() else ()))
    return run


@pytest.mark.parametrize("assigned_only", [False, True])
def test_the_loop_spawns_what_is_due_and_looks_again(served, monkeypatch, assigned_only):
    mine = rule("mine", "every = 7", f'next_at = "{PAST}"')
    with_rules(served, WEEKLY, mine)
    run = looping(served, monkeypatch, assigned_only=assigned_only)
    said = run.spawn_due(run.read_next())
    assert "rules" not in said and not run.rules_failed
    assert shown(served, "weekly-1") and shown(served, "mine-1")
    assert any("The rule weekly spawned weekly-1" in line for line in run.lines)


def test_a_rule_another_loop_spawned_first_is_passed_over_quietly(served, monkeypatch):
    with_rules(served, WEEKLY)
    run = looping(served, monkeypatch)
    before = run.read_next()
    assert spawned(served, "weekly")["spawned"] is True
    assert run.spawn_due(before) is before
    assert run.lines == [] and not run.rules_failed


def test_a_needed_rule_is_left_while_another_loop_holds_an_item(served, monkeypatch):
    with_rules(served, TESTS)
    assert require(served, "full-tests", "why").returncode == 0
    run = looping(served, monkeypatch)
    before = run.read_next()
    assert before["rules"] == ["full-tests"]
    # Another loop takes alpha between this one's look and its press.
    assert json.loads(tool(served, "claim", "alpha").stdout)["claimed"] is True
    assert run.spawn_due(before) is before and run.lines == [] and not run.rules_failed
    assert "rules" not in run.read_next()
    assert tool(served, "release", "alpha").returncode == 0
    run.spawn_due(run.read_next())
    assert shown(served, "full-tests-1") and any("The rule full-tests spawned" in line for line in run.lines)


def test_a_rule_that_fails_is_said_once_and_the_others_are_spawned(served, monkeypatch):
    with_rules(served, rule("odd", "every = 1", "broken = true"), WEEKLY)
    run = looping(served, monkeypatch)
    said = run.spawn_due(run.read_next())
    assert said["rules"] == ["odd"] and shown(served, "weekly-1")
    assert run.spawn_due(said) is said
    told = [line for line in run.lines if "The rule odd could not be spawned" in line]
    assert len(told) == 1 and "this rule is broken" in told[0]


def test_nothing_is_spawned_in_a_dry_run_or_once_a_kill_is_asked_for(served, monkeypatch):
    run = looping(served, monkeypatch)
    run.read_tracker = lambda *args: pytest.fail("a rule was pressed")
    answer = {"signal": "empty", "rules": ["weekly"]}
    run.kill_file.write_text("")
    assert run.spawn_due(answer) is answer
    run.kill_file.unlink()
    run.status = {}
    assert run.spawn_due(answer) is answer


def test_the_first_answer_stands_when_next_fails_after_a_spawn(tmp_path, monkeypatch):
    run = transcribing_run(tmp_path, monkeypatch, [None])
    run.status, run.rules_failed = {"state": "running"}, set()
    run.read_tracker = lambda *args: {"rule": "weekly", "spawned": True}
    answer = {"handle": "alpha", "rules": ["weekly"]}
    assert run.spawn_due(answer) is answer


def test_a_loop_that_only_transcribes_spawns_and_hears_what_it_made(tmp_path, monkeypatch):
    clock = Clock()
    run = transcribing_run(tmp_path, monkeypatch, [{"signal": "empty", "rules": ["weekly"]}, {"signal": "empty", "unheard": ["weekly-1"]},
                                      {"signal": "empty"}], clock)
    run.rules_failed = set()
    asked = []
    run.read_tracker = lambda *args: asked.append(args) or {"rule": "weekly", "spawned": True, "handle": "weekly-1"}
    clock.on_sleep = stop_after(run, 2)
    assert run._transcribe_only() == 0
    assert asked == [("spawn", "weekly")] and run.transcribed == [["weekly-1"]]


def test_an_idle_loop_spawns_and_takes_what_it_made(tmp_path, monkeypatch):
    made = {"handle": "weekly-1", "stage": "filed"}
    run = transcribing_run(tmp_path, monkeypatch, [{"signal": "empty", "rules": ["weekly"]}, made], autoStart=True, transcribeOnly=False,
                           autoStartMinutes=0.01)
    run.rules_failed = set()
    run._note_choice = lambda busy: None
    run._auto_start = lambda: True
    run.finish_tested = lambda: None
    run.read_tracker = lambda *args: {"rule": "weekly", "spawned": True, "handle": "weekly-1"}
    assert run._idle() == made
