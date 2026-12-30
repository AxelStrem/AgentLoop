"""The order and the groups the page shows the loops in (item loop-tree): what of them loads, and that
the page's saves, a rename and a deletion keep them right."""
import json
import threading

import pytest

from agentloop import config, server

from test_read_definition import call

TREE = [{"name": "Games", "loops": ["b", {"name": "Old", "loops": ["c"]}]}, "a"]


def raw(tree=None):
    made = {"format": 1, "workers": [{"name": "w"}],
            "loops": [{"name": n, "tracker": f"me/projects/{n}.os", "worker": "w"} for n in "abcd"]}
    return made if tree is None else {**made, "loopTree": tree}


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "home"))
    config.save_settings(raw(TREE))
    made = server.Server(0, token="t" * 24)
    threading.Thread(target=made.serve_forever, daemon=True).start()
    yield made
    made.shutdown()
    made.server_close()


def saved():
    return json.loads(config.paths().settings.read_text(encoding="utf-8"))["loopTree"]


def test_a_name_no_loop_has_or_one_there_already_is_passed_over(tmp_path):
    settings = config.parse_settings(raw(["gone", "a", {"name": " G ", "loops": ["a", "b"]}]), tmp_path / "settings.json")
    assert settings.loop_tree == ["a", {"name": "G", "loops": ["b"]}]
    assert config.parse_settings(raw(), tmp_path / "settings.json").loop_tree == []


@pytest.mark.parametrize("tree, field", [
    ({}, "loopTree"),
    ([1], "loopTree[0]"),
    ([{"name": " ", "loops": []}], "loopTree[0].name"),
    ([{"name": "G"}], "loopTree[0].loops"),
    (["a", {"name": "G", "loops": [{"name": "H", "loops": []}, {"name": "H ", "loops": []}]}], "loopTree[1].loops[1].name"),
])
def test_a_wrong_tree_is_refused_where_it_is_wrong(tmp_path, tree, field):
    with pytest.raises(config.ConfigError) as refused:
        config.parse_settings(raw(tree), tmp_path / "settings.json")
    assert refused.value.field == field


def test_one_name_in_two_groups_is_two_groups(tmp_path):
    tree = [{"name": "G", "loops": [{"name": "G", "loops": []}]}, {"name": "H", "loops": [{"name": "G", "loops": []}]}]
    assert config.parse_settings(raw(tree), tmp_path / "settings.json").loop_tree == tree


def test_the_page_saves_the_tree_from_the_version_it_read(page):
    _, read = call(page, "GET", "/api/loops")
    assert read["tree"] == TREE
    new = ["d", {"name": "G", "loops": []}]
    status, answer = call(page, "PUT", "/api/loop-tree", {"version": read["version"], "tree": new})
    assert status == 200 and answer["tree"] == new and saved() == new
    _, after = call(page, "GET", "/api/loops")
    assert after["version"] == answer["version"] and after["tree"] == new
    assert [l["name"] for l in after["loops"]] == ["a", "b", "c", "d"]
    status, _ = call(page, "PUT", "/api/loop-tree", {"version": read["version"], "tree": []})
    assert status == 409 and saved() == new
    status, _ = call(page, "PUT", "/api/loop-tree", {"version": answer["version"], "tree": [{"name": ""}]})
    assert status == 400 and saved() == new
    assert call(page, "PUT", "/api/loop-tree", {"tree": []})[0] == 400


def test_a_renamed_loop_keeps_its_place_and_a_deleted_one_leaves_it(page):
    _, read = call(page, "GET", "/api/loops")
    status, _ = call(page, "PUT", "/api/loops/c", {"version": read["version"], "loop": {"name": "z", "tracker": "me/projects/c.os", "worker": "w"}})
    assert status == 200 and saved() == [{"name": "Games", "loops": ["b", {"name": "Old", "loops": ["z"]}]}, "a"]
    status, _ = call(page, "DELETE", "/api/loops/b", {})
    assert status == 200 and saved() == [{"name": "Games", "loops": [{"name": "Old", "loops": ["z"]}]}, "a"]
