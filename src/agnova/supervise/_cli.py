"""CLI entrypoint and command dispatch for `agnova`."""

from __future__ import annotations

import argparse
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from agnova.config import AgentConfig


#: Commands that act on the machine or the version pin rather than on one
#: agent. They must dispatch before a config is loaded — `install` on a fresh
#: box has no agent configured yet, and requiring one would be a chicken-and-egg.
def _hostwide(command: str, agent: str | None) -> int | None:
    from agnova import runtime, upstream

    if command == "install":
        from agnova import supervise

        return supervise.install()
    if command == "runtime":
        # `agnova runtime <status|check|install>` — the agent's own agnova pin.
        # The subcommand rides in the `agent` slot; these never take an agent.
        return {"status": runtime.status, "check": runtime.check, "install": runtime.install}.get(
            agent or "status", runtime.status
        )()
    if command == "init":
        from agnova.config import ROOT
        from agnova.scaffold import init

        if not agent:
            raise SystemExit("agnova init <name> — name the agent")
        return init(agent, ROOT)
    if command == "upstream-check":
        return upstream.check()
    if command == "upstream-update":
        return upstream.update(agent)
    return None


def _agent_command(
    command: str, cfg: AgentConfig, lines: int, publish: bool = False, memory: bool = False
) -> int:
    from agnova import selftest

    if command == "up":
        from agnova import supervise

        return supervise.up(cfg)
    if command == "down":
        from agnova import supervise

        return supervise.down(cfg)
    if command == "restart":
        from agnova import supervise

        supervise.down(cfg)
        return supervise.up(cfg)
    if command == "status":
        from agnova import supervise

        return supervise.status(cfg)
    if command == "logs":
        from agnova import supervise

        return supervise.logs(cfg, lines)
    if command == "selftest":
        if memory:
            selftest.run_memory(cfg.name)
        else:
            selftest.run(cfg.name)
        return 0
    if command == "engram":
        from agnova import engram

        if publish:
            return engram.publish(cfg)
        print(engram.render(cfg), end="")
        return 0
    # doctor: a diagnosis is not a failure — this must never break a session start.
    from agnova import supervise

    supervise.doctor(cfg)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a Buzz agent.")
    parser.add_argument(
        "command",
        choices=[
            "up",
            "down",
            "restart",
            "status",
            "doctor",
            "logs",
            "selftest",
            "engram",
            "install",
            "init",
            "runtime",
            "upstream-check",
            "upstream-update",
        ],
    )
    parser.add_argument(
        "agent",
        nargs="?",
        help="agent name (see agents/*.env); for `runtime`, one of status|check|install",
    )
    parser.add_argument("--lines", type=int, default=25)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="engram: publish to the relay instead of printing",
    )
    parser.add_argument(
        "--memory",
        action="store_true",
        help="selftest: prove agnova-memory works (spawn it, speak MCP over stdio) "
        "instead of the transport check",
    )
    args = parser.parse_args()

    from agnova import supervise

    code = supervise._hostwide(args.command, args.agent)
    if code is not None:
        sys.exit(code)

    sys.exit(
        supervise._agent_command(
            args.command,
            supervise.agent_config.load(args.agent),
            args.lines,
            args.publish,
            args.memory,
        )
    )
