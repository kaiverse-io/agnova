from __future__ import annotations

import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agnova import config, mint_auth_tag, runtime, upstream
from agnova.config import AgentConfig
from agnova.memory import mcp_server
from agnova.memory.git_backend import GitMemoryBackend
from agnova.memory.qortia_backend import QortiaMemoryBackend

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


def test_workspace_prefers_explicit_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AGNOVA_HOME", str(tmp_path))

    assert config._workspace() == tmp_path.resolve()


def test_workspace_uses_git_root_when_available(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("AGNOVA_HOME", raising=False)
    monkeypatch.setattr(
        config.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=f"{tmp_path}\n"),
    )

    assert config._workspace() == tmp_path.resolve()


def test_workspace_falls_back_to_cwd_on_git_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("AGNOVA_HOME", raising=False)
    monkeypatch.chdir(tmp_path)

    def fail_git(*args: object, **kwargs: object) -> object:
        raise OSError("git unavailable")

    monkeypatch.setattr(config.subprocess, "run", fail_git)

    assert config._workspace() == tmp_path.resolve()


def test_load_merges_file_and_environment_with_host_precedence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    agents = tmp_path / "agents"
    var = tmp_path / "var"
    agents.mkdir()
    (agents / "scout.env").write_text(
        "\n".join(
            [
                "BUZZ_AGENT_LABEL=File Scout",
                "BUZZ_RELAY_URL=wss://file-relay.example",
                "BUZZ_PRIVATE_KEY=file-secret",
                "BUZZ_OWNER_PUBKEY=file-owner",
                "BUZZ_FRONTDOOR_PORT=9001",
                "BUZZ_ACP_AGENT_COMMAND=file-agent",
                "BUZZ_ACP_RESPOND_TO=owner-only",
                'BUZZ_AUTH_TAG=["auth"]',
                "BUZZ_AGENT_HOME=.",
                "AGNOVA_TRANSPORT=direct",
                "AGENT_ENGRAM_PATHS=SOUL.md, PRINCIPLES.md",
                "AGENT_CHECKPOINT_PATHS=memory/, MEMORY.md",
                "AGENT_CHECKPOINT_INTERVAL=5",
                "AGENT_CHECKPOINT_UPLOAD_URL=https://checkpoint.example/upload",
                "AGENT_CHECKPOINT_TOKEN=file-token",
                "AGENT_DNA_HASH=sha256:" + "a" * 64,
                "AGENT_DNA_PATHS=SOUL.md,USER.md",
                "AGENT_MEMORY_BACKEND=git",
                "BUZZ_ACP_EXTRA=kept-for-harness",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "AGENTS_DIR", agents)
    monkeypatch.setattr(config, "VAR_DIR", var)
    monkeypatch.setenv("BUZZ_PRIVATE_KEY", "env-secret")
    monkeypatch.setenv("BUZZ_RELAY_URL", "wss://env-relay.example")
    monkeypatch.setenv("AGENT_CHECKPOINT_TOKEN", "env-token")

    cfg = config.load("Scout")

    assert cfg.name == "scout"
    assert cfg.secret_key == "env-secret"
    assert cfg.relay_url == "wss://env-relay.example"
    assert cfg.checkpoint_interval == 60
    assert cfg.engram_paths == ["SOUL.md", "PRINCIPLES.md"]
    assert cfg.checkpoint_paths == ["memory/", "MEMORY.md"]
    assert cfg.dna_paths == ["SOUL.md", "USER.md"]
    assert cfg.env["BUZZ_ACP_EXTRA"] == "kept-for-harness"
    assert "BUZZ_ACP_AGENT_COMMAND" in cfg.env
    assert cfg.var.is_dir()

    env = cfg.harness_env()
    assert env["BUZZ_RELAY_URL"] == "wss://env-relay.example"
    assert env["BUZZ_PRIVATE_KEY"] == "env-secret"
    assert env["BUZZ_ACP_AGENT_OWNER"] == "file-owner"
    assert env["BUZZ_AUTH_TAG"] == '["auth"]'
    assert env["AGENT_CHECKPOINT_TOKEN"] == "env-token"
    assert env["AGENT_MEMORY_BACKEND"] == "git"
    assert env["BUZZ_ACP_MCP_COMMAND"] == "agnova-memory"


def test_harness_env_lets_the_agents_own_env_claim_the_mcp_slot(tmp_path: Path) -> None:
    """buzz-acp's --mcp-command is a single slot (no --mcp-args, unlike
    --agent-command/--agent-args) — an operator who wants something other
    than agnova-memory there must still be able to have it."""
    cfg = _cfg(tmp_path, env={"BUZZ_ACP_MCP_COMMAND": "buzz-cli"})

    assert cfg.harness_env()["BUZZ_ACP_MCP_COMMAND"] == "buzz-cli"


def test_load_reports_actionable_errors(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    agents = tmp_path / "agents"
    agents.mkdir()
    (agents / "example.env").write_text("", encoding="utf-8")
    (agents / "scout.env").write_text("BUZZ_RELAY_URL=wss://relay.example\n", encoding="utf-8")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "AGENTS_DIR", agents)
    monkeypatch.setattr(config, "VAR_DIR", tmp_path / "var")
    monkeypatch.delenv("BUZZ_AGENT_NAME", raising=False)
    monkeypatch.delenv("BUZZ_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("BUZZ_RELAY_URL", raising=False)

    with pytest.raises(SystemExit, match="available: scout"):
        config.load()
    with pytest.raises(SystemExit, match=r"expected agents/missing\.env"):
        config.load("missing")
    with pytest.raises(SystemExit, match="BUZZ_PRIVATE_KEY is not set"):
        config.load("scout")

    (agents / "scout.env").write_text("BUZZ_PRIVATE_KEY=secret\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="BUZZ_RELAY_URL is not set"):
        config.load("scout")


@pytest.mark.parametrize(
    ("transport", "proxy", "expected"),
    [
        ("direct", "http://proxy", False),
        ("frontdoor", "", True),
        ("auto", "http://proxy", True),
        ("auto", "", False),
    ],
)
def test_agent_config_transport_modes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, transport: str, proxy: str, expected: bool
) -> None:
    if proxy:
        monkeypatch.setenv("HTTPS_PROXY", proxy)
    else:
        monkeypatch.delenv("HTTPS_PROXY", raising=False)
        monkeypatch.delenv("https_proxy", raising=False)
    cfg = _cfg(tmp_path, transport=transport)

    assert cfg.uses_frontdoor is expected
    assert cfg.local_relay_url == (
        f"ws://127.0.0.1:{cfg.frontdoor_port}" if expected else cfg.relay_url
    )
    assert cfg.path("frontdoor.pid") == cfg.var / "frontdoor.pid"


def test_git_memory_edges(tmp_path: Path) -> None:
    backend = GitMemoryBackend(tmp_path)
    (tmp_path / "MEMORY.md").write_text("Durable Dharma\n", encoding="utf-8")
    memory_dir = tmp_path / "memory"
    memory_dir.mkdir()
    for index in range(8):
        (memory_dir / f"2026-08-{index + 1:02d}.md").write_text(f"day {index}\n", encoding="utf-8")

    context = backend.context(budget=30)
    assert context.startswith("Durable Dharma")
    assert len(context) <= 30
    assert backend.recall("") == []
    assert backend.recall("dharma")[0].id == "file:MEMORY.md"

    with pytest.raises(ValueError, match="invalid memory id"):
        backend.remember([{"id": "../escape", "content": "bad"}])
    with pytest.raises(ValueError, match="invalid memory id"):
        backend.forget("../escape")


def test_mcp_backend_selection(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BUZZ_AGENT_HOME", str(tmp_path))
    monkeypatch.delenv("AGNOVA_HOME", raising=False)
    monkeypatch.setenv("AGENT_MEMORY_BACKEND", "git")

    backend = mcp_server._backend()
    assert isinstance(backend, GitMemoryBackend)
    assert backend.home == tmp_path.resolve()

    monkeypatch.setenv("AGENT_MEMORY_BACKEND", "unknown-backend")
    with pytest.raises(SystemExit, match="not implemented"):
        mcp_server._backend()

    monkeypatch.setenv("AGENT_MEMORY_BACKEND", "qortia")
    monkeypatch.delenv("QORTIA_URL", raising=False)
    monkeypatch.delenv("QORTIA_API_KEY", raising=False)
    monkeypatch.delenv("QORTIA_AGENT_ID", raising=False)
    with pytest.raises(SystemExit, match="QORTIA_URL, QORTIA_API_KEY, QORTIA_AGENT_ID"):
        mcp_server._backend()

    monkeypatch.setenv("QORTIA_URL", "https://qortia.example")
    monkeypatch.setenv("QORTIA_API_KEY", "key-123")
    monkeypatch.setenv("QORTIA_AGENT_ID", "11111111-1111-1111-1111-111111111111")
    qortia_backend = mcp_server._backend()
    assert isinstance(qortia_backend, QortiaMemoryBackend)


def test_mcp_dispatch_covers_tools_and_json_rpc(tmp_path: Path) -> None:
    backend = GitMemoryBackend(tmp_path)

    assert mcp_server._handle(backend, {"id": 1, "method": "initialize"})["result"][
        "capabilities"
    ] == {"tools": {}}
    assert mcp_server._handle(backend, {"method": "notifications/initialized"}) is None
    assert mcp_server._handle(backend, {"method": "missing"}) is None
    assert mcp_server._handle(backend, {"id": 9, "method": "missing"})["error"]["code"] == -32601

    remembered = mcp_server._handle(
        backend,
        {
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "remember",
                "arguments": {"items": [{"id": "lesson", "type": "lesson", "content": "Dharma"}]},
            },
        },
    )
    assert json.loads(remembered["result"]["content"][0]["text"])[0]["id"] == "lesson"

    for tool_name, arguments in (
        ("context", {"budget": 20}),
        ("recall", {"query": "dharma", "filters": {"type": "lesson"}}),
        ("forget", {"id": "lesson"}),
    ):
        reply = mcp_server._handle(
            backend,
            {
                "id": 3,
                "method": "tools/call",
                "params": {"name": tool_name, "arguments": arguments},
            },
        )
        assert "content" in reply["result"]

    error = mcp_server._handle(
        backend,
        {
            "id": 4,
            "method": "tools/call",
            "params": {"name": "remember", "arguments": {"items": "not-a-list"}},
        },
    )
    assert error["result"]["isError"] is True
    assert "items must be an array" in error["result"]["content"][0]["text"]


def test_mcp_main_ignores_bad_lines_and_flushes_replies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(mcp_server, "_backend", lambda: GitMemoryBackend(tmp_path))
    monkeypatch.setattr(
        mcp_server.sys,
        "stdin",
        io.StringIO('not-json\n\n{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n'),
    )
    stdout = io.StringIO()
    monkeypatch.setattr(mcp_server.sys, "stdout", stdout)

    mcp_server.main()

    lines = stdout.getvalue().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["result"]["tools"] == mcp_server.TOOLS


def test_runtime_read_lock_and_missing_keys(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(runtime, "ROOT", tmp_path)
    (tmp_path / runtime.LOCK).write_text(
        "# comment\nrepo = https://example/repo.git\nignored\nref = main\nsha = abc123\n",
        encoding="utf-8",
    )

    assert runtime.read_lock() == {
        "repo": "https://example/repo.git",
        "ref": "main",
        "sha": "abc123",
    }

    (tmp_path / runtime.LOCK).write_text("repo = r\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="missing: ref, sha"):
        runtime.read_lock()

    (tmp_path / runtime.LOCK).unlink()
    with pytest.raises(SystemExit, match=r"no runtime\.lock"):
        runtime.read_lock()


def test_runtime_installed_sha_from_direct_url(monkeypatch: pytest.MonkeyPatch) -> None:
    class Dist:
        def __init__(self, raw: str | None) -> None:
            self.raw = raw

        def read_text(self, name: str) -> str | None:
            assert name == "direct_url.json"
            return self.raw

    monkeypatch.setattr(
        runtime.metadata,
        "distribution",
        lambda name: Dist('{"vcs_info":{"commit_id":"abc"}}'),
    )
    assert runtime.installed_sha() == "abc"

    monkeypatch.setattr(runtime.metadata, "distribution", lambda name: Dist("{}"))
    assert runtime.installed_sha() is None

    def missing(name: str) -> object:
        raise runtime.metadata.PackageNotFoundError

    monkeypatch.setattr(runtime.metadata, "distribution", missing)
    assert runtime.installed_sha() is None


def test_runtime_status_check_and_install(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = {"repo": "https://github.com/kaiverse-io/agnova.git", "ref": "main", "sha": "abcdef"}
    monkeypatch.setattr(runtime, "read_lock", lambda: lock)
    monkeypatch.setattr(runtime, "installed_sha", lambda: None)
    assert runtime.status() == 0
    assert "not a pinned install" in capsys.readouterr().out

    monkeypatch.setattr(runtime, "installed_sha", lambda: "abcdef")
    assert runtime.status() == 0
    assert "match" in capsys.readouterr().out

    monkeypatch.setattr(runtime, "installed_sha", lambda: "000000")
    assert runtime.status() == 1
    assert "drift" in capsys.readouterr().out

    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="abcdef refs/heads/main\n"),
    )
    assert runtime.check() == 0

    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="no route"),
    )
    with pytest.raises(SystemExit, match="could not reach"):
        runtime.check()

    monkeypatch.setattr(runtime, "installed_sha", lambda: "abcdef")
    assert runtime.install() == 0

    calls: list[list[str]] = []
    monkeypatch.setattr(runtime, "installed_sha", lambda: "old")
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda args, **kwargs: calls.append(args) or SimpleNamespace(returncode=0),
    )
    assert runtime.install() == 0
    assert calls[0][:4] == [runtime.sys.executable, "-m", "pip", "install"]
    assert calls[0][-1] == "agnova @ git+https://github.com/kaiverse-io/agnova@abcdef"

    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=2),
    )
    with pytest.raises(SystemExit, match="pip install failed"):
        runtime.install()


def test_upstream_release_resolution_and_lock_updates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = tmp_path / "upstream.lock"
    lock.write_text(
        "repo = https://example/buzz.git\nref = v1.0.0\nsha = oldsha\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(upstream, "LOCK", lock)

    fake_stdout = "\n".join(
        [
            "zzz\trefs/tags/not-semver",
            "sha200\trefs/tags/v2.0.0",
            "sha101\trefs/tags/v1.0.1",
        ]
    )
    monkeypatch.setattr(
        upstream.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=fake_stdout, stderr=""),
    )

    assert upstream.read_lock()["sha"] == "oldsha"
    assert upstream.remote_tags("https://example/buzz.git") == [
        ((1, 0, 1), "v1.0.1", "sha101"),
        ((2, 0, 0), "v2.0.0", "sha200"),
    ]
    assert upstream.check() == 0
    assert "newer release" in capsys.readouterr().out
    assert upstream.update("v1.0.1") == 0
    assert "ref = v1.0.1" in lock.read_text(encoding="utf-8")
    assert "sha = sha101" in lock.read_text(encoding="utf-8")

    assert upstream.update("v1.0.1") == 0
    assert "already on v1.0.1" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="no release tag"):
        upstream.update("v9.9.9")

    upstream.clone_args()
    assert "git clone --filter=blob:none" in capsys.readouterr().out


def test_upstream_remote_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        upstream.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="denied"),
    )

    with pytest.raises(SystemExit, match="could not reach"):
        upstream.remote_tags("https://example/buzz.git")
