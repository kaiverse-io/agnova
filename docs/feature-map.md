---
kind: reference
status: active
audience: developer
last_reviewed: "2026-12-07"
---

# Feature map

> Where each user-visible feature starts, what code owns it, and which tests pin its behaviour.
> An agent reads this before searching the tree: the right file should be one lookup away, not a
> grep. Add a row in the same PR that adds the feature; `ARCHITECTURE.md` describes components,
> this describes what users can do with them.

| Feature | Entry point | Code | Tests |
|---|---|---|---|
| Supervise & front door | `agnova`, `src/agnova/supervise/`, `src/agnova/frontdoor.py` | `src/agnova/supervise/`, `src/agnova/frontdoor.py` | `tests/test_agnova.py`, `tests/unit/test_frontdoor_deep.py`, `tests/unit/test_runtime_controls_supervise.py` |
| Agent memory MCP server | `agnova-memory`, `src/agnova/memory/mcp_server.py` | `src/agnova/memory/` | `tests/test_phase2_memory.py`, `tests/contract/test_memory_plane_contract.py`, `tests/boundary/test_mcp_tool_pins.py` |
| Memory checkpoint & DNA | `src/agnova/checkpoint.py`, `src/agnova/dna.py` | `src/agnova/checkpoint.py`, `src/agnova/dna.py` | `tests/unit/test_checkpoint_deep.py`, `tests/unit/test_engram_runtime_dna.py` |
| Agent scaffolding & skills | `src/agnova/scaffold/` | `src/agnova/scaffold/` | `tests/unit/test_scaffold_skills.py` |
| Relay self-test & auth tag minting | `src/agnova/selftest.py`, `src/agnova/mint_auth_tag.py` | `src/agnova/selftest.py`, `src/agnova/mint_auth_tag.py` | `tests/contract/test_selftest_memory.py`, `tests/unit/test_runtime_controls_identity.py` |
