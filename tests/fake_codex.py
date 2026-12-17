"""A `codex exec` that thinks nothing (item codex-engine): it does what FAKE_CODEX lists, a JSON file
of runs, the first one not done yet each time it is started. It reads its profile as Codex does,
puts each call before the hook the profile names, in the shell Codex runs one in, and writes the
stream codex-cli 0.178.0 wrote when it was tried.

A run is a list of steps: ["shell", command], ["mcp", server, tool, arguments], ["say", text],
["fail", message], or ["unhooked", command], a command whose hook Codex did not run. One that ends
in no failure ends with its turn completed."""
import json
import os
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path


def say(**event):
    print(json.dumps(event), flush=True)


def hooked(profile: dict, tool: str, given: dict) -> bool:
    """Whether the profile's hook lets the call through: any exit code but 2 does, as Codex has it."""
    command = profile["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    shell = ["powershell", "-NoProfile", "-Command"] if os.name == "nt" else ["sh", "-c"]
    done = subprocess.run([*shell, command], input=json.dumps({"tool_name": tool, "tool_input": given}).encode(),
                          capture_output=True)
    return done.returncode != 2


def main() -> int:
    argv = sys.argv[1:]
    prompt = sys.stdin.read()
    home = Path(os.environ["CODEX_HOME"])
    profile = tomllib.loads((home / f"{argv[argv.index('-p') + 1]}.config.toml").read_text(encoding="utf-8"))
    script = Path(os.environ["FAKE_CODEX"])
    runs = json.loads(script.read_text())
    steps = runs["runs"].pop(0)
    name = argv[-2] if "resume" in argv else str(uuid.uuid4())
    runs.setdefault("started", []).append({"argv": argv, "prompt": prompt, "name": name})

    saved = next((home / "sessions").glob(f"*/*/*/rollout-*-{name}.jsonl"), None)
    if saved is None:
        saved = home / "sessions" / "2026" / "12" / "17" / f"rollout-2026-12-17T10-00-00-{name}.jsonl"
        saved.parent.mkdir(parents=True, exist_ok=True)
    with saved.open("a") as rollout:
        rollout.write("{}\n")

    say(type="thread.started", thread_id=name)
    say(type="item.completed", item={"id": "item_0", "type": "error", "severity": "warning", "message": "hooks run without review"})
    say(type="turn.started")
    failed = None
    for n, (kind, *rest) in enumerate(steps, 1):
        item = {"id": f"item_{n}"}
        if kind == "say":
            say(type="item.completed", item={**item, "type": "agent_message", "text": rest[0]})
        elif kind == "fail":
            failed = rest[0]
        elif kind == "mcp":
            server, tool, given = rest
            if hooked(profile, f"mcp__{server}__{tool}", given):
                item.update(type="mcp_tool_call", server=server, tool=tool, arguments=given)
                say(type="item.started", item={**item, "status": "in_progress"})
                say(type="item.completed", item={**item, "status": "completed"})
        elif kind == "unhooked" or hooked(profile, "Bash", {"command": rest[0]}):
            item.update(type="command_execution", command=f"/bin/bash -lc '{rest[0]}'")
            say(type="item.started", item={**item, "exit_code": None, "status": "in_progress"})
            say(type="item.completed", item={**item, "exit_code": 0, "status": "completed"})
        else:
            say(type="item.completed", item={**item, "type": "tool_call", "tool": "exec_command"})
    # What a turn says it used is the whole session's, so it grows with each run that ends well.
    if failed is None:
        runs["turns"] = runs.get("turns", 0) + 1
    script.write_text(json.dumps(runs))
    if failed is not None:
        say(type="turn.failed", error={"message": failed})
        return 1
    say(type="turn.completed", usage={"input_tokens": 100 * runs["turns"], "cached_input_tokens": 40 * runs["turns"],
                                      "cache_write_input_tokens": 0, "output_tokens": 10 * runs["turns"]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
