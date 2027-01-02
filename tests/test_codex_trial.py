"""A Codex account from its adding to a commit (item codex-trial), as docs/codex.md sets one up: the
commands a person gives, a tracker and its definition on overseer-server on loopback, and the fake
`codex` in the place of the program. The loop takes the item assigned to the worker's account and
leaves the rest. Skipped where no overseer-server is found."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agentloop import cli, config, loop, tools

from test_quick_add import DOC, served, shown  # noqa: F401 - served is a fixture

FAKE = Path(__file__).resolve().parent / "fake_codex.py"
TAG = "Model in Blender, in a copy you start yourself, and check the work by rendering it."


def item(handle: str, assignee: str = "", **more: str) -> str:
    fields = {"added": "2026-12-01T00:00:00+00:00", "handle": handle, "title": f"The {handle}", "stage": "ready",
              "complexity": "low", "assignee": assignee, **more}
    return "        - {\n" + "".join(f'            - {k} = "{v}"\n' for k, v in fields.items()) + "        }\n"


TRACKER = f'''<projects/project_template.os/project> project (label="Proj") {{
    - definition (source="proj.project.os/definition", lazy=false)
    - name = "Proj"
    - Items {{
{item("engine")}{item("menu", "owner")}{item("chair", "agent", labels="modelling", flags="review")}    }}
    - Labels {{
        - {{
            - tag = "modelling"
            - name = "modelling"
            div About {{
                - about = "{TAG}"
            }}
        }}
    }}
}}
'''

DEFINITION = '''<projects/project_definition.os/definition> definition {
    - description = "A game for tests."
    - Repos {
        - {
            - name = "game"
            - about = "The game and its models."
        }
    }
}
'''


@pytest.fixture
def program(tmp_path, monkeypatch) -> Path:
    """A machine with nothing set up but a program called codex: the fake, behind a script, as npm
    puts the real one behind one."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "nobody"))
    monkeypatch.setenv("AGENTLOOP_HOME", str(tmp_path / "app"))
    (tmp_path / "codex home").mkdir()
    if os.name == "nt":
        script = tmp_path / "codex.cmd"
        script.write_text(f'@"{sys.executable}" "{FAKE}" %*\n')
    else:
        script = tmp_path / "codex"
        script.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
        script.chmod(0o755)
    return script


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout


@pytest.mark.parametrize("format", [2, 1])
def test_a_modelling_loop_takes_its_own_item_and_its_work_is_committed(served, program, tmp_path, monkeypatch, capsys, format):  # noqa: F811
    """Also from a settings file of format 1, which is run as it is (item work-pick)."""
    (served.doc.parent / "proj.project.os").write_text(DEFINITION, encoding="utf-8")
    served.doc.write_text(TRACKER, encoding="utf-8")
    time.sleep(0.3)
    repo = tmp_path / "game"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.name", "T"], ["config", "user.email", "t@example.org"],
                 ["commit", "-q", "--allow-empty", "-m", "start"]):
        git(repo, *args)

    # The account, with it the first worker, then what that one's Edit on the page saves.
    assert cli.main(["accounts", "add", str(tmp_path / "codex home"), "--engine", "codex", "--name", "modeller"]) == 0
    raw = config.load_settings().raw
    raw["codex"] = str(program)
    raw["workers"][0].update(overseer={"server": served.env["OVERSEER_URL"], "keyFile": str(served.tmp / "agent.key")},
                             assignedOnly=True)
    config.save_settings(raw, config.paths().settings)
    assert cli.main(["accounts", "list"]) == 0
    assert "logged in (ChatGPT)" in capsys.readouterr().out
    assert cli.main(["add", DOC, "--worker", "main", "--name", "models", "--repo", f"game={repo}"]) == 0
    if format == 1:
        raw = config.load_settings().raw
        its, on = raw["accounts"][0], raw["workers"][0]
        config.paths().settings.write_text(json.dumps({
            "format": 1, "codex": raw["codex"], "defaults": {},
            "workers": [{**its, "overseer": on["overseer"], "assignedOnly": True, "routes": {"high": {"model": "gpt-x"}}}],
            "loops": [{**raw["loops"][0], "worker": "modeller"}]}), encoding="utf-8")
    written = config.paths().settings.read_bytes()

    script = tmp_path / "script.json"
    script.write_text(json.dumps({"runs": [[
        ["mcp", "blender", "execute_blender_code", {"code": "import bpy"}],
        ["run", [sys.executable, "-c", "open('chair.glb', 'w').write('a chair')"]],
        ["run", [sys.executable, str(tools.path("tracker.py")), "move", "chair", "testing", "--note", "Modelled."]],
        ["say", "Done.\n\nCOMMIT: chair: a chair"]]]}))
    monkeypatch.setenv("FAKE_CODEX", str(script))
    monkeypatch.setattr(loop, "COOLDOWN", 0)
    # With updates on (item brew-cli-updates): this codex is neither Homebrew's nor its own installer's,
    # so the loop says it is left as it is, and works.
    monkeypatch.setenv("AGENTLOOP_UPDATE_CLIS", "1")
    ended = cli.main(["run", "models", "--colour", "never"])
    out = capsys.readouterr().out
    assert ended == 0, out
    assert out.count("codex is not updated by AgentLoop") == 1

    started = json.loads(script.read_text())["started"]
    assert len(started) == 1 and "chair" in started[0]["prompt"] and TAG in started[0]["prompt"]
    assert git(repo, "log", "-1", "--format=%s").startswith("chair: a chair")
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["chair.glb"] and git(repo, "status", "--short") == ""
    chair = shown(served, "chair")
    assert chair["stage"] == "testing" and chair["comments"][-1]["body"] == "Modelled."
    assert [shown(served, handle)["stage"] for handle in ("engine", "menu")] == ["ready", "ready"]
    assert "takes only the items assigned to its account, agent" in out and "1 for no one is left to other loops" in out
    # No run writes the settings, whichever format they are of.
    assert config.paths().settings.read_bytes() == written and config.load_settings().converted is (format == 1)
    status = json.loads((loop.loop_dir("proj", "models") / "status.json").read_text(encoding="utf-8"))
    assert (status["worker"], status["accountName"]) == ("modeller" if format == 1 else "main", "modeller")
