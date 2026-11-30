from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from agnova import config, engram, mint_auth_tag, runtime, scaffold, selftest, supervise, upstream
from agnova.config import AgentConfig

OWNER_SECRET = "00" * 31 + "01"
OWNER_PUBKEY = mint_auth_tag.VECTOR["owner_pubkey"]
AGENT_PUBKEY = mint_auth_tag.VECTOR["agent_pubkey"]


def _cfg(tmp_path: Path, **overrides: object) -> AgentConfig:
    values = {
        "name": "scout",
        "label": "Scout",
        "home": tmp_path,
        "relay_url": "wss://relay.example",
        "secret_key": "11" * 32,
        "owner_pubkey": OWNER_PUBKEY,
        "frontdoor_port": 8844,
        "agent_command": "agent-cmd",
        "respond_to": "owner-only",
        "auth_tag": None,
    }
    values.update(overrides)
    return AgentConfig(**values)


def test_supervise_process_bookkeeping(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    cfg = _cfg(tmp_path)
    cfg.var.mkdir(parents=True)

    assert supervise.running_pid(cfg, "harness") is None
    supervise.pid_file(cfg, "harness").write_text("not-a-pid\n", encoding="utf-8")
    assert supervise.running_pid(cfg, "harness") is None
    assert not supervise.pid_file(cfg, "harness").exists()

    supervise.pid_file(cfg, "harness").write_text("123\n", encoding="utf-8")
    monkeypatch.setattr(supervise.os, "kill", lambda pid, sig: None)
    assert supervise.running_pid(cfg, "harness") == 123

    class Process:
        pid = 456

    popen_calls: list[tuple[list[str], Path]] = []

    def fake_popen(argv: list[str], **kwargs: object) -> Process:
        popen_calls.append((argv, Path(str(kwargs["cwd"]))))
        return Process()

    monkeypatch.setattr(supervise.subprocess, "Popen", fake_popen)
    assert supervise.spawn(cfg, "frontdoor", ["cmd"], {"ENV": "1"}, tmp_path) == 456
    assert supervise.pid_file(cfg, "frontdoor").read_text(encoding="utf-8") == "456\n"
    assert "frontdoor starting" in supervise.log_file(cfg, "frontdoor").read_text(encoding="utf-8")
    assert popen_calls == [(["cmd"], tmp_path)]


def test_supervise_stop_terminates_process_group_and_cleans_pid(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    cfg = _cfg(tmp_path)
    cfg.var.mkdir(parents=True)
    supervise.pid_file(cfg, "harness").write_text("123\n", encoding="utf-8")
    states = iter([123, 123, None])
    signals: list[tuple[str, int, int]] = []
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: next(states))
    monkeypatch.setattr(supervise.os, "getpgid", lambda pid: 999)
    monkeypatch.setattr(supervise.os, "killpg", lambda pgid, sig: signals.append(("pg", pgid, sig)))
    monkeypatch.setattr(supervise.time, "sleep", lambda seconds: None)

    assert supervise.stop(cfg, "harness") is True
    assert signals == [("pg", 999, supervise.signal.SIGTERM)]
    assert not supervise.pid_file(cfg, "harness").exists()

    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)
    assert supervise.stop(cfg, "harness") is False


def test_supervise_buzz_acp_binary_resolution(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    binary = tmp_path / "buzz-acp"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setenv("BUZZ_ACP_BINARY", str(binary))
    assert supervise.buzz_acp_binary() == str(binary)

    monkeypatch.setenv("BUZZ_ACP_BINARY", str(tmp_path / "missing"))
    assert supervise.buzz_acp_binary() is None

    monkeypatch.delenv("BUZZ_ACP_BINARY", raising=False)
    monkeypatch.setattr(supervise.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert supervise.buzz_acp_binary() == "/usr/bin/buzz-acp"


def test_supervise_doctor_status_logs_and_down(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.setattr(supervise, "ROOT", tmp_path)
    cfg = _cfg(
        tmp_path, secret_key="", owner_pubkey="", auth_tag=None, checkpoint_paths=["MEMORY.md"]
    )
    cfg.var.mkdir(parents=True)
    (cfg.var / "harness.log").write_text("one\ntwo\nthree\n", encoding="utf-8")
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: None)
    monkeypatch.setattr(supervise.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        supervise, "running_pid", lambda cfg, service: 77 if service == "harness" else None
    )

    doctor_rc = supervise.doctor(cfg)
    assert doctor_rc >= 3
    doctor_out = capsys.readouterr().out
    assert "BUZZ_PRIVATE_KEY missing" in doctor_out
    assert supervise.status(cfg) == 1
    status_out = capsys.readouterr().out
    assert "harness" in status_out
    assert supervise.logs(cfg, 2) == 0
    logs_out = capsys.readouterr().out
    assert "two" in logs_out and "three" in logs_out

    stopped: list[str] = []
    monkeypatch.setattr(supervise, "stop", lambda cfg, service: stopped.append(service) or True)
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)
    assert supervise.down(cfg) == 0
    assert stopped == ["harness", "frontdoor", "checkpoint"]


def test_doctor_flags_missing_qortia_env_when_backend_is_qortia(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.setattr(supervise, "ROOT", tmp_path)
    monkeypatch.delenv("QORTIA_URL", raising=False)
    monkeypatch.delenv("QORTIA_API_KEY", raising=False)
    monkeypatch.delenv("QORTIA_AGENT_ID", raising=False)
    cfg = _cfg(tmp_path, memory_backend="qortia")
    cfg.var.mkdir(parents=True)
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: "/bin/buzz-acp")
    monkeypatch.setattr(supervise.shutil, "which", lambda name: "/bin/x")
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)

    problems = supervise.doctor(cfg)

    out = capsys.readouterr().out
    assert "QORTIA_URL" in out and "QORTIA_API_KEY" in out and "QORTIA_AGENT_ID" in out
    assert problems >= 1


def test_doctor_warns_on_a_large_memory_md(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.setattr(supervise, "ROOT", tmp_path)
    cfg = _cfg(tmp_path)  # memory_backend defaults to "git"
    cfg.var.mkdir(parents=True)
    (tmp_path / "MEMORY.md").write_text("x" * 60_000, encoding="utf-8")
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: "/bin/buzz-acp")
    monkeypatch.setattr(supervise.shutil, "which", lambda name: "/bin/x")
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)

    supervise.doctor(cfg)

    out = capsys.readouterr().out
    assert "MEMORY.md is 60,000 bytes" in out
    assert "consider promoting/trimming" in out


def test_doctor_reports_the_registered_mcp_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.setattr(supervise, "ROOT", tmp_path)
    cfg = _cfg(tmp_path)
    cfg.var.mkdir(parents=True)
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: "/bin/buzz-acp")
    monkeypatch.setattr(supervise.shutil, "which", lambda name: "/bin/x")
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)

    problems_before = supervise.doctor(cfg)

    out = capsys.readouterr().out
    assert "BUZZ_ACP_MCP_COMMAND='agnova-memory'" in out
    assert "agnova selftest --memory" in out
    assert problems_before == 0


def test_supervise_up_starts_needed_services_and_reports_failures(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    cfg = _cfg(tmp_path, transport="frontdoor", checkpoint_paths=["MEMORY.md"])
    cfg.var.mkdir(parents=True)
    monkeypatch.setattr(supervise, "_enforce_dna", lambda cfg: 0)
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: "/bin/buzz-acp")
    monkeypatch.setattr(supervise.time, "sleep", lambda seconds: None)
    live: set[str] = set()
    spawns: list[tuple[str, list[str], Path]] = []

    def fake_spawn(
        cfg: AgentConfig, service: str, argv: list[str], env: dict[str, str], cwd: Path
    ) -> int:
        del env
        spawns.append((service, argv, cwd))
        live.add(service)
        return 100 + len(spawns)

    monkeypatch.setattr(supervise, "spawn", fake_spawn)
    monkeypatch.setattr(
        supervise, "running_pid", lambda cfg, service: 42 if service in live else None
    )

    assert supervise.up(cfg) == 0
    assert [service for service, _, _ in spawns] == ["frontdoor", "checkpoint", "harness"]
    assert spawns[-1][1] == ["/bin/buzz-acp"]
    assert "buzz-acp up" in capsys.readouterr().out

    monkeypatch.setattr(supervise, "_enforce_dna", lambda cfg: 1)
    assert supervise.up(cfg) == 1

    monkeypatch.setattr(supervise, "_enforce_dna", lambda cfg: 0)
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: None)
    assert supervise.up(cfg) == 1


def test_supervise_frontdoor_and_harness_failure_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.setattr(supervise, "ROOT", tmp_path)
    cfg = _cfg(tmp_path, transport="frontdoor", checkpoint_paths=[])
    # Force var paths under the patched ROOT so relative_to(ROOT) succeeds.
    monkeypatch.setattr(
        AgentConfig,
        "var",
        property(lambda self: tmp_path / "var" / self.name),
    )
    cfg.var.mkdir(parents=True)
    monkeypatch.setattr(supervise.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(supervise, "running_pid", lambda cfg, service: None)
    monkeypatch.setattr(supervise, "spawn", lambda *args, **kwargs: 123)

    assert supervise._ensure_frontdoor(_cfg(tmp_path, transport="direct")) == 0
    assert supervise._ensure_frontdoor(cfg) == 1
    assert "front door failed" in capsys.readouterr().out

    # Frontdoor appears up so harness failure path is reachable.
    monkeypatch.setattr(
        supervise,
        "running_pid",
        lambda cfg, service: 9 if service == "frontdoor" else None,
    )
    monkeypatch.setattr(supervise, "_enforce_dna", lambda cfg: 0)
    monkeypatch.setattr(supervise, "buzz_acp_binary", lambda: "/bin/buzz-acp")
    supervise.log_file(cfg, "harness").write_text("a\nb\nc\n", encoding="utf-8")
    assert supervise.up(cfg) == 1
    assert "buzz-acp exited" in capsys.readouterr().out


def test_supervise_command_dispatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _cfg(tmp_path)
    calls: list[str] = []
    monkeypatch.setattr(supervise, "up", lambda cfg: calls.append("up") or 10)
    monkeypatch.setattr(supervise, "down", lambda cfg: calls.append("down") or 0)
    monkeypatch.setattr(supervise, "status", lambda cfg: calls.append("status") or 11)
    monkeypatch.setattr(supervise, "logs", lambda cfg, lines: calls.append(f"logs:{lines}") or 12)
    monkeypatch.setattr(supervise, "doctor", lambda cfg: calls.append("doctor") or 13)
    monkeypatch.setattr(selftest, "run", lambda name: calls.append(f"selftest:{name}"))
    monkeypatch.setattr(engram, "render", lambda cfg: "rendered\n")
    monkeypatch.setattr(engram, "publish", lambda cfg: calls.append("publish") or 14)

    assert supervise._agent_command("up", cfg, 25) == 10
    assert supervise._agent_command("restart", cfg, 25) == 10
    assert supervise._agent_command("status", cfg, 25) == 11
    assert supervise._agent_command("logs", cfg, 7) == 12
    assert supervise._agent_command("selftest", cfg, 25) == 0
    assert supervise._agent_command("engram", cfg, 25) == 0
    assert supervise._agent_command("engram", cfg, 25, publish=True) == 14
    assert supervise._agent_command("unknown", cfg, 25) == 0
    assert "rendered" in capsys.readouterr().out
    assert calls == [
        "up",
        "down",
        "up",
        "status",
        "logs:7",
        "selftest:scout",
        "publish",
        "doctor",
    ]


def test_supervise_hostwide_dispatch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(supervise, "install", lambda: 20)
    monkeypatch.setattr(runtime, "status", lambda: 21)
    monkeypatch.setattr(runtime, "check", lambda: 22)
    monkeypatch.setattr(runtime, "install", lambda: 23)
    monkeypatch.setattr(scaffold, "init", lambda name, root: 24 if name == "scout" else 99)
    monkeypatch.setattr(upstream, "check", lambda: 25)
    monkeypatch.setattr(upstream, "update", lambda target: 26 if target == "v1.0.0" else 27)

    assert supervise._hostwide("install", None) == 20
    assert supervise._hostwide("runtime", None) == 21
    assert supervise._hostwide("runtime", "check") == 22
    assert supervise._hostwide("runtime", "install") == 23
    assert supervise._hostwide("upstream-check", None) == 25
    assert supervise._hostwide("upstream-update", "v1.0.0") == 26
    assert supervise._hostwide("other", None) is None

    monkeypatch.setattr(config, "ROOT", tmp_path)
    with pytest.raises(SystemExit, match="agnova init <name>"):
        supervise._hostwide("init", None)
    assert supervise._hostwide("init", "scout") == 24


def test_supervise_install_and_run_step(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        upstream, "read_lock", lambda: {"repo": "repo", "ref": "v1", "sha": "abcdef"}
    )
    steps: list[list[str]] = []
    monkeypatch.setattr(supervise, "run_step", lambda cmd: steps.append(list(cmd)))

    assert supervise.install() == 0
    assert steps[0][:3] == ["git", "clone", "--filter=blob:none"]
    assert steps[-1] == ["npm", "install", "-g", "@agentclientprotocol/claude-agent-acp"]
    assert "installed" in capsys.readouterr().out


def test_supervise_run_step_success_and_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        supervise.subprocess,
        "run",
        lambda cmd, check=False: SimpleNamespace(returncode=0),
    )
    supervise.run_step(["true"])
    assert "true" in capsys.readouterr().out

    monkeypatch.setattr(
        supervise.subprocess,
        "run",
        lambda cmd, check=False: SimpleNamespace(returncode=1),
    )
    with pytest.raises(SystemExit, match="failed: false"):
        supervise.run_step(["false"])
