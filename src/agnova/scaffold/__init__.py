"""Create a new agent repository.

Every agent has the same shape. Not by convention — by construction, so that a
second agent is never a hand-copy of the first, and nothing about the runtime is
maintained per-agent.

    agnova init scout --owner <pubkey> --relay wss://your.relay

What it writes:

    runtime.lock        which agnova this agent runs on (data, never code)
    agents/<name>.env   the agent's config — committed, never secret
    AGENTS.md           the operating contract, read by whatever runtime runs it
    CLAUDE.md           one-line bridge so Claude Code reads AGENTS.md
    SOUL.md             who the agent is
    PRINCIPLES.md       the owner's philosophy — governs everything below it
    USER.md             who the owner is
    MEMORY.md           curated long-term memory
    memory/             the daily log — thoughts, as they happen
    knowledge/          knowledge made from thoughts: structured, sourced
    ideas/              knowledge organised into ideas, governed by PRINCIPLES.md
    skills/             what it knows how to do
    .gitignore          runtime state that must never be committed

The four content layers are a pipeline, not four folders that happen to exist:

    thought ──▶ knowledge ──▶ idea
                                 ▲
                          PRINCIPLES.md governs

A thought is raw — something the owner said, wrote or handed over. Knowledge is
what an agent makes of it: structured, sourced, connected to what is already
there. An idea is knowledge organised into something that can be acted on, and
what makes it a *good* idea is the owner's philosophy, not the agent's taste.
That is why PRINCIPLES.md sits above the pipeline rather than inside it.

What it does NOT write: any runtime code. An agent repository contains its
identity, its memory and one lock file. Everything executable comes from the
installed package.
"""

from __future__ import annotations

import datetime as dt
import importlib.metadata as metadata
import json
from pathlib import Path

GREEN = "\033[32m"
YELLOW = "\033[33m"
DIM = "\033[2m"
RESET = "\033[0m"

DEFAULT_REPO = "https://github.com/kaiverse-io/agnova.git"


def _running_version() -> tuple[str, str]:
    """The agnova this process is running, so a new agent pins what created it.

    The commit comes from pip's `direct_url.json`, which exists only for a VCS
    install. An editable or path install has no commit to record — the scaffold
    still runs, but the new agent is left with an unresolvable pin, so say so
    loudly rather than write a lock file that quietly cannot be installed.
    """
    try:
        raw = metadata.distribution("agnova").read_text("direct_url.json")
        sha = str(json.loads(raw)["vcs_info"]["commit_id"]) if raw else ""
    except (metadata.PackageNotFoundError, KeyError, TypeError, ValueError, OSError):
        sha = ""
    try:
        ref = f"v{metadata.version('agnova')}"
    except metadata.PackageNotFoundError:
        ref = "main"
    return ref, sha


def _write(path: Path, content: str, written: list[str], skipped: list[str]) -> None:
    if path.exists():
        skipped.append(str(path))
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    written.append(str(path))


def init(name: str, root: Path, owner: str = "", relay: str = "") -> int:
    name = name.strip().lower()
    if not name.isidentifier():
        raise SystemExit(f"agent name {name!r} must be a plain identifier: letters, digits, _")

    ref, sha = _running_version()
    today = dt.datetime.now(dt.UTC).date()
    written: list[str] = []
    skipped: list[str] = []

    def w(rel: str, content: str) -> None:
        _write(root / rel, content, written, skipped)

    from agnova.scaffold._templates import write_templates

    write_templates(
        w,
        name=name,
        owner=owner,
        relay=relay,
        ref=ref,
        sha=sha,
        today=today,
        default_repo=DEFAULT_REPO,
    )

    for path in written:
        print(f"{GREEN}✓{RESET} {path}")
    for path in skipped:
        print(f"{DIM}· {path} (exists, left alone){RESET}")

    if not sha:
        print(
            f"\n{YELLOW}!{RESET} runtime.lock has no sha: this agnova was installed from a path "
            f"or in editable mode,\n  so there is no commit to pin. Set it before the agent "
            f"is used anywhere else:\n"
            f"  agnova runtime status   # will report the gap"
        )

    print(f"\n{name.capitalize()} scaffolded. Next:")
    print("  1. write SOUL.md — it is a placeholder")
    print(f"  2. set BUZZ_OWNER_PUBKEY in agents/{name}.env" if not owner else "")
    print("  3. mint a keypair, join the relay, add the agent to a channel")
    print(f"  4. agnova doctor {name}")
    return 0
