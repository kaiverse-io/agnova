# Agnova Architecture

> Hand-maintained, not generated. `just ci-arch` fails CI if a top-level module/package under
> `src/agnova/` has no matching section here, or no box in the Component
> Diagram — see `AGENTS.md` "Rule-to-enforcer map". Diagrams are plain ASCII/Unicode
> box-drawing text in an untagged fenced code block, not Mermaid — a diagram you can update in
> the same PR as the code, not a separate rendering step.
>
> The views follow the [C4 model](https://c4model.com/) levels (which is notation-independent,
> so plain text is a valid rendering) and [arc42](https://arc42.org/overview)'s view names:
>
> | Section | C4 level | arc42 view |
> |---|---|---|
> | System Overview | Context + Container | §3 Context and Scope, §6 Runtime View |
> | Component Diagram | Component | §5 Building Block View, level 1 |
> | A component's own diagram | Code (only where it earns it) | §5 Building Block View, level 2 |
>
> Every diagram: a one-line title saying what it shows, one notation throughout, and a label on
> any arrow whose meaning isn't obvious (`──reads──▶`, `──HTTP──▶`).

## Executive Summary

Agnova is a **Buzz agent runtime harness**: it supervises stock `buzz-acp`, optionally puts a
TLS front door in front of the relay, checkpoints named memory paths (git push and/or HTTP
git-bundle upload), and enforces operator-owned DNA integrity at boot. Buzz is the only
channel today; a multi-protocol adapter seam is deferred. It must not import a control plane
or memory engine in-process — those talk over HTTP/OpenAPI only.

## Intentional Non-Goals

<!-- What this project deliberately leaves out (and why), so coding agents do not re-invent
     rejected layers or pull out-of-scope dependencies into core. -->

## System Overview

Runtime view: how a request or event moves through the running system, including everything
outside it.

```
  Buzz relay  <──TLS──>  frontdoor (optional)  <──ws──>  buzz-acp (ACP harness)
                                                              │
  operator overlay ──DNA hash──> supervise.up ────────────────┤
                                                              │
  checkpoint loop ──git commit/push──┐                        │
                     └─HTTP git bundle─> control plane         │
                                                              │
  agnova-memory MCP (stdio) ──git backend────> memory/ files
                             └─qortia backend──> Qortia service (HTTP, /v1/*)
```

## Component Diagram

Static view: which top-level component under `src/agnova/` depends on which.
One box per component, an arrow `A ──▶ B` wherever `A` imports `B`; external services stay in
the System Overview above. This is the diagram `.importlinter`'s contracts should agree with — a
forbidden import is an arrow that must not exist here.

`just ci-arch` checks that every top-level component is named inside this section's fenced block,
so a new component cannot land without a box. It does not check the arrows; `.importlinter` contracts enforce forbidden edges.

```
  supervise ──▶ config, dna, checkpoint, runtime, frontdoor
  engram    ──▶ config, memory
  scaffold  ──▶ config, nostr
  selftest  ──▶ config, nostr, mint_auth_tag, runtime
  frontdoor ──▶ config, nostr, mint_auth_tag
  checkpoint, dna, upstream ──▶ config
```

## Components

Each top-level module or package directly under `src/agnova/` gets a `##`
section below. `just ci-arch` checks that the section exists.

## checkpoint

Purpose: interval loop that commits configured paths and optionally pushes / uploads a git
bundle (`AGENT_CHECKPOINT_UPLOAD_URL`). Knows nothing about memory semantics.
Depends on: `config`, `nostr` (pubkey header for upload).

## config

Purpose: load `AgentConfig` from env + `agents/<name>.env`; build harness env.
Depends on: `dna.paths_from_env`.

## dna

Purpose: DNA hash v0.1 (`sha256:` of ordered `relpath\\0content\\n`); fail-closed enforce at
boot; best-effort chmod readonly.
Depends on: stdlib only.

## engram

Purpose: render identity engram material from the agent home for the harness.
Depends on: filesystem under agent home.

## frontdoor

Purpose: loopback WebSocket/TLS proxy between `buzz-acp` and the real Buzz relay
(CONNECT / HTTPS_PROXY aware).
Depends on: `nostr` for auth material when required.

## memory

Purpose: `agnova-memory` MCP stdio server (`context|recall|remember|forget`) selecting one of
two backends via `AGENT_MEMORY_BACKEND`:
- `git` (default) — filesystem-backed (`git_backend.py`), durable via `checkpoint`.
- `qortia` — HTTP client for a standalone Qortia memory service (`qortia_backend.py`), reading
  `QORTIA_URL` / `QORTIA_API_KEY` / `QORTIA_AGENT_ID` (see ADR-003).

Depends on: stdlib + agent home paths (`git`), stdlib `http.client` (`qortia`). Forbids
in-process control-plane / memory-engine imports — both backends talk over the filesystem or
HTTP only, and `.importlinter` fails the build on any `import qortia`.

## mint_auth_tag

Purpose: CLI helper to mint NIP-OA owner attestation tags.
Depends on: `nostr`.

## nostr

Purpose: Nostr key load/derive helpers used by harness and checkpoint upload headers.
Depends on: coincurve / crypto primitives as packaged.

## runtime

Purpose: low-level process spawn/pid helpers for supervised children.
Depends on: stdlib.

## scaffold

Purpose: shape a new agent home / repo layout so agents do not maintain runtime code.
Depends on: templates under the package.

## selftest

Purpose: prove transport without spending a model token.
Depends on: `config`, frontdoor/harness paths.

## supervise

Purpose: CLI entry (`agnova up|down|status|doctor|…`); DNA enforce then start frontdoor,
checkpoint, harness.
Depends on: `config`, `dna`, `checkpoint`, `runtime`, `frontdoor`.

## upstream

Purpose: pin/fetch upstream `buzz-acp` / related binaries per `upstream.lock`.
Depends on: network + lockfile.

## Known Limitations

- Qortia memory backend is verified against Qortia's source contract and mocked HTTP tests
  only (no in-process import is possible — see `.importlinter`) — not yet exercised end-to-end
  against a live Qortia instance.
- Checkpoint upload is best-effort; failures must not kill the agent.
- Warm Cursor Cloud / Agnova cohabitation is spike-gated (deferred).
