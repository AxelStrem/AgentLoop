"""A project's setup script is told the loop's clones, and run again for one it has not seen."""

import pytest

from agentloop import config, setup

SCRIPT = '''import os
print("clones", os.environ["AGENTLOOP_REPOS"].splitlines())
'''


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "env_dir", lambda project: tmp_path / "data" / project / "env")
    script = tmp_path / "setup.py"
    script.write_text(SCRIPT, encoding="utf-8")
    return script, {"file": "setup.py", "sha256": "a"}


def _run(tool, repos):
    said = []
    setup.run("p", tool[0], tool[1], said.append, repos=repos)
    return said


def test_the_script_is_given_the_clones(tool, tmp_path):
    repos = [tmp_path / "one", tmp_path / "two"]
    assert _run(tool, repos) == [f"clones {[repo.as_posix() for repo in repos]}"]
    assert not setup.due("p", tool[1], repos) and not setup.due("p", tool[1], repos[1:])


def test_a_second_loops_clone_is_set_up_too_and_the_first_stays_so(tool, tmp_path):
    one, two = [tmp_path / "one"], [tmp_path / "two"]
    _run(tool, one)
    assert setup.due("p", tool[1], two)
    _run(tool, two)
    assert not setup.due("p", tool[1], one) and not setup.due("p", tool[1], two)


def test_a_changed_script_is_run_for_each_clone_again(tool, tmp_path):
    one, two = [tmp_path / "one"], [tmp_path / "two"]
    _run(tool, one)
    changed = {**tool[1], "sha256": "b"}
    _run((tool[0], changed), two)
    assert setup.due("p", changed, one) and not setup.due("p", changed, two)


def test_a_record_from_before_clones_were_kept_asks_for_no_new_run(tool, tmp_path):
    _run(tool, [])
    kept = setup.record("p")
    del kept["repos"]
    config.save_json(setup.record_path("p"), kept)
    assert not setup.due("p", tool[1], [tmp_path / "one"])
