---
kind: explanation
status: active
audience: developer
last_reviewed: "2026-12-22"
---

# Agnova — Customers, ICP & Discovery Log

> Extended customer model for [OUTCOMES.md](../../OUTCOMES.md).

## Ideal Customer Profile (ICP)

- **Primary segment:** Engineering teams and solo operators running AI agents inside Buzz workspaces across sandboxed or local hosts (`observed`).
- **Non-ICP:** Teams seeking a forked Buzz runtime or bespoke non-Buzz chat adapters before a second channel exists.

## Personas

| Persona | Stage / Horizon | Core pain | Success signal | What they reject |
| --- | --- | --- | --- | --- |
| **Buzz Agent Operator** | H0 | Supervising `buzz-acp` agents from restricted sandboxes with DNA integrity and portable memory | `bin/agnova selftest` passes with zero tokens spent and memory recall meets floor | Forks of upstream runtimes, ambient secret leaks, or unpinned MCP schemas |

## Discovery & Assumption Log

| ID | Assumption | Persona | Evidence | Validation test / signal | Outcome & date |
| --- | --- | --- | --- | --- | --- |
| A1 | Supervising stock `buzz-acp` avoids fork drift while keeping DNA integrity enforceable at boot | Buzz Agent Operator | `observed` | `src/agnova/upstream.lock` & `src/agnova/dna.py` | Active |
| A2 | Word-boundary AND recall on `GitMemoryBackend` is sufficient for default git-backed agent memory | Buzz Agent Operator | `observed` | `evals/run_recall_eval.py` (10/10 pass, `recall_at_5=0.889`, `mrr=0.481`) | Confirmed 2026-08-09 |

## Evolution Log

| Date | Change to ICP, personas, or scope | Evidence that triggered it |
| --- | --- | --- |
| 2026-12-22 | Promoted `customers.md` and `OUTCOMES.md` from `draft` to `active` grounded in shipped README and recall eval baseline. | `observed` |
