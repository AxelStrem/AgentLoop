"""A project names the projects it uses, and each says what it is to them (item uses)."""

from pathlib import Path

import pytest

from agentloop import config, definition, session


def field(name, value):
    return {"name": name, "parameters": {"value": {"String": value}}}


def entry(**fields):
    return {"children": [field(k, v) for k, v in fields.items()]}


def node(*children):
    return {"children": list(children)}


BASE = (field("description", "A game."), {"name": "Repos", "children": [entry(name="game")]})


def test_summary_and_uses_are_read_only_when_given():
    plain = definition.from_node(node(*BASE), "x")
    assert "summary" not in plain and "uses" not in plain

    raw = definition.from_node(node(*BASE, field("summary", " A game. \n"),
                                    {"name": "Uses", "children": [entry(name="engine", about="pinned at 4.3"), entry(name="vm")]}), "x")
    assert raw["summary"] == "A game."
    assert raw["uses"] == [{"name": "engine", "about": "pinned at 4.3"}, {"name": "vm"}]
    config.check_project(raw, "x")


def test_a_project_used_twice_is_refused():
    raw = definition.from_node(node(*BASE, {"name": "Uses", "children": [entry(name="vm"), entry(name="vm")]}), "x")
    with pytest.raises(config.ConfigError, match="twice"):
        config.check_project(raw, "x")


def test_a_neighbour_is_in_the_same_folder():
    assert definition.neighbour("ap31/projects/game.os", "engine") == "ap31/projects/engine.os"
    assert definition.neighbour("game.os", "engine") == "engine.os"


def test_read_uses_takes_each_summary_and_falls_back_to_the_last_read(tmp_path, monkeypatch):
    answers = {
        "f/engine.os": {"summary": "The engine.", "repos": [{"name": "engine", "url": "https://x/engine.git"}, {"name": "docs"}]},
        "f/vm.os": config.ConfigError("f/vm.os definition", "definition", "the server refused the agents' key (403)"),
    }

    def fetch(server, key, tracker, timeout=30.0):
        answer = answers[tracker]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(definition, "fetch", fetch)
    uses = [{"name": "engine", "about": "pinned"}, {"name": "vm"}]
    found = definition.read_uses("s", Path("k"), "f/game.os", uses, tmp_path)
    assert found[0] == {"name": "engine", "note": "pinned", "summary": "The engine.", "problem": None,
                        "repos": [{"name": "engine", "url": "https://x/engine.git"}, {"name": "docs", "url": ""}]}
    assert "403" in found[1]["problem"]

    def away(server, key, tracker, timeout=30.0):
        raise definition.Unreachable("the server could not be reached (URLError)")

    monkeypatch.setattr(definition, "fetch", away)
    again = definition.read_uses("s", Path("k"), "f/game.os", uses, tmp_path)
    assert again[0]["summary"] == "The engine." and again[0]["problem"] is None
    assert "could not be reached" in again[1]["problem"]


def test_the_section_names_each_project_its_repositories_and_how_to_file_there(tmp_path):
    engine = tmp_path / "engine"
    engine.mkdir()
    text = session.builds_on([
        {"name": "engine", "note": "pinned at 4.3", "summary": "The engine.\r\nSee docs/api.md.", "problem": None,
         "repos": [{"name": "engine", "url": "https://x/engine.git"}, {"name": "tools", "url": "https://x/tools.git"}, {"name": "bare", "url": ""}]},
        {"name": "vm", "note": "", "summary": "", "problem": None, "repos": []},
        {"name": "gone", "note": "", "summary": "", "problem": "its definition could not be read", "repos": []},
    ], {"engine": engine}, {})
    assert text.startswith("# Projects this one builds on")
    assert "--into <project>" in text
    assert "## engine\n\nThe engine.\nSee docs/api.md.\n\nFor this project: pinned at 4.3" in text
    assert f"`engine`: `{engine.resolve().as_posix()}` on this machine" in text
    assert "`tools`: https://x/tools.git" in text
    assert "bare" not in text
    assert "## vm\n\n(Its definition says nothing of itself" in text
    assert "## gone\n\n(What it says of itself is missing: its definition could not be read.)" in text
    assert session.builds_on([], {}, {}) == ""


def test_the_section_goes_after_the_description_unfilled(tmp_path):
    dest = session.write_system_file(tmp_path / "system.md", "AUTO {x}", "Mine {x}", values={"x": "here"},
                                     uses="# Projects this one builds on\n\nTheirs {x}\n")
    text = dest.read_text(encoding="utf-8")
    assert text.index("# What the project is\n\nMine here") < text.index("# Projects this one builds on")
    assert "Theirs {x}" in text
    plain = session.write_system_file(tmp_path / "plain.md", "AUTO", "Mine").read_text(encoding="utf-8")
    assert plain.endswith("# What the project is\n\nMine\n")
