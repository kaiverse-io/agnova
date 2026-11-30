from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import coincurve
import pytest

from agnova import engram, mint_auth_tag, scaffold, selftest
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


def test_scaffold_init_writes_agent_repository_and_preserves_existing_files(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(scaffold, "_running_version", lambda: ("v0.1.0", "abc123"))

    assert scaffold.init("Scout", tmp_path, owner=OWNER_PUBKEY, relay="wss://relay.example") == 0

    lock = (tmp_path / "runtime.lock").read_text(encoding="utf-8")
    assert "repo = https://github.com/kaiverse-io/agnova.git" in lock
    env = (tmp_path / "agents/scout.env").read_text(encoding="utf-8")
    assert f"BUZZ_OWNER_PUBKEY={OWNER_PUBKEY}" in env
    assert "AGENT_ENGRAM_PATHS=SOUL.md,PRINCIPLES.md" in env
    assert (tmp_path / "memory").is_dir()
    assert (tmp_path / "skills/INDEX.md").is_file()
    assert (tmp_path / "skills/example/SKILL.md").is_file()
    assert (tmp_path / "knowledge/INDEX.md").is_file()
    assert "Scout scaffolded" in capsys.readouterr().out

    (tmp_path / "SOUL.md").write_text("custom\n", encoding="utf-8")
    assert scaffold.init("scout", tmp_path) == 0
    assert (tmp_path / "SOUL.md").read_text(encoding="utf-8") == "custom\n"
    assert "exists, left alone" in capsys.readouterr().out

    with pytest.raises(SystemExit, match="plain identifier"):
        scaffold.init("not-a-name", tmp_path)


def test_scaffold_running_version_handles_editable_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Dist:
        def read_text(self, name: str) -> str | None:
            assert name == "direct_url.json"
            return None

    monkeypatch.setattr(scaffold.metadata, "distribution", lambda name: Dist())
    monkeypatch.setattr(scaffold.metadata, "version", lambda name: "1.2.3")

    assert scaffold._running_version() == ("v1.2.3", "")

    def missing(name: str) -> object:
        raise scaffold.metadata.PackageNotFoundError

    monkeypatch.setattr(scaffold.metadata, "distribution", missing)
    monkeypatch.setattr(scaffold.metadata, "version", missing)

    assert scaffold._running_version() == ("main", "")


def test_engram_render_requires_declared_existing_sources(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path, engram_paths=["SOUL.md", "PRINCIPLES.md"])
    (tmp_path / "SOUL.md").write_text("soul\n", encoding="utf-8")
    (tmp_path / "PRINCIPLES.md").write_text("principles\n\n", encoding="utf-8")

    assert engram.render(cfg) == "soul\n\n---\n\nprinciples\n"

    with pytest.raises(SystemExit, match="engram source missing"):
        engram.render(_cfg(tmp_path, engram_paths=["MISSING.md"]))
    with pytest.raises(SystemExit, match="no AGENT_ENGRAM_PATHS"):
        engram.render(_cfg(tmp_path, engram_paths=[]))


def test_engram_publish_skips_matching_digest_and_publishes_changes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = _cfg(tmp_path, engram_paths=["SOUL.md"], owner_pubkey=OWNER_PUBKEY)
    (tmp_path / "SOUL.md").write_text("soul\n", encoding="utf-8")
    body = engram.render(cfg)
    digest = engram.hashlib.sha256(body.encode()).hexdigest()

    calls: list[tuple[list[str], str | None]] = []

    def matching_buzz(args: list[str], stdin: str | None = None) -> object:
        calls.append((args, stdin))
        return SimpleNamespace(returncode=0, stdout=digest, stderr="")

    monkeypatch.setattr(engram, "_buzz", matching_buzz)
    assert engram.publish(cfg) == 0
    assert calls == [(["mem", "hash", "core", "--owner", OWNER_PUBKEY], None)]
    assert "already matches" in capsys.readouterr().out

    def publishing_buzz(args: list[str], stdin: str | None = None) -> object:
        calls.append((args, stdin))
        if args[:3] == ["mem", "hash", "core"]:
            return SimpleNamespace(returncode=0, stdout="different", stderr="")
        return SimpleNamespace(returncode=0, stdout="ok", stderr="")

    calls.clear()
    monkeypatch.setattr(engram, "_buzz", publishing_buzz)
    monkeypatch.setattr(engram.time, "sleep", lambda seconds: None)
    assert engram.publish(cfg) == 0
    assert calls[-1] == (["mem", "set", "core", "-", "--owner", OWNER_PUBKEY], body)
    assert "published core engram" in capsys.readouterr().out

    def failing_buzz(args: list[str], stdin: str | None = None) -> object:
        if args[:3] == ["mem", "hash", "core"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="relay denied")

    monkeypatch.setattr(engram, "_buzz", failing_buzz)
    with pytest.raises(SystemExit, match="publish failed: relay denied"):
        engram.publish(cfg)

    with pytest.raises(SystemExit, match="BUZZ_OWNER_PUBKEY"):
        engram.publish(_cfg(tmp_path, engram_paths=["SOUL.md"], owner_pubkey=""))


def test_mint_auth_tag_vector_selftest_and_success(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        mint_auth_tag.digest(AGENT_PUBKEY, mint_auth_tag.VECTOR["conditions"]).hex()
        == (mint_auth_tag.VECTOR["digest"])
    )
    assert mint_auth_tag.selftest() == 0
    assert "SELFTEST: PASS" in capsys.readouterr().out

    monkeypatch.setenv("BUZZ_OWNER_PRIVATE_KEY", OWNER_SECRET)
    assert mint_auth_tag.mint(AGENT_PUBKEY, "created_at<1800000000") == 0
    printed = capsys.readouterr().out
    tag = json.loads(next(line for line in printed.splitlines() if line.startswith('["auth"')))
    assert tag[:3] == ["auth", OWNER_PUBKEY, "created_at<1800000000"]
    assert coincurve.PublicKeyXOnly(bytes.fromhex(OWNER_PUBKEY)).verify(
        bytes.fromhex(tag[3]), mint_auth_tag.digest(AGENT_PUBKEY, tag[2])
    )


@pytest.mark.parametrize(
    ("env_value", "agent", "message"),
    [
        ("", AGENT_PUBKEY, "BUZZ_OWNER_PRIVATE_KEY is unset"),
        ("nsec1nothex", AGENT_PUBKEY, "give the key as hex"),
        (OWNER_SECRET, OWNER_PUBKEY, "self-attestation is invalid"),
    ],
)
def test_mint_auth_tag_rejects_invalid_invocations(
    monkeypatch: pytest.MonkeyPatch, env_value: str, agent: str, message: str
) -> None:
    if env_value:
        monkeypatch.setenv("BUZZ_OWNER_PRIVATE_KEY", env_value)
    else:
        monkeypatch.delenv("BUZZ_OWNER_PRIVATE_KEY", raising=False)

    with pytest.raises(SystemExit, match=message):
        mint_auth_tag.mint(agent, "")


def test_selftest_upgrade_parses_status_and_auth_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    class Sock:
        def __init__(self) -> None:
            self.sent = b""
            self.reads = [
                b"HTTP/1.1 101 Switching Protocols\r\n\r\n",
                b'\x81\x0f["AUTH","abc"]',
            ]

        def sendall(self, data: bytes) -> None:
            self.sent += data

        def recv(self, size: int) -> bytes:
            del size
            return self.reads.pop(0)

        def settimeout(self, timeout: int) -> None:
            assert timeout == 15

        def close(self) -> None:
            pass

    sock = Sock()
    monkeypatch.setattr(selftest.socket, "create_connection", lambda *args, **kwargs: sock)
    passed, detail = selftest.upgrade(8443)

    assert passed is True
    assert "101 Switching Protocols" in detail
    assert '["AUTH","abc"]' in detail
    assert b"Host: 127.0.0.1:8443" in sock.sent


def test_selftest_query_posts_signed_loopback_request(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}

    class Response:
        status = 200

        def read(self) -> bytes:
            return b"ok"

    class Conn:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            captured["connect"] = (host, port, timeout)

        def request(self, method: str, path: str, body: bytes, headers: dict[str, str]) -> None:
            captured["request"] = (method, path, body, headers)

        def getresponse(self) -> Response:
            return Response()

    monkeypatch.setattr(selftest.http.client, "HTTPConnection", Conn)
    secret = coincurve.PrivateKey.from_hex("11" * 32)

    passed, detail = selftest.query(8844, secret)

    assert passed is True
    assert detail == "200 ok"
    method, path, body, headers = captured["request"]
    assert (method, path) == ("POST", "/query")
    assert b'"kinds": [9]' in body
    assert headers["Authorization"].startswith("Nostr ")


def test_selftest_run_exits_nonzero_on_probe_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = SimpleNamespace(
        name="scout",
        secret_key="11" * 32,
        frontdoor_port=8844,
        relay_url="wss://relay.example",
    )
    monkeypatch.setattr(selftest.agent_config, "load", lambda agent: cfg)
    monkeypatch.setattr(selftest, "upgrade", lambda port: (True, "101 auth"))
    monkeypatch.setattr(selftest, "query", lambda port, secret: (False, "403 denied"))

    with pytest.raises(SystemExit) as exc:
        selftest.run("scout")

    assert exc.value.code == 1
    output = capsys.readouterr().out
    assert "pubkey" in output
    assert "HTTP bridge with re-signed NIP-98: 403 denied" in output
    assert "Is the front door up?" in output
