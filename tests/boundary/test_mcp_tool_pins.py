"""Boundary contract: MCP tool definitions match pinned SHA-256 digests (MCP03)."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from pathlib import Path
from typing import Any, cast

from agnova.memory import MemoryBackend
from agnova.memory.mcp_server import TOOLS, _handle

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PINS_PATH = _REPO_ROOT / "mcp-tools.pins.json"


def _canonical_tool_json(tool: dict[str, Any]) -> str:
    """Serialize the pinned MCP tool fields in canonical sorted-key JSON."""
    payload = {
        "name": tool["name"],
        "description": tool["description"],
        "inputSchema": tool["inputSchema"],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _find_invisible_cf_chars(text: str) -> list[str]:
    """Return Unicode codepoints for any format-control (Cf) characters present."""
    return [f"U+{ord(ch):04X}" for ch in text if unicodedata.category(ch) == "Cf"]


def test_mcp_tool_schemas_match_pins() -> None:
    """Every agnova-memory MCP tool matches its pinned SHA-256 and has no Cf chars."""
    assert _PINS_PATH.is_file(), f"Missing MCP pin file: {_PINS_PATH}"
    pins_doc = json.loads(_PINS_PATH.read_text(encoding="utf-8"))
    pinned_tools = pins_doc["tools"]

    reply = _handle(
        cast(MemoryBackend, object()), {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert reply is not None
    listed_tools = reply["result"]["tools"]

    assert listed_tools == TOOLS
    assert len(listed_tools) == 7

    listed_names = {tool["name"] for tool in listed_tools}
    assert listed_names == set(pinned_tools.keys()), (
        "Registered MCP tools diverged from mcp-tools.pins.json"
    )

    for tool in listed_tools:
        name = tool["name"]
        canonical = _canonical_tool_json(tool)
        cf_chars = _find_invisible_cf_chars(canonical)
        assert not cf_chars, f"Tool {name!r} contains invisible Unicode Cf chars: {cf_chars}"

        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        expected = pinned_tools[name]["sha256"]
        assert digest == expected, (
            f"Tool {name!r} schema/description changed ({digest} != {expected}); "
            "update mcp-tools.pins.json with owner review if intentional."
        )
