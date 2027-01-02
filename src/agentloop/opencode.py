"""What OpenCode Go says of itself (item opencode-go): how much of an account's allowance is used, and
which models it has, with what each takes and costs. The engine that runs sessions on it is
`OpenCode`, in engine.py: Codex CLI, with Go as its model provider.

- **Usage** is asked of an address of its own, with the account's key and no model call. Its three
  meters, `rolling`, `weekly` and `monthly`, are put in the shape of Claude's rate report (`rate`).
- **The models** need no key to list. The list is kept in the data folder for a day; when it cannot be
  had anew, the last one kept goes on serving.
- **Codex's catalog.** Codex knows nothing of these models, and gives one it does not know no
  `apply_patch` and a small context. `catalog` describes them to it, each made from an entry of
  Codex's own catalog, so that it has whatever fields the Codex installed here wants.

The key goes to Go's own address only: a redirect is not followed. Nothing here puts it, or an
answer's text, in a message."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from agentloop import __version__, config

BASE = "https://opencode.ai/inference/go"
# How long an answer may take, in seconds.
TIMEOUT = 15
# How long the list of models serves before it is asked for again, and how long after an asking that
# failed, in seconds.
MODELS_FOR = 24 * 3600
AGAIN_AFTER = 600
# Go's meters, by the names the windows of a rate report have.
METERS = {"rolling": "five_hour", "weekly": "seven_day", "monthly": "monthly"}

# Those that cannot run a session. Grok 4.7 refuses a kind of tool Codex offers it, `namespace` (HTTP
# 422, tried with codex-cli 0.180.0); every other chat model Go had on 2026-12-30 ran one, the contributors' untried.
UNFIT = {"grok-4.7"}

_models_guard = threading.Lock()
_failed: dict[str, float] = {}


class Refused(Exception):
    """Go answered with an error: its status, and the kind it names."""

    def __init__(self, status: int, kind: str):
        super().__init__(f"HTTP {status}")
        self.status, self.kind = status, kind


class _Stay(urllib.request.HTTPRedirectHandler):
    """Follows no redirect: urllib would take the key along to wherever it led."""

    def redirect_request(self, *args, **kwargs):
        return None


def _get(address: str, key: str | None = None) -> Any:
    """The JSON at an address. `Refused`, OSError or ValueError when there is none."""
    headers = {"User-Agent": f"agentloop/{__version__}", "Accept": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        with urllib.request.build_opener(_Stay).open(urllib.request.Request(address, headers=headers), timeout=TIMEOUT) as answer:
            return json.loads(answer.read())
    except urllib.error.HTTPError as error:
        with error:
            try:
                kind = json.loads(error.read())["error"]["type"]
            except (OSError, ValueError, KeyError, TypeError):
                kind = ""
        raise Refused(error.code, str(kind)) from None


# Usage

def usage(key: str, base: str = BASE) -> dict:
    """What Go says the key's account has used, as it says it."""
    said = _get(f"{base}/v1/usage", key)
    meters = said.get("usage") if isinstance(said, dict) else None
    if not isinstance(meters, dict):
        raise ValueError("no usage")
    return meters


def rate(meters: dict, working: bool = False) -> dict | None:
    """Go's meters as a rate report (usage.py); None when they say nothing. A meter that is used up
    refuses the account - unless a session is still `working`, which it then can only be on the
    account's balance: billed past the plan, the extra usage an account allows or not (item 83ys)."""
    windows: dict[str, dict] = {}
    full: list[tuple[float, str]] = []
    for name, key in METERS.items():
        meter = meters.get(name)
        if not isinstance(meter, dict) or isinstance(meter.get("percent"), bool) or not isinstance(meter.get("percent"), (int, float)):
            continue
        try:
            resets = datetime.fromisoformat(str(meter.get("resetsAt"))).timestamp()
        except ValueError:
            resets = None
        windows[key] = {"utilization": meter["percent"] / 100, **({"resetsAt": resets} if resets is not None else {})}
        if meter.get("status") == "rate-limited":
            full.append((resets or 0.0, key))
    if not windows:
        return None
    said: dict = {"status": "rejected" if full and not working else "allowed", "isUsingOverage": bool(full) and working,
                  "unifiedWindows": windows}
    if full:
        # With more than one used up, the account is usable again only once the last of them resets.
        resets, said["rateLimitType"] = max(full)
        if resets:
            said["resetsAt"] = resets
    return said


# The models

def models_file() -> Path:
    return config.paths().data / "opencode" / "models.json"


def kept_models() -> tuple[float, list[dict]]:
    """The list as last kept, and when; 0 and none when there is none."""
    try:
        kept = json.loads(models_file().read_text(encoding="utf-8"))
        return float(kept["at"]), [m for m in kept["models"] if isinstance(m["model"], str)]
    except (OSError, ValueError, KeyError, TypeError):
        return 0.0, []


def models(base: str = BASE, now: float | None = None) -> list[dict]:
    """Go's models that a session can run on, each `{"model", "name", "efforts", "context", "inputs",
    "price"}`; the last list kept when no newer can be had, and none when none ever was."""
    now = time.time() if now is None else now
    with _models_guard:
        at, kept = kept_models()
        if kept and 0 <= now - at < MODELS_FOR:
            return kept
        if 0 <= now - _failed.get(base, float("-inf")) < AGAIN_AFTER:
            return kept
        try:
            said = _get(f"{base}/v1/models")
            found = [m for m in map(_model, said["data"]) if m]
            if not found:
                raise ValueError("no models")
        except (Refused, OSError, ValueError, KeyError, TypeError):
            _failed[base] = now
            return kept
        _failed.pop(base, None)
        try:
            write_whole(models_file(), json.dumps({"at": now, "models": found}, indent=1))
        except OSError:
            # Asked for again the next time.
            pass
        return found


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _model(given: Any) -> dict | None:
    """One of the list as it is kept; None for one no session is to run on: what is not a chat model,
    the contributors' ones, which are paid for by training on what they are sent, and the unfit."""
    if not isinstance(given, dict) or not isinstance(given.get("id"), str) or given.get("type") != "chat" \
            or "contributor" in given["id"] or given["id"] in UNFIT:
        return None

    def at(*keys: str) -> Any:
        found: Any = given
        for key in keys:
            found = found.get(key) if isinstance(found, dict) else None
        return found

    efforts, inputs = at("capabilities", "reasoning", "effort"), at("modalities", "input")
    fresh, output = _number(at("cost", "text", "input", "price")), _number(at("cost", "text", "output", "price"))
    cached = _number(at("cost", "text", "input", "cache", "read"))
    return {
        "model": given["id"], "name": str(given.get("name") or given["id"]),
        "efforts": [e for e in efforts if isinstance(e, str)] if isinstance(efforts, list) else [],
        "context": int(_number(at("limit", "context")) or 0),
        "inputs": ["text", *(["image"] if isinstance(inputs, list) and any(str(i).startswith("image") for i in inputs) else [])],
        # Its list prices, in dollars per million tokens, as an account's `prices` has them.
        "price": None if fresh is None or output is None else
        {"input": fresh, "cachedInput": fresh if cached is None else cached, "output": output},
    }


def prices(listed: list[dict]) -> dict[str, dict]:
    return {m["model"]: m["price"] for m in listed if m.get("price")}


# Codex's catalog

def catalog(listed: list[dict], own: Any) -> dict | None:
    """The models as Codex's `model_catalog_json` has them, made from Codex's `own` catalog; None
    when nothing in that will do.

    The entry they are made from asks for no more than the plain Responses API, which `gpt-5.5`'s
    does. Go refuses what the newer ones' `use_responses_lite` sends, on any model but OpenAI's."""
    entries = own.get("models") if isinstance(own, dict) else None
    plain = [e for e in entries if isinstance(e, dict) and e.get("use_responses_lite") is False] if isinstance(entries, list) else []
    if not plain or not listed:
        return None
    like = next((e for e in plain if e.get("slug") == "gpt-5.5"), plain[0])
    made = []
    for m in listed:
        context = m.get("context") or like.get("context_window")
        efforts = m.get("efforts") or []
        entry = {
            **like, "slug": m["model"], "display_name": m["name"], "description": m["name"],
            "context_window": context, "max_context_window": context,
            "supported_reasoning_levels": [{"effort": e, "description": e} for e in efforts],
            "default_reasoning_level": "medium" if "medium" in efforts else efforts[0] if efforts else None,
            "input_modalities": m.get("inputs") or ["text"], "apply_patch_tool_type": "freeform",
            "support_verbosity": False, "default_verbosity": None, "supports_search_tool": False,
            "additional_speed_tiers": [], "service_tiers": [], "default_service_tier": None,
            "experimental_supported_tools": [], "model_messages": None, "upgrade": None, "availability_nux": None,
        }
        # They are none of OpenAI's models, or not the one the entry says.
        if isinstance(entry.get("base_instructions"), str):
            entry["base_instructions"] = entry["base_instructions"].replace(" based on GPT-5", "", 1)
        made.append(entry)
    return {"models": made}


def write_whole(target: Path, text: str) -> None:
    """The file with this text, never seen half written; let be when it has it already, since another
    loop's Codex may be reading it."""
    data = text.encode("utf-8")
    try:
        if target.read_bytes() == data:
            return
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    beside = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.new")
    try:
        beside.write_bytes(data)
        os.replace(beside, target)
    finally:
        beside.unlink(missing_ok=True)
