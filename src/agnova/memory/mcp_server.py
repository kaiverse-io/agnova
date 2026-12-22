"""Minimal MCP stdio server for agnova-memory — stdlib only (no mcp SDK dep).

Implements enough of the MCP JSON-RPC surface for buzz-acp / Cursor:
initialize, tools/list, tools/call. Backends selected by AGENT_MEMORY_BACKEND.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from agnova.memory import MEMORY_TYPES, OUTCOME_VALUES, MemoryBackend
from agnova.memory.git_backend import GitMemoryBackend
from agnova.memory.qortia_backend import QortiaMemoryBackend

_QORTIA_ENV_VARS = ("QORTIA_URL", "QORTIA_API_KEY", "QORTIA_AGENT_ID")

TOOLS = [
    {
        "name": "context",
        "description": "Bootstrap memory bundle for the current session",
        "inputSchema": {
            "type": "object",
            "properties": {"budget": {"type": "integer", "minimum": 1}},
        },
    },
    {
        "name": "recall",
        "description": "Search memories",
        "inputSchema": {
            "type": "object",
            "required": ["query"],
            "properties": {
                "query": {"type": "string"},
                "filters": {"type": "object"},
            },
        },
    },
    {
        "name": "get",
        "description": (
            "Fetch the full content behind a recall() hit, by the id recall() "
            "returned (bare entry id or 'file:<name>'). recall() only ever "
            "returns a bounded snippet — use this when a snippet looked "
            "relevant but was cut off. Not supported on the qortia backend "
            "(no get-by-id endpoint there); raises if the id doesn't exist."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {
                "id": {"type": "string"},
                "max_chars": {"type": "integer", "minimum": 1},
            },
        },
    },
    {
        "name": "remember",
        "description": (
            "Persist agent-chosen memories. Each item's `content` must be at least "
            "5 words — shorter content is rejected on the qortia backend. `type` "
            "defaults to 'episodic' if omitted; only use `short_term` together "
            "with `ttl_seconds` (required for short_term, rejected for every "
            "other type)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["items"],
            "properties": {
                "items": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["content"],
                        "properties": {
                            "type": {
                                "type": "string",
                                "enum": sorted(MEMORY_TYPES),
                                "description": (
                                    "episodic (default) · experiential · mental_model · "
                                    "decision · lesson · short_term. Roughly ordered by "
                                    "how much this system weighs the memory later: "
                                    "lesson and decision outrank episodic and short_term."
                                ),
                            },
                            "content": {
                                "type": "string",
                                "description": "At least 5 words.",
                            },
                            "metadata": {"type": "object"},
                            "ttl_seconds": {
                                "type": "integer",
                                "minimum": 1,
                                "description": (
                                    "Required when type is short_term; must be omitted "
                                    "for every other type."
                                ),
                            },
                        },
                    },
                }
            },
        },
    },
    {
        "name": "forget",
        "description": "Delete a memory by id",
        "inputSchema": {
            "type": "object",
            "required": ["id"],
            "properties": {"id": {"type": "string"}},
        },
    },
    {
        "name": "reflect",
        "description": (
            "Trigger memory consolidation now, instead of waiting for the idle-reflect "
            "background worker. On the qortia backend this supersedes raw episodic/"
            "experiential memories into mental models and lessons. On the git backend "
            "this is a no-op — there is no automated consolidation there; promoting a "
            "daily log entry into MEMORY.md is still your own judgment call."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "outcome",
        "description": (
            "Report whether this session's work succeeded — on the qortia backend, "
            "decays confidence on every memory this session's recall() calls touched "
            "(SUCCESS nudges it up; MINOR_FAILURE/CRITICAL_FAILURE down). No-op on "
            "the git backend, which has no confidence model. Call once, when the "
            "work concludes."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["result"],
            "properties": {
                "result": {"type": "string", "enum": sorted(OUTCOME_VALUES)},
            },
        },
    },
]


def _backend() -> MemoryBackend:
    name = (os.environ.get("AGENT_MEMORY_BACKEND") or "git").strip().lower()
    if name == "git":
        home = Path(
            os.environ.get("BUZZ_AGENT_HOME") or os.environ.get("AGNOVA_HOME") or "."
        ).resolve()
        return GitMemoryBackend(home)
    if name == "qortia":
        values = {key: (os.environ.get(key) or "").strip() for key in _QORTIA_ENV_VARS}
        missing = [key for key, value in values.items() if not value]
        if missing:
            # Set by the control plane into every agent container (see
            # docs/decisions/adr-003-qortia-memory-backend.md) — fail clearly if it didn't.
            raise SystemExit(f"AGENT_MEMORY_BACKEND=qortia requires {', '.join(missing)} to be set")
        return QortiaMemoryBackend(
            values["QORTIA_URL"], values["QORTIA_API_KEY"], values["QORTIA_AGENT_ID"]
        )
    raise SystemExit(f"AGENT_MEMORY_BACKEND={name!r} is not implemented — use git or qortia")


def _result_text(payload: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]}


def _call_tool(backend: MemoryBackend, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "context":
        budget = arguments.get("budget")
        return _result_text({"context": backend.context(int(budget) if budget else None)})
    if name == "recall":
        hits = backend.recall(str(arguments.get("query", "")), arguments.get("filters"))
        return _result_text([{"id": h.id, "type": h.type, "content": h.content} for h in hits])
    if name == "get":
        max_chars = arguments.get("max_chars")
        content = backend.get(
            str(arguments.get("id", "")), max_chars=int(max_chars) if max_chars else None
        )
        return _result_text({"content": content})
    if name == "remember":
        items = arguments.get("items") or []
        if not isinstance(items, list):
            raise ValueError("items must be an array")
        stored = backend.remember(items)
        return _result_text([{"id": h.id, "type": h.type, "content": h.content} for h in stored])
    if name == "forget":
        ok = backend.forget(str(arguments.get("id", "")))
        return _result_text({"forgotten": ok})
    if name == "reflect":
        return _result_text(backend.reflect())
    if name == "outcome":
        ok = backend.outcome(str(arguments.get("result", "")))
        return _result_text({"recorded": ok})
    raise ValueError(f"unknown tool: {name}")


def _handle(backend: MemoryBackend, message: dict[str, Any]) -> dict[str, Any] | None:
    mid = message.get("id")
    method = message.get("method")
    params = message.get("params") or {}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "agnova-memory", "version": "0.1.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            result = _call_tool(backend, str(params.get("name")), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as exc:  # noqa: BLE001 -- tool errors are returned, not process-fatal
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
    if mid is not None:
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def main() -> None:
    backend = _backend()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        reply = _handle(backend, message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
