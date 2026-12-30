"""A `codex exec` that thinks nothing (item codex-engine): it does what FAKE_CODEX lists, a JSON file
of runs, the first one not done yet each time it is started. It reads its profile as Codex does,
puts each call before the hook the profile names, in the shell Codex runs one in, and writes the
stream codex-cli 0.178.0 wrote when it was tried.

A run is a list of steps: ["shell", command], ["mcp", server, tool, arguments], ["say", text],
["fail", message], ["unhooked", command], a command whose hook Codex did not run, ["run", argv], a
command that is really run, in the session's folder, where the others are only said to be, or
["aside", text], a line on stderr, ["wait", seconds], or
["limits", rate_limits], what the rollout says of the account's limits from there on. One that ends in no
failure ends with its turn completed. Its rollout holds the lines of a real one that are read (item
codex-usage), its model the one named with `-m`, else `made-up`.

As `codex app-server` it answers `account/rateLimits/read` with the first of the script's `asked`,
the last of them again and again, and with an error when there is none. `codex login status` says
that it is logged in, and `codex debug models --bundled` gives a catalog of two models, one of them plain
(item opencode-go)."""
import json
import os
import subprocess
import sys
import time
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


def app_server() -> int:
    script = Path(os.environ["FAKE_CODEX"])
    for line in sys.stdin:
        given = json.loads(line)
        if given["method"] == "initialize":
            say(id=given["id"], result={"userAgent": "fake"})
            say(method="remoteControl/status/changed", params={"status": "disabled"})
        elif given["method"] == "account/rateLimits/read":
            runs = json.loads(script.read_text())
            asked = runs.get("asked") or []
            if asked:
                say(id=given["id"], result=asked[0])
                runs["asked"] = asked[1:] or asked
                script.write_text(json.dumps(runs))
            else:
                say(id=given["id"], error={"code": -32600, "message": "codex account authentication required to read rate limits"})
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if argv == ["app-server"]:
        return app_server()
    if argv == ["login", "status"]:
        print("Logged in using ChatGPT", file=sys.stderr)
        return 0
    if argv == ["debug", "models", "--bundled"]:
        say(models=[{"slug": "newest", "use_responses_lite": True}, {
            "slug": "gpt-5.5", "use_responses_lite": False, "context_window": 272000, "shell_type": "unified_exec",
            "support_verbosity": True, "base_instructions": "You are Codex, a coding agent based on GPT-5. Work."}])
        return 0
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
    limits = None

    def save(kind: str, **payload) -> None:
        with saved.open("a") as rollout:
            rollout.write(json.dumps({"timestamp": "2026-12-17T10:00:00.000Z", "type": kind, "payload": payload}) + "\n")

    def count() -> None:
        turns = runs.get("turns", 0)
        used = lambda n: {"input_tokens": 100 * n, "cached_input_tokens": 40 * n, "cache_write_input_tokens": 0,  # noqa: E731
                          "output_tokens": 10 * n, "reasoning_output_tokens": 0, "total_tokens": 110 * n}
        info = {"total_token_usage": used(turns), "last_token_usage": used(1), "model_context_window": 258400} if turns else None
        save("event_msg", type="token_count", info=info, rate_limits=limits)

    save("turn_context", model=argv[argv.index("-m") + 1] if "-m" in argv else "made-up", effort="high")

    say(type="thread.started", thread_id=name)
    say(type="item.completed", item={"id": "item_0", "type": "error", "severity": "warning", "message": "hooks run without review"})
    say(type="turn.started")
    failed = None
    for n, (kind, *rest) in enumerate(steps, 1):
        item = {"id": f"item_{n}"}
        if kind == "say":
            say(type="item.completed", item={**item, "type": "agent_message", "text": rest[0]})
        elif kind == "aside":
            print(rest[0], file=sys.stderr, flush=True)
        elif kind == "wait":
            time.sleep(rest[0])
        elif kind == "fail":
            failed = rest[0]
        elif kind == "limits":
            limits = rest[0]
            count()
        elif kind == "mcp":
            server, tool, given = rest
            if hooked(profile, f"mcp__{server}__{tool}", given):
                item.update(type="mcp_tool_call", server=server, tool=tool, arguments=given)
                say(type="item.started", item={**item, "status": "in_progress"})
                say(type="item.completed", item={**item, "status": "completed"})
        elif kind == "run":
            command = subprocess.list2cmdline(rest[0])
            if hooked(profile, "Bash", {"command": command}):
                item.update(type="command_execution", command=command)
                say(type="item.started", item={**item, "exit_code": None, "status": "in_progress"})
                done = subprocess.run(rest[0], capture_output=True, text=True, encoding="utf-8")
                say(type="item.completed", item={**item, "exit_code": done.returncode, "status": "completed",
                                                 "aggregated_output": done.stdout + done.stderr})
        elif kind == "unhooked" or hooked(profile, "Bash", {"command": rest[0]}):
            item.update(type="command_execution", command=f"/bin/bash -lc '{rest[0]}'")
            say(type="item.started", item={**item, "exit_code": None, "status": "in_progress"})
            say(type="item.completed", item={**item, "exit_code": 0, "status": "completed"})
        else:
            say(type="item.completed", item={**item, "type": "tool_call", "tool": "exec_command"})
    # What a turn says it used is the whole session's, so it grows with each run that ends well.
    if failed is None:
        runs["turns"] = runs.get("turns", 0) + 1
    count()
    script.write_text(json.dumps(runs))
    if failed is not None:
        say(type="turn.failed", error={"message": failed})
        return 1
    say(type="turn.completed", usage={"input_tokens": 100 * runs["turns"], "cached_input_tokens": 40 * runs["turns"],
                                      "cache_write_input_tokens": 0, "output_tokens": 10 * runs["turns"]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
