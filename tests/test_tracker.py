"""tracker.py on a tracker and its template read from fixture files: the items and the template's
stages and complexities, the template version check, and claim and release as the writes they ask
of the server. The server is a stub in this process that serves the fixtures and records what it
is asked, so no overseer-server and no network is needed."""
import importlib.util
import json
from argparse import Namespace
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "src" / "agentloop" / "tools"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "tracker"
DOC = "agent/proj.os"
TEMPLATE = "library:projects/project_template.os"


def _load_tracker():
    spec = importlib.util.spec_from_file_location("tracker_under_test", TOOLS / "tracker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tracker = _load_tracker()


class StubServer:
    """What Tracker asks of a server, answered from the fixture texts, with each write recorded."""

    url = "http://stub.invalid"

    def __init__(self, template: str | None = None):
        self.texts = {DOC: (FIXTURES / "proj.os").read_text(encoding="utf-8"),
                      TEMPLATE: template or (FIXTURES / "project_template.os").read_text(encoding="utf-8")}
        self.events: list[tuple[str, str, str]] = []
        self.sets: list[tuple[str, str, dict]] = []

    def source(self, name):
        return {"document": name, "version": "v1", "text": self.texts[name], "parts": {}, "bases": [TEMPLATE]}

    def event(self, name, address, event):
        self.events.append((name, address, event))

    def set(self, name, address, value):
        self.sets.append((name, address, value))

    def me(self):
        return "agent"


@pytest.fixture
def server():
    return StubServer()


def test_items_and_the_templates_vocabularies(server):
    t = tracker.Tracker(DOC, server)
    items = {f["handle"]: f for _, _, f in t.items()}
    assert list(items) == ["alpha", "beta", "gamma", "delta"]
    # A field the entry does not write has the template's value.
    assert (items["alpha"]["stage"], items["alpha"]["complexity"]) == ("filed", "unassigned")
    assert items["beta"]["stage"] == "ready"
    assert t.stages() == ["filed", "planning", "ready", "testing", "parts", "later", "finished", "cancelled"]
    assert t.complexities() == ["unassigned", "trivial", "low", "medium", "high"]
    assert tracker.claimed(items["beta"]) and not tracker.claimed(items["alpha"])
    assert tracker.held(items["delta"]) == ["asked"]
    assert tracker.waiting_on(t, items["delta"]) == ["alpha"]


@pytest.mark.parametrize("version", tracker.TEMPLATE_VERSIONS)
def test_a_known_template_version_is_read(version):
    template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
    template = template.replace("template_version (hidden=true) = 2", f"template_version (hidden=true) = {version}")
    assert tracker.Tracker(DOC, StubServer(template)).stages()[0] == "filed"


@pytest.mark.parametrize("line", ["int template_version (hidden=true) = 0",
                                  f"int template_version (hidden=true) = {tracker.TEMPLATE_VERSIONS[-1] + 1}",
                                  ""])
def test_an_unknown_template_version_is_refused(line):
    template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
    template = template.replace("int template_version (hidden=true) = 2", line)
    with pytest.raises(SystemExit) as stopped:
        tracker.Tracker(DOC, StubServer(template)).stages()
    # Refused with a sentence, not an exit code alone.
    assert isinstance(stopped.value.code, str)


def _claim(server, handle, capsys):
    tracker.claim(tracker.Tracker(DOC, server), Namespace(handle=handle, worker="opus (medium)", hold_only=False))
    return json.loads(capsys.readouterr().out)


def test_claim_presses_the_button_and_names_the_worker(server, capsys):
    assert _claim(server, "alpha", capsys) == {"handle": "alpha", "claimed": True}
    assert server.events == [(DOC, "project/Items/[alpha]/claim", "click")]
    assert (DOC, "project/Items/[alpha]/worker", {"String": "opus (medium)"}) in server.sets
    # An item for no one becomes the claiming account's.
    assert (DOC, "project/Items/[alpha]/assignee", {"String": "agent"}) in server.sets


def test_claim_refuses_an_item_another_loop_has(server, capsys):
    answer = _claim(server, "beta", capsys)
    assert answer["claimed"] is False and answer["refused"] == tracker.TAKEN
    assert server.events == [] and server.sets == []


def test_claim_refuses_an_item_for_another_account(server, capsys):
    assert _claim(server, "gamma", capsys)["claimed"] is False
    assert server.events == [] and server.sets == []


def _written(server):
    return {address.rsplit("/", 1)[1]: value for _, address, value in server.sets}


def test_a_claim_names_its_loop_and_says_whether_it_could(server, capsys):
    args = Namespace(handle="alpha", worker=None, hold_only=False, loop="one", again=False)
    tracker.claim(tracker.Tracker(DOC, server), args)
    assert json.loads(capsys.readouterr().out)["loop"] is True and _written(server)["loop"] == {"String": "one"}


def test_a_claim_again_is_not_pressed_twice(server, capsys):
    # beta is claimed already, by this loop's last run.
    tracker.claim(tracker.Tracker(DOC, server), Namespace(handle="beta", worker=None, hold_only=False, loop="one", again=True))
    assert json.loads(capsys.readouterr().out)["claimed"] is True and server.events == []


def test_halt_marks_only_a_claimed_item(server, capsys):
    tracker.halt(tracker.Tracker(DOC, server), Namespace(handle="alpha", loop="one"))
    tracker.halt(tracker.Tracker(DOC, server), Namespace(handle="nowhere", loop="one"))
    assert server.sets == []
    tracker.halt(tracker.Tracker(DOC, server), Namespace(handle="beta", loop="one"))
    assert _written(server)["loop"] == {"String": "one"} and _written(server)["halted"]["String"]


def test_release_lets_go_of_a_claimed_item(server, capsys):
    tracker.release(tracker.Tracker(DOC, server), Namespace(handle="beta"))
    written = {address.rsplit("/", 1)[1]: value for _, address, value in server.sets}
    assert written["working"] == {"Boolean": False}
    assert written["worker"] == {"String": ""}
    assert capsys.readouterr().out.strip() == "beta: released"


def test_release_of_a_free_item_writes_nothing(server, capsys):
    tracker.release(tracker.Tracker(DOC, server), Namespace(handle="alpha"))
    assert server.sets == []


def _voiced(handle, stage, flags):
    """An item with a voice message marked for transcription, at that stage and flagged so."""
    return f"""        - {{
            - added = "2026-10-01T00:00:00+00:00"
            - handle = "{handle}"
            - title = "The {handle} item"
            - stage = "{stage}"
            - flags = "{flags}"
            div Talk {{
                list Comments {{
                    - {{
                        - at = "2026-10-02T00:00:00+00:00"
                        - author = "owner"
                        - body = "![transcribe](sounds/proj/2026-10-02.webm)"
                    }}
                }}
            }}
        }}
"""


def test_voice_is_heard_on_a_manual_item_but_not_an_asked_or_testing_one(capsys):
    # Item voice-held-stages: what a person said on an item for a person to work is transcribed;
    # one waiting on the person's own answer, or at testing, waits until it is back.
    server = StubServer()
    server.people = lambda t: []  # the fixture's gamma has an assignee, so the queue asks who is who
    items = (_voiced("manual", "planning", "manual") + _voiced("asked", "planning", "asked") +
             _voiced("both", "filed", "manual, asked") + _voiced("tried", "testing", "") +
             _voiced("plain", "ready", ""))
    server.texts[DOC] = server.texts[DOC].replace("    - Items {\n", "    - Items {\n" + items, 1)
    t = tracker.Tracker(DOC, server)
    q = tracker.Queue(t)
    assert sorted(f["handle"] for _, f in q.unheard) == ["manual", "plain"]
    assert {"asked", "both"} <= {f["handle"] for _, f in q.held}
    assert "tried" not in {f["handle"] for _, f in q.free + q.held + q.claimed}
    tracker.next_item(t, Namespace(owner=None, prefer=None, assigned_only=False))
    assert sorted(json.loads(capsys.readouterr().out)["unheard"]) == ["manual", "plain"]


DISCUSSION = """    - Discussion {
        - {
            - handle = "naming"
            - title = "How things are named"
        }
        - {
            - handle = "alpha"
            - title = "A topic sharing alpha's handle"
        }
    }
"""


def test_show_titles_items_and_discussion_topics_by_their_marks():
    # Item topic-mentions: a topic is named <:handle>, an item <#handle>, and the mark decides
    # which is meant - so a handle both have takes the title of the one its mark names.
    server = StubServer()
    server.texts[DOC] = server.texts[DOC].replace("    - History {\n", DISCUSSION + "    - History {\n", 1)
    t = tracker.Tracker(DOC, server)
    text = "See <:naming>, <#alpha>, <:alpha>, <#naming>, <:nowhere> and `<:naming>`."
    assert tracker.with_titles(t, text) == (
        "See <:naming> (How things are named), <#alpha> (The alpha item), "
        "<:alpha> (A topic sharing alpha's handle), <#naming>, <:nowhere> and `<:naming>`.")


def test_a_topic_mention_in_a_tracker_with_no_discussion_stays_as_it_is(server):
    t = tracker.Tracker(DOC, server)
    assert tracker.with_titles(t, "<:naming> and <#alpha>") == "<:naming> and <#alpha> (The alpha item)"


# Item trackerfeatures: tracker.py shows, names and comments on Discussion topics and Features.
FEATURES = """    - Features {
        - {
            - added = "2026-11-01T00:00:00+00:00"
            - handle = "SEARCH"
            - standing = "wanted"
            - title = "Find anything"
            - requires = "INDEX"
            - synergies = "TAGS"
            - x = 10
            - y = 20
            div Detail {
                - description = "Search over <$INDEX> and <#alpha>."
                - pros = "Fast"
            }
            div Talk {
                list Comments {
                    - {
                        - at = "2026-11-02T00:00:00+00:00"
                        - author = "owner"
                        - body = "Wait for <$INDEX>; see <:naming>."
                    }
                }
            }
        }
        - {
            - handle = "INDEX"
            - title = "An index of everything"
        }
        - {
            - handle = "TAGS"
            - standing = "accepted"
            - title = "Tags"
            - synergies = "SEARCH"
        }
        - {
            - handle = "LATER"
            - title = "Needs search"
            - requires = "SEARCH"
        }
    }
"""


class WritingServer(StubServer):
    """The stub, with what tracker.py appends recorded too, and a project beside the tracker."""

    def __init__(self, template=None):
        super().__init__(template)
        self.appends: list[tuple[str, str, dict]] = []
        self.texts[DOC] = self.texts[DOC].replace("    - History {\n", DISCUSSION + FEATURES + "    - History {\n", 1)

    def append(self, name, address, fields):
        self.appends.append((name, address, fields))

    def documents(self):
        return [n for n in self.texts if not n.startswith("library:")]


def _shown(server, handle, capsys, as_json=False):
    t = tracker.Tracker(DOC, server)
    tracker.show(t, Namespace(handle=handle, json=as_json, doc=DOC))
    out = capsys.readouterr().out
    return json.loads(out) if as_json else out


def test_show_prints_a_topic_with_its_mark_and_no_work(capsys):
    out = _shown(WritingServer(), "naming", capsys)
    assert "title      How things are named" in out
    assert "kind       topic - a Discussion topic, named <:naming> in text" in out
    assert "stage" not in out and "related" not in out
    assert "conversation, oldest first: nothing said yet" in out


def test_show_prints_a_feature_its_texts_and_the_features_around_it(capsys):
    out = _shown(WritingServer(), "SEARCH", capsys)
    assert "standing   wanted" in out and "named <$SEARCH> in text" in out
    assert not any(line.startswith(("x ", "y ", "shape")) for line in out.splitlines())
    assert "## description\n\nSearch over <$INDEX> (An index of everything) and <#alpha> (The alpha item)." in out
    assert "## pros\n\nFast" in out and "## cons\n\n(nothing written)" in out
    rows = [line.split() for line in out.splitlines() if line.startswith("  ")]
    assert ["needs", "INDEX", "proposed", "An", "index", "of", "everything"] in rows
    assert ["goes", "with", "TAGS", "accepted", "Tags"] in rows
    assert ["needed", "by", "LATER", "proposed", "Needs", "search"] in rows
    # TAGS names SEARCH back as it is named, so it is not listed twice.
    assert sum(r[2:3] == ["TAGS"] or r[1:2] == ["TAGS"] for r in rows) == 1
    assert "Wait for <$INDEX> (An index of everything); see <:naming> (How things are named)." in out


def test_show_json_gives_the_kind(capsys):
    server = WritingServer()
    feature = _shown(server, "SEARCH", capsys, as_json=True)
    assert feature["kind"] == "feature" and feature["description"].startswith("Search over")
    assert {r["relation"] for r in feature["related"]} == {"needs", "goes with", "needed by"}
    assert feature["comments"][0]["author"] == "owner" and "text" in feature
    assert _shown(server, "naming", capsys, as_json=True)["kind"] == "topic"
    assert _shown(server, "alpha", capsys, as_json=True)["kind"] == "item"


def test_a_feature_handle_is_matched_as_written(capsys):
    with pytest.raises(SystemExit, match="in capitals"):
        _shown(WritingServer(), "search", capsys)
    t = tracker.Tracker(DOC, WritingServer())
    assert tracker.with_titles(t, "<$search>, <$NOPE> and `<$SEARCH>`") == "<$search>, <$NOPE> and `<$SEARCH>`"


def test_a_feature_named_as_an_item_was_is_still_titled():
    # Comments written before overseer:feature-mark named features <#HANDLE>.
    t = tracker.Tracker(DOC, WritingServer())
    assert tracker.with_titles(t, "<#TAGS> and <$TAGS>") == "<#TAGS> (Tags) and <$TAGS> (Tags)"


def test_note_comments_on_a_topic_and_a_feature(capsys):
    server = WritingServer()
    t = tracker.Tracker(DOC, server)
    tracker.note(t, Namespace(handle="naming", text="A view on naming."))
    tracker.note(t, Namespace(handle="SEARCH", text="A view on search."))
    tracker.note(t, Namespace(handle="alpha", text="On the item."))
    addresses = [a for _, a, _ in server.appends]
    assert addresses == ["project/Discussion/[naming]/Talk/Comments",
                         "project/Features/[SEARCH]/Talk/Comments",
                         "project/Items/[alpha]/Talk/Comments"]
    assert "comment added" in capsys.readouterr().out


def test_a_topic_or_a_feature_is_never_moved(capsys):
    t = tracker.Tracker(DOC, WritingServer())
    for handle in ("naming", "SEARCH"):
        with pytest.raises(SystemExit, match="no open item"):
            tracker.move(t, Namespace(handle=handle, stage="ready", complexity="low", note=None, points=None))
    assert "naming" not in {f["handle"] for _, _, f in t.items()}


def test_another_projects_topic_is_read_there(capsys):
    server = WritingServer()
    server.texts["agent/other.os"] = server.texts[DOC]
    out = _shown(server, "other:naming", capsys)
    assert "project    other - another project's topic" in out


def test_a_tracker_whose_template_has_neither_list_still_reads(capsys):
    template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
    template = "\n".join(l for l in template.splitlines() if "list Discussion" not in l and "list Features" not in l)
    t = tracker.Tracker(DOC, StubServer(template))
    assert t.topics() == [] and t.features() == []
    assert tracker.with_titles(t, "<$SEARCH> and <:naming>") == "<$SEARCH> and <:naming>"
    with pytest.raises(SystemExit, match="no item, topic or feature nowhere"):
        tracker.show(t, Namespace(handle="nowhere", json=False, doc=DOC))


# Item trackerbase: a top-level `context` - a backdrop's theme - may come before the root.
THEMED = 'context theme {\n    icon backdrop = "drum"\n    div look {\n        - colour = "#123"\n    }\n}\ncontext quiet { }\n'


def test_a_context_before_the_root_still_finds_the_template_and_the_root(server, capsys):
    text = server.texts[DOC]
    first, rest = text.split("\n", 1)
    server.texts[DOC] = first + "\n" + THEMED + rest
    t = tracker.Tracker(DOC, server)
    assert t.base() == "projects/project_template.os"
    assert t.root() == "project"
    assert t.stages()[:3] == ["filed", "planning", "ready"]
    tracker.about(t, Namespace(doc=DOC))
    assert capsys.readouterr().out.strip() == "A project for tests."


def test_a_document_of_contexts_alone_has_no_root(server):
    server.texts[DOC] = THEMED
    t = tracker.Tracker(DOC, server)
    assert t.base() is None
    with pytest.raises(SystemExit, match="no top-level node"):
        t.root()


# Item md-controls-agents: a question asked with controls is answered by a click in it, and the
# loop takes the asked flag off once everything in it is decided by someone other than its author.
CHOSEN = "Which way?\n\n- ( ) **A** - by hand\n- (x) **B** - the loop (recommended) <@owner>\n- ( ) **C** - the template\n\nAnything else in words."


def _asked(handle, *bodies, flags="asked, auto"):
    """An item flagged so, whose conversation is `bodies` in order: a loop's comment, signed by the
    account `agent` with a model as its status, or a person's, as ("owner", body)."""
    said = ""
    for body in bodies:
        author, status = (body[0], "") if isinstance(body, tuple) else ("agent", "opus (medium)")
        text = body[1] if isinstance(body, tuple) else body
        said += f"""                    - {{
                        - at = "2026-10-02T00:00:00+00:00"
                        - author = "{author}"
                        - status = "{status}"
                        - body = {tracker.quoted(text)}
                    }}
"""
    return f"""        - {{
            - handle = "{handle}"
            - title = "The {handle} item"
            - stage = "planning"
            - flags = "{flags}"
            div Talk {{
                list Comments {{
{said}                }}
            }}
        }}
"""


def _with(*items):
    server = WritingServer()
    server.people = lambda t: []
    server.texts[DOC] = server.texts[DOC].replace("    - Items {\n", "    - Items {\n" + "".join(items), 1)
    return server


def test_controls_are_read_as_overseer_draws_them():
    body = ("- ( ) A\n- (x) B <@owner>\n\ntext\n\n- (x) C <@bob> <@owner>\n  - ( ) nested\n- ( ) D\n"
            "> - [x] quoted box <@owner>\n- [ ] box\n- (+2) a vote\n```\n- ( ) code\n```\n")
    selectors, boxes = tracker.controls(body)
    assert [[(d, w) for d, w, _ in s] for s in selectors] == [
        [(False, "A"), (True, "B")], [(True, "C"), (False, "D")], [(False, "nested")]]
    assert selectors[1][0][2] == ["bob", "owner"]
    assert [(d, w, s) for d, w, s in boxes] == [(True, "quoted box", ["owner"]), (False, "box", [])]


@pytest.mark.parametrize("body,answer", [
    (CHOSEN, [("**B** - the loop (recommended)", ["owner"])]),
    ("Agree?\n\n- [x] Yes, as recommended <@owner>", [("Yes, as recommended", ["owner"])]),
    # Signed by the author too: only the others are the answer.
    ("- [x] Fine <@agent> <@owner>", [("Fine", ["owner"])]),
])
def test_a_decided_question_is_an_answer(body, answer):
    assert tracker.click_answer({"author": "agent", "body": body}) == answer


@pytest.mark.parametrize("body", [
    "No controls at all, only - (x) words.",
    CHOSEN.replace("- (x) **B** - the loop (recommended) <@owner>", "- ( ) **B**"),  # nothing chosen
    CHOSEN + "\n\n- [ ] And this?",                                                # a box left
    "- [x] Ticked as it was written",                                              # signed by no one
    "- (x) Chosen by its author <@agent>\n- ( ) Other",                            # by the author
    "- (+3) Only votes",
])
def test_an_undecided_question_is_not(body):
    assert tracker.click_answer({"author": "agent", "body": body}) is None


def test_answered_lifts_the_flag_and_says_so(capsys):
    server = _with(_asked("q1", "An older one.", CHOSEN),
                   _asked("q2", CHOSEN, ("owner", "I'd rather talk about it.")),  # a person spoke after
                   _asked("q3", CHOSEN.replace("(x)", "( )")),                     # not answered yet
                   _asked("q4", CHOSEN, flags="auto"),                             # not asked at all
                   _asked("q5", "- [x] Box <@owner>", "A later note, no controls."))  # not the last
    t = tracker.Tracker(DOC, server)
    tracker.next_item(t, Namespace(owner=None, prefer=None, assigned_only=False))
    assert json.loads(capsys.readouterr().out)["answered"] == ["q1"]
    tracker.answered(tracker.Tracker(DOC, server), Namespace(handles=[]))
    assert json.loads(capsys.readouterr().out) == {"lifted": ["q1"]}
    assert server.sets == [(DOC, "project/Items/[q1]/flags", {"String": "auto"})]
    [(_, address, fields)] = server.appends
    assert address == "project/Items/[q1]/Talk/Comments"
    assert "`asked` flag off" in fields["body"]["String"] and "**B** - the loop (recommended) - <@owner>" in fields["body"]["String"]
    # Signed as a loop's, so the chip it repeats never makes the item the owner's.
    assert fields["status"]["String"]


def test_answered_lifts_only_the_items_named(capsys):
    server = _with(_asked("q1", CHOSEN), _asked("q2", CHOSEN))
    tracker.answered(tracker.Tracker(DOC, server), Namespace(handles=["q2"]))
    assert json.loads(capsys.readouterr().out) == {"lifted": ["q2"]}
    assert [a for _, a, _ in server.sets] == ["project/Items/[q2]/flags"]


def _flagged_item(handle, stage, flags="", parent=""):
    lines = [f'            - added = "2026-10-01T00:00:00+00:00"', f'            - handle = "{handle}"',
             f'            - title = "The {handle} item"', f'            - stage = "{stage}"']
    if parent:
        lines.append(f'            - parent = "{parent}"')
    if flags:
        lines.append(f'            - flags = "{flags}"')
    return "        - {\n" + "\n".join(lines) + "\n        }\n"


def test_the_loops_question_is_asked_at_testing_too(capsys):
    # Item triage-before-dirty-tree-repair: a build is at testing by the time its push fails.
    server = _with(_flagged_item("built", "testing", "review"), _flagged_item("idle", "ready"),
                   _flagged_item("kept", "testing", "manual"), _flagged_item("waits", "planning", "asked"),
                   _flagged_item("split", "parts"), _flagged_item("shelved", "later"))
    t = tracker.Tracker(DOC, server)
    for handle in ["built", "idle"]:
        tracker.ask_unpushed(t, Namespace(handle=handle, question="Finish it?"))
    assert server.sets == [(DOC, "project/Items/[built]/stage", {"String": "planning"}),
                           (DOC, "project/Items/[built]/flags", {"String": "review, asked"}),
                           (DOC, "project/Items/[idle]/stage", {"String": "planning"}),
                           (DOC, "project/Items/[idle]/flags", {"String": "asked"})]
    for handle in ["kept", "waits", "split", "shelved"]:
        with pytest.raises(SystemExit, match="leave it"):
            tracker.ask_unpushed(t, Namespace(handle=handle, question="Finish it?"))
    # An agent's own question is still refused there.
    with pytest.raises(SystemExit, match="is at testing"):
        tracker.ask(t, Namespace(handle="built", question="Finish it?"))
    assert len(server.appends) == 2


def _finishing_server(version, flags):
    """The fixtures with a template of that version declaring those flags, and items at testing
    flagged every way that matters to finishing - and one with an open part."""
    template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
    template = template.replace("template_version (hidden=true) = 2", f"template_version (hidden=true) = {version}")
    entries = "".join(f'        - {{\n            - tag = "{flag}"\n        }}\n' for flag in flags)
    template = template.replace("    list Discussion", f'    list Flags (entry=<Label>, key="tag") {{\n{entries}    }}\n'
                                "    list Discussion", 1)
    server = StubServer(template)
    items = (_flagged_item("plain", "testing") + _flagged_item("reviewed", "testing", "review") +
             _flagged_item("manual", "testing", "manual") + _flagged_item("asked", "testing", "asked") +
             _flagged_item("trusted", "testing", "trusted") + _flagged_item("readied", "ready") +
             _flagged_item("whole", "testing") + _flagged_item("piece", "planning", parent="whole"))
    server.texts[DOC] = server.texts[DOC].replace("    - Items {\n", "    - Items {\n" + items, 1)
    return server


def _finished(server):
    return [address.split("[")[1].split("]")[0] for _, address, event in server.events if event == "change"]


def test_finish_takes_every_item_at_testing_nobody_is_to_check():
    # Item autoaccept: with review in the template's flags, an item at testing is finished unless it
    # is flagged review, manual or asked - and not while it has an open part.
    server = _finishing_server(3, ["manual", "auto", "first", "asked", "discuss", "review"])
    t = tracker.Tracker(DOC, server)
    tracker.finish(t, Namespace(handle=None))
    assert _finished(server) == ["plain", "trusted"]
    for handle in ["reviewed", "manual", "asked", "readied", "whole"]:
        with pytest.raises(SystemExit) as refused:
            tracker.finish(t, Namespace(handle=handle))
        assert isinstance(refused.value.code, str)
    tracker.finish(t, Namespace(handle="plain"))
    assert _finished(server)[-1] == "plain"


def test_finish_leaves_a_claimed_item_to_the_loop_working_it():
    # Item finish-after-push: a loop lets go of its item only once its work is pushed, and
    # finishing it sooner frees the items after it before that work is upstream.
    server = _finishing_server(3, ["manual", "auto", "first", "asked", "discuss", "review"])
    server.texts[DOC] = server.texts[DOC].replace('            - handle = "plain"\n',
                                                  '            - handle = "plain"\n            - working = true\n', 1)
    t = tracker.Tracker(DOC, server)
    tracker.finish(t, Namespace(handle=None))
    assert _finished(server) == ["trusted"]
    with pytest.raises(SystemExit) as refused:
        tracker.finish(t, Namespace(handle="plain"))
    assert "claimed" in refused.value.code


def test_finish_on_a_template_from_before_review_takes_only_trusted_items():
    # Item trusted-item, kept for a version-2 template: only an item flagged trusted is finished.
    server = _finishing_server(2, ["manual", "auto", "first", "asked", "discuss", "trusted"])
    t = tracker.Tracker(DOC, server)
    tracker.finish(t, Namespace(handle=None))
    assert _finished(server) == ["trusted"]
    with pytest.raises(SystemExit):
        tracker.finish(t, Namespace(handle="plain"))


def test_finish_on_a_template_with_no_flags_list_takes_only_trusted_items():
    server = _finishing_server(2, [])
    server.texts[TEMPLATE] = server.texts[TEMPLATE].replace('    list Flags (entry=<Label>, key="tag") {\n    }\n', "")
    tracker.finish(tracker.Tracker(DOC, server), Namespace(handle=None))
    assert _finished(server) == ["trusted"]


def _review_server(version, flags):
    """The finishing fixtures, with what tracker.py appends - entries, comments - recorded too."""
    server = _finishing_server(version, flags)
    server.appends = []
    server.append = lambda name, address, fields: server.appends.append((name, address, fields))
    return server


def _flags_set(server):
    return [value for _, address, value in server.sets if address.endswith("/flags")]


V3_FLAGS = ["manual", "auto", "first", "asked", "discuss", "review"]


def test_move_review_flags_the_item_with_its_note(capsys):
    # Item agent-review: an agent flags an item review itself, so the loop leaves it at testing.
    server = _review_server(3, V3_FLAGS)
    t = tracker.Tracker(DOC, server)
    tracker.move(t, Namespace(handle="readied", stage="testing", complexity=None, note="Read the report below.",
                              points=None, review=True))
    assert _flags_set(server) == [{"String": "review"}]
    assert any(address.endswith("/stage") and value == {"String": "testing"} for _, address, value in server.sets)
    assert ", flagged review" in capsys.readouterr().out


def test_move_review_keeps_the_other_flags_and_never_doubles_it():
    server = _review_server(3, V3_FLAGS)
    server.texts[DOC] = server.texts[DOC].replace('- handle = "readied"', '- handle = "readied"\n            - flags = "first"')
    t = tracker.Tracker(DOC, server)
    tracker.move(t, Namespace(handle="readied", stage="testing", complexity=None, note="Check it.", points=None,
                              review=True))
    assert _flags_set(server) == [{"String": "first, review"}]
    server = _review_server(3, V3_FLAGS)
    server.texts[DOC] = server.texts[DOC].replace('- handle = "readied"', '- handle = "readied"\n            - flags = "review"')
    tracker.move(tracker.Tracker(DOC, server), Namespace(handle="readied", stage="testing", complexity=None,
                                                         note="Check it.", points=None, review=True))
    assert _flags_set(server) == []


@pytest.mark.parametrize("note", [None, ""])
def test_move_review_without_a_note_is_refused(note):
    server = _review_server(3, V3_FLAGS)
    with pytest.raises(SystemExit, match="--review with no --note"):
        tracker.move(tracker.Tracker(DOC, server), Namespace(handle="readied", stage="testing", complexity=None,
                                                             note=note, points=None, review=True))
    assert server.sets == [] and server.appends == []


def _complexity_set(server):
    return [value for _, address, value in server.sets if address.endswith("/complexity")]


def _moving(**given):
    fields = dict(handle="piece", stage="ready", complexity=None, note=None, points=None, review=False)
    fields.update(given)
    return Namespace(**fields)


def test_move_keeps_a_complexity_set_already():
    # Item cmap: once an item has a complexity - the owner's, filed with it - a triage never
    # overrides it; the same value again goes through, and so does a move that gives none.
    server = _review_server(3, V3_FLAGS)
    server.texts[DOC] = server.texts[DOC].replace('- handle = "piece"', '- handle = "piece"\n            - complexity = "high"')
    t = tracker.Tracker(DOC, server)
    with pytest.raises(SystemExit, match="high, set already"):
        tracker.move(t, _moving(complexity="low"))
    assert server.sets == [] and server.appends == []
    tracker.move(t, _moving(complexity="high"))
    assert _complexity_set(server) == [{"String": "high"}]
    server.sets.clear()
    tracker.move(t, _moving())
    assert _complexity_set(server) == []
    assert any(address.endswith("/stage") and value == {"String": "ready"} for _, address, value in server.sets)


def test_move_gives_an_unassigned_item_its_complexity():
    server = _review_server(3, V3_FLAGS)
    t = tracker.Tracker(DOC, server)
    with pytest.raises(SystemExit, match="goes to ready with its complexity"):
        tracker.move(t, _moving())
    tracker.move(t, _moving(complexity="medium"))
    assert _complexity_set(server) == [{"String": "medium"}]


def test_review_on_a_template_from_before_it_is_refused():
    server = _review_server(2, ["manual", "auto", "first", "asked", "discuss", "trusted"])
    t = tracker.Tracker(DOC, server)
    with pytest.raises(SystemExit, match="no review flag"):
        tracker.move(t, Namespace(handle="readied", stage="testing", complexity=None, note="Check it.", points=None,
                                  review=True))
    with pytest.raises(SystemExit, match="no review flag"):
        tracker.file(t, _filing(note="Check it.", review=True))
    assert server.sets == [] and server.appends == []


def _filing(**given):
    fields = dict(handle="followup", title="A follow-up", labels=None, points=1, parent=None, after=None, note=None,
                  ask=None, into=None, review=False)
    fields.update(given)
    return Namespace(**fields)


def _filed_flags(server):
    return [fields.get("flags") for _, address, fields in server.appends if address.endswith("/Items")]


def test_file_review_flags_the_new_item(monkeypatch, capsys):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    monkeypatch.setenv("AGENTIC_LOOP", "1")
    # The stub keeps no entry it is sent, so the new item's comments have nowhere to go.
    monkeypatch.setattr(tracker, "add_comment", lambda *given, **named: "comment added")
    server = _review_server(3, V3_FLAGS)
    tracker.file(tracker.Tracker(DOC, server), _filing(note="What to read: the findings.", review=True))
    assert _filed_flags(server) == [{"String": "auto, review"}]
    assert "flagged auto, review" in capsys.readouterr().out
    server = _review_server(3, V3_FLAGS)
    tracker.file(tracker.Tracker(DOC, server), _filing(note="Findings.", ask="Which way?", review=True))
    assert _filed_flags(server) == [{"String": "auto, asked, review"}]


def test_file_review_without_a_note_is_refused(monkeypatch):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    server = _review_server(3, V3_FLAGS)
    with pytest.raises(SystemExit, match="--review with no --note"):
        tracker.file(tracker.Tracker(DOC, server), _filing(review=True))
    assert server.appends == []


# Item file-for: file --for sets the new item's `for` column, for an account the server keeps.
def _filed_assignees(server):
    return [fields.get("assignee") for _, address, fields in server.appends if address.endswith("/Items")]


def test_file_for_sets_the_items_assignee(monkeypatch, capsys):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    monkeypatch.setattr(tracker, "add_comment", lambda *given, **named: "comment added")
    server = _review_server(3, V3_FLAGS)
    server.people = lambda t: [("ap31", "Axel"), ("blender_ap31", "Blender")]
    tracker.file(tracker.Tracker(DOC, server), _filing(for_="blender_ap31"))
    assert _filed_assignees(server) == [{"String": "blender_ap31"}]
    assert "filed followup for blender_ap31" in capsys.readouterr().out
    # Without --for the column is left as the template has it: for no one.
    server = _review_server(3, V3_FLAGS)
    tracker.file(tracker.Tracker(DOC, server), _filing())
    assert _filed_assignees(server) == [None]


def test_file_for_an_unknown_account_is_refused_and_files_nothing(monkeypatch):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    server = _review_server(3, V3_FLAGS)
    server.people = lambda t: [("ap31", "Axel"), ("blender_ap31", "Blender")]
    with pytest.raises(SystemExit, match="no account blendr_ap31 .*its accounts are ap31, blender_ap31"):
        tracker.file(tracker.Tracker(DOC, server), _filing(for_="blendr_ap31"))
    assert server.appends == []


# Item tracker-advanced: tracker.py topic starts a Discussion topic.
class TopicServer(WritingServer):
    """The writing stub, which also writes an appended topic into the document, as the server does."""

    def append(self, name, address, fields):
        super().append(name, address, fields)
        if address == "project/Discussion":
            lines = "".join(f'            - {k} = "{next(iter(v.values()))}"\n' for k, v in fields.items())
            entry = f"        - {{\n{lines}        }}\n"
            self.texts[DOC] = self.texts[DOC].replace("    - Discussion {\n", "    - Discussion {\n" + entry, 1)


def _topic(server, note=None, handle="fresh", title="A new thing to talk over"):
    t = tracker.Tracker(DOC, server)
    tracker.topic(t, Namespace(handle=handle, title=title, note=note))
    return tracker.Tracker(DOC, server)


def test_topic_appends_to_the_discussion_list_with_its_first_comment(capsys, monkeypatch):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    server = TopicServer()
    t = _topic(server, note="Why <#alpha> is `odd`.")
    first, second = server.appends
    assert first[:2] == (DOC, "project/Discussion")
    assert list(first[2]) == ["added", "touched_at", "handle", "owner", "title"]
    assert first[2]["owner"] == {"String": "agent"}
    assert first[2]["title"] == {"String": "A new thing to talk over"}
    assert second[:2] == (DOC, "project/Discussion/[fresh]/Talk/Comments")
    assert second[2]["body"] == {"String": "Why <#alpha> is `odd`."}
    assert "topic fresh started; comment added" in capsys.readouterr().out
    # A mention of it in any other comment is titled from then on.
    assert tracker.with_titles(t, "See <:fresh>.") == "See <:fresh> (A new thing to talk over)."


def test_topic_in_a_tracker_with_no_discussion_yet_goes_to_the_roots_list(capsys, monkeypatch):
    monkeypatch.delenv("OVERSEER_ITEM", raising=False)
    server = WritingServer()
    server.texts[DOC] = server.texts[DOC].replace(DISCUSSION, "", 1)
    assert tracker.Tracker(DOC, server).topics() == []
    tracker.topic(tracker.Tracker(DOC, server), Namespace(handle="fresh", title="T", note=None))
    [(doc, address, fields)] = server.appends
    assert address == "project/Discussion" and fields["handle"] == {"String": "fresh"}
    assert "topic fresh started" in capsys.readouterr().out


def test_topic_is_the_owner_of_the_item_the_session_works(monkeypatch):
    monkeypatch.setenv("OVERSEER_ITEM", "alpha")
    server = TopicServer()
    server.texts[DOC] = server.texts[DOC].replace('- handle = "alpha"\n', '- handle = "alpha"\n            - owner = "ap31"\n', 1)
    _topic(server)
    assert server.appends[0][2]["owner"] == {"String": "ap31"}


@pytest.mark.parametrize("handle", ["alpha", "naming"])
def test_topic_refuses_a_handle_an_item_or_a_topic_has(handle):
    server = TopicServer()
    with pytest.raises(SystemExit, match="is taken"):
        _topic(server, handle=handle)
    assert server.appends == []


def test_topic_refuses_a_handle_an_item_had():
    server = TopicServer()
    server.texts[DOC] = server.texts[DOC].replace("    - History {\n", '    - History {\n        - {\n            - handle = "old"\n            - title = "Done"\n            - stage = "finished"\n        }\n', 1)
    assert [f["handle"] for *_, f in tracker.Tracker(DOC, server).closed()] == ["old"]
    with pytest.raises(SystemExit, match="is taken"):
        _topic(server, handle="old")


def test_topic_refuses_a_bad_handle_and_a_tracker_without_the_tab():
    with pytest.raises(SystemExit, match="lower case"):
        _topic(TopicServer(), handle="Not Ok")
    template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
    template = "\n".join(l for l in template.splitlines() if "list Discussion" not in l)
    with pytest.raises(SystemExit, match="no Discussion tab"):
        _topic(StubServer(template))


def _closed_entry(handle, rating=None):
    lines = [f'            - handle = "{handle}"', f'            - title = "The {handle} item"',
             '            - finished_at = "2026-12-01T00:00:00+00:00"']
    if rating is not None:
        lines.append(f"            - rating = {rating}")
    return "        - {\n" + "\n".join(lines) + "\n        }\n"


class RatedServer(StubServer):
    """The fixtures with a template of version 4 and closed items: two in the tracker's own text,
    one with a rating, and a rated one in a part file of its History."""

    PART = "agent/proj.History.2026-W49.os"

    def __init__(self):
        template = (FIXTURES / "project_template.os").read_text(encoding="utf-8")
        super().__init__(template.replace("template_version (hidden=true) = 2", "template_version (hidden=true) = 4"))
        self.texts[DOC] = self.texts[DOC].replace(
            "    - History {\n", "    - History {\n" + _closed_entry("rated", 5) + _closed_entry("unrated"), 1)
        self.texts[self.PART] = "list History {\n" + _closed_entry("parted", 2) + "}\n"

    def source(self, name):
        return dict(super().source(name), parts={"History": [self.PART]} if name == DOC else {})

    def documents(self):
        return [DOC]


@pytest.mark.parametrize("handle, rating", [("rated", "5"), ("unrated", None), ("parted", "2")])
def test_show_prints_the_rating_a_closed_item_writes(handle, rating, capsys):
    out = _shown(RatedServer(), handle, capsys)
    printed = [line.split() for line in out.splitlines() if line.startswith("rating")]
    # An unwritten rating is the template's own, and gets no line, as any other field.
    assert printed == ([["rating", rating]] if rating else [])
    shown = _shown(RatedServer(), handle, capsys, as_json=True)
    assert shown["closed"] and shown.get("rating") == rating
