---
kind: outcomes-contract
status: active
last_reviewed: "2026-12-22"
---

# Agnova — Outcomes

> Working-backwards contract for Agnova, aligned with [docs/explanation/customers.md](docs/explanation/customers.md).

## Working backwards

Buzz workspace operators can run AI agents as supervised, first-class participants — even from sandboxes without raw WebSocket egress — using a stock upstream `buzz-acp` binary, an optional TLS front door, checkpointed memory paths, and operator-owned DNA integrity verified at boot.

## ICP & personas

- **Target ICP:** Engineering teams and solo operators running AI agents inside Buzz workspaces across sandboxed or local hosts.
- **Non-ICP:** Teams seeking a forked Buzz runtime or bespoke non-Buzz chat adapters before a second channel exists.

| Persona | Job to be done | Primary surface | Evidence |
| --- | --- | --- | --- |
| **Buzz Agent Operator** | Supervise stock `buzz-acp` agents with DNA integrity, checkpoints, and zero-token transport verification. | `bin/agnova` CLI (`install`, `up`, `doctor`, `selftest`) | `observed` |

## North Star

- **North Star:** Reliable Buzz agent uptime with zero-token transport self-checks passing (`bin/agnova selftest`).

## KPIs (3–5, HEART)

| KPI | Persona | HEART | Measured by | Baseline | Target | By |
| --- | --- | --- | --- | --- | --- | --- |
| **Transport selftest pass** | Buzz Agent Operator | Task success | `bin/agnova selftest` | `unknown` | 100% pass without spending a token | 2027-03-31 |
| **Test coverage floor** | Buzz Agent Operator | Reliability | `pytest --cov-fail-under=90` | `90%` | >= 90% | 2027-03-31 |
| **Memory recall quality** | Buzz Agent Operator | Engagement | `evals/run_recall_eval.py` (`recall_at_5` >= 0.80, `mrr` >= 0.40) | `0.889` | >= 0.80 recall@5 | 2027-03-31 |

## Guardrail counter-metrics (1–3, pre-committed)

| Guardrail | Floor / ceiling | Measured by | On breach |
| --- | --- | --- | --- |
| **MCP tool schema pins** | 0 unpinned schema drift | `tests/boundary/test_mcp_tool_pins.py` & `check_mcp_and_skills.py` | Block PR |
| **Runtime dependencies** | `coincurve` only (+ stdlib) | `pyproject.toml` review | Require ADR |

## Discovery & assumption log

| Assumption | Persona | Evidence | Test / Signal | Status / Changed |
| --- | --- | --- | --- | --- |
| Stock `buzz-acp` + thin harness avoids fork drift | Buzz Agent Operator | `observed` | `src/agnova/upstream.lock` | Active |
| Word-boundary AND recall meets git-backend needs | Buzz Agent Operator | `observed` | `evals/run_recall_eval.py` (10/10 cases) | Confirmed 2026-08-09 |

## Sunset and prune triggers

- Any KPI that fails to inform a decision across two review cycles is removed.
- Any channel adapter abstraction stays deferred until a second channel exists.
