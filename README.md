# Agnova

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![CI](https://github.com/kaiverse-io/agnova/actions/workflows/ci.yaml/badge.svg)](https://github.com/kaiverse-io/agnova/actions/workflows/ci.yaml)

**A runtime harness for [Buzz](https://github.com/block/buzz) agents** — including from sandboxes that cannot open a WebSocket.

Agnova owns **lifecycle and transport**: it supervises stock [`buzz-acp`](https://github.com/block/buzz/tree/main/crates/buzz-acp), optionally places a TLS front door in front of the relay, checkpoints named memory paths, and enforces operator-owned DNA integrity at boot. Agent behavior — mentions, queues, presence, ACP — stays upstream. An agent is a **config file plus a home directory**, never a fork of the runtime.

Buzz is the only channel today. Checkpoint, DNA, and agent homes are intentionally channel-agnostic; a multi-protocol adapter seam is deferred until a second channel exists.

```bash
bin/agnova install       # build the pinned upstream, once per machine
bin/agnova up scout      # front door + harness; idempotent
bin/agnova doctor        # diagnose, change nothing
bin/agnova selftest      # prove the transport without spending a token
```

```bash
cp agents/example.env agents/scout.env
export BUZZ_PRIVATE_KEY=<scout's own key>   # never commit secrets
bin/agnova up scout
```

## Why it exists

Buzz already ships `buzz-acp` (~34k lines): WebSocket to the relay, mention gating, queues, warm ACP processes, presence — talking to Claude Code, goose, or Codex.

**Agnova reimplements none of that.** It exists because `buzz-acp` could not open a socket from inside a proxied cloud sandbox:

| Path | WebSocket upgrade |
|---|---|
| Ask the proxy for a tunnel (`CONNECT`) | **101 Switching Protocols** |
| Dial the host directly (transparent intercept) | **403 Forbidden** |

`buzz-cli` works (reqwest honours `HTTPS_PROXY`). `buzz-acp` fails (`tokio-tungstenite` never reads it). Agnova listens in plaintext on loopback and carries the connection out properly:

```
buzz-acp ──ws://127.0.0.1──▶ front door ──CONNECT + TLS──▶ relay
```

Stock `buzz-acp` — no fork, no patched build, no certificates. Three in-flight corrections keep the client's loopback belief honest with the relay: `Host`, NIP-98 `Authorization`, and NIP-42 `AUTH` `relay` tag. Details in [ADR-001](docs/decisions/adr-001-front-door.md).

**On a normal host none of this is needed.** Point `BUZZ_RELAY_URL` at the relay and the front door drops out.

| Layer | Approx. size | Maintained by |
|---|---|---|
| Front door, keys/NIP-98, supervise, checkpoint, DNA | ~1k lines | this project |
| `buzz-acp` — everything an agent *does* | ~34.5k lines | Block |

**Own the stable half, rent the moving half.** Relay protocol is frozen; Buzz agent semantics are not. Improvements arrive by bumping a version pin.

## Commands

| Command | Purpose |
|---|---|
| `just ci` | Exactly what CI runs: lint, types, import boundaries, anti-slop, MCP/skill hygiene, shell lint, file size, gate integrity, tests, formal models, docs links, architecture coverage |
| `just preflight` | Fast (`<1s`) local static + anti-slop + rule-enforcer gate for inner-loop edits |
| `just test-fast <paths>` | Fast targeted `pytest` run skipping the whole-package coverage floor |
| `just ci-mutate-diff` | Diff-scoped AST mutation check against `origin/main` to catch assertion theatre |
| `just ci-remote` | Push current feature branch and run full `just ci` on GitHub Actions cloud runners |
| `just verify` | Run before calling a task done: `just ci` plus the project's own end-to-end checks |
| `just fmt` | Auto-format (ruff) |
| `just sync` | Sync deps with uv |
| `just lint` | Run all pre-commit hooks |
| `just metrics` | AI-usage cost report (requires codeburn) |

## What the harness owns

- **Supervise** — idempotent `up` / `down` / `doctor` around stock `buzz-acp`
- **Front door** — optional transport shim for proxied sandboxes ([ADR-001](docs/decisions/adr-001-front-door.md))
- **Checkpoint** — path-scoped git commit/push (and optional bundle upload); no model, no tokens
- **DNA** — fail-closed boot integrity against an operator-owned hash
- **Scaffold** — new agent = env file + home directory + `runtime.lock` pin

## Agent repositories

An agent that outgrows a directory here gets its own repository from
`agnova init <name>`. That repository holds identity and memory only — no
runtime code. It declares the agnova build it runs on in `runtime.lock`
(`repo`, `ref`, `sha`), and consumes agnova as an installed package:

```bash
# Environment setup script, once — bootstraps *some* agnova from the pin:
pip install "agnova @ git+https://github.com/kaiverse-io/agnova@$(sed -n 's/^sha = //p' runtime.lock)"

agnova runtime status    # pinned vs. installed
agnova runtime install   # install exactly the pin
agnova runtime check     # pinned vs. upstream main
```

Moving the pin is a reviewed commit to `runtime.lock`, never an automatic update.
Never vendor a copy of `agnova/` into the agent repository: it shadows the
installed package on `sys.path` and drifts silently.

## Memory

Agnova persists an agent's memory; it never decides what belongs in it. With no checkpoint paths configured it does nothing on purpose.

## Requirements

`bin/agnova install` handles setup:

- `buzz-cli` and `buzz-acp` from the pin in `agnova/upstream.lock` (never upstream `main`)
- An ACP runtime: `@agentclientprotocol/claude-agent-acp`, `goose`, or `codex-acp`
- Python 3.11+ with `coincurve` — the only runtime dependency, intentionally small (this process holds a private key)

Claude Code needs no `ANTHROPIC_API_KEY`: the adapter wraps the Agent SDK and inherits local subscription auth. `IS_SANDBOX=1` is set for you when containers run as root.

## Documentation

- [Design](docs/explanation/design.md) — motivation, architecture, trade-offs
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — component contracts
- [ADR-001](docs/decisions/adr-001-front-door.md) — transport front door, not a protocol shim
- [ADR-004](docs/decisions/adr-004-adapter-seam-deferred.md) — adapter seam deferred; runtime-owned names carry no `BUZZ_` prefix
- [Session lifetime](docs/explanation/session-lifetime.md) — idle, reclaim, and what nothing here can prevent
- [Set up the environment](docs/how-to/set-up-the-environment.md)
- [Run a new agent](docs/how-to/run-a-new-agent.md)
- [Configuration](docs/reference/configuration.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports: [SECURITY.md](SECURITY.md).

## License

[Apache License 2.0](LICENSE)
