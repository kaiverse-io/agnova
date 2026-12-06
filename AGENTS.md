---
kind: agent-context
status: active
last_reviewed: 2026-12-06
---

# Agnova — Agent Context

> Canonical context (`CLAUDE.md` imports `@AGENTS.md`; Codex reads directly). Keep <=120 lines.

Run an AI agent as a first-class participant in a Buzz workspace.

## Hard rules & invariants

- Enforce [CONSTITUTION.md](CONSTITUTION.md) (evidence hierarchy, blind review, safety veto, truthful bargaining).
- [OUTCOMES.md](OUTCOMES.md) & `docs/explanation/customers.md` define target users, KPIs, and `just verify` checks (review rules: `docs/how-to/review-agent-changes.md`).
<!-- ── PROJECT INVARIANTS SLOT ────────────────────────────────────────────── -->
<!-- Add project-specific non-inferable invariants here (e.g. import/DB rules). -->
<!-- ─────────────────────────────────────────────────────────────────────── -->

## Workflow & CI gates

- **Inner loop**: `just test-fast <paths>` (or `uv run pytest <paths>`) + `uv run ruff check <paths>`.
- **Pre-handoff**: `just verify` (`just ci` + [OUTCOMES.md](OUTCOMES.md) checks). Never claim done without green `just verify` on `HEAD` (or state explicitly if blocked here).
- **Formatting & env**: `just fmt`, `just sync` (after `pyproject.toml`), `just clean`. Keep large scratch files out of `/tmp`.
- **Architecture**: `just ci-arch` requires a `ARCHITECTURE.md` `## <Component>` section + Component Diagram box and `.importlinter`-consistent edges for every top-level module in `src/agnova/` in the same PR.
- **Decisions, prompts & map**: check `docs/feature-map.md`; significant decisions → `docs/decisions/adrs/` (MADR) first; prompts >=200 chars → `prompts/`.
- **Coverage ratchet**: only raise `fail_under` + `--cov-fail-under` together.
- **Commits**: Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`).

## Memory & hygiene

- `.agents/memory/` is git-tracked and **public**: project lessons only (one file per insight + `MEMORY.md` index; never personal context, preferences, or secrets). Log friction to `.agents/memory/papercuts.md` for `/dev-coach`.
- **Forbidden**: `--no-verify`, `pre-commit uninstall`, inline prompts >=200 chars, bare `# noqa`/`# type: ignore`, hardcoded secrets, `continue-on-error: true`, direct commits to `main`, `Co-authored-by` trailers.

<!-- cockpit-section:start (kept in sync with chassis's own root AGENTS.md — see justfile ci-lint) -->
## AI-usage cockpit & coaching

- Detail: [docs/explanation/harness-and-cockpit.md](docs/explanation/harness-and-cockpit.md). Harness sandboxes require human trust; CI + git remain the floor.
- `just metrics` / `just monitor` run inside devcontainers; the session-start hook reports whether `graphify` and `ctx` are present.
- Run `/dev-coach` periodically (or after corrections) to promote `.agents/memory/papercuts.md` lessons into durable rules/gates.
<!-- cockpit-section:end -->
