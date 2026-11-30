from __future__ import annotations

import asyncio
import ssl
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import coincurve
import pytest

from agnova import frontdoor, nostr


class Writer:
    def __init__(self) -> None:
        self.data = bytearray()
        self.closed = False
        self.drains = 0
        self.tls: tuple[ssl.SSLContext, str] | None = None

    def write(self, data: bytes) -> None:
        self.data.extend(data)

    async def drain(self) -> None:
        self.drains += 1

    def close(self) -> None:
        self.closed = True

    async def start_tls(self, ctx: ssl.SSLContext, server_hostname: str) -> None:
        self.tls = (ctx, server_hostname)


class ClosingWriter(Writer):
    def close(self) -> None:
        super().close()
        raise RuntimeError("already gone")


async def reader_with(data: bytes) -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return reader


def secret() -> coincurve.PrivateKey:
    return nostr.load_secret_key("11" * 32)


def test_handle_closes_bad_client_requests() -> None:
    async def run_case(data: bytes) -> Writer:
        door = frontdoor.FrontDoor(frontdoor.Upstream("wss://relay.example", None, None), secret())
        writer = Writer()
        await door.handle(await reader_with(data), writer)
        return writer

    assert asyncio.run(run_case(b"not-http\r\n\r\n")).closed is True
    oversized = b"GET / HTTP/1.1\r\n" + (b"X: y\r\n" * 20000) + b"\r\n"
    assert asyncio.run(run_case(oversized)).closed is True


def test_handle_returns_502_when_upstream_connect_fails() -> None:
    class FailedUpstream(frontdoor.Upstream):
        async def connect(self) -> tuple[asyncio.StreamReader, Writer]:
            raise OSError("no route")

    door = frontdoor.FrontDoor(
        FailedUpstream("wss://relay.example", None, None), secret(), quiet=True
    )
    writer = Writer()

    async def run() -> None:
        await door.handle(await reader_with(b"GET / HTTP/1.1\r\nHost: local\r\n\r\n"), writer)

    asyncio.run(run())

    assert b"502 Bad Gateway" in bytes(writer.data)
    assert writer.closed is True


def test_handle_rewrites_http_request_and_pipes_response() -> None:
    up_writer = Writer()
    up_reader_holder: list[asyncio.StreamReader] = []

    class Up(frontdoor.Upstream):
        async def connect(self) -> tuple[asyncio.StreamReader, Writer]:
            return up_reader_holder[0], up_writer

    door = frontdoor.FrontDoor(Up("wss://relay.example", None, None), secret(), quiet=True)
    client_writer = Writer()
    request = (
        b"POST /query HTTP/1.1\r\n"
        b"Host: 127.0.0.1:8443\r\n"
        b"Authorization: stale\r\n"
        b"Content-Length: 2\r\n"
        b"Connection: keep-alive\r\n"
        b"\r\n{}"
    )

    async def run() -> None:
        up_reader_holder.append(
            await reader_with(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
        )
        await door.handle(await reader_with(request), client_writer)

    asyncio.run(run())

    sent = bytes(up_writer.data)
    assert sent.startswith(b"POST /query HTTP/1.1\r\nHost: relay.example\r\n")
    assert b"Authorization: Nostr " in sent
    assert sent.endswith(b"\r\n\r\n{}")
    assert bytes(client_writer.data).endswith(b"\r\n\r\nok")


def test_handle_websocket_uses_frame_pump(monkeypatch: pytest.MonkeyPatch) -> None:
    up_writer = Writer()
    up_reader_holder: list[asyncio.StreamReader] = []
    pumped: list[tuple[asyncio.StreamReader, Writer]] = []

    class Up(frontdoor.Upstream):
        async def connect(self) -> tuple[asyncio.StreamReader, Writer]:
            return up_reader_holder[0], up_writer

    async def fake_pump(reader: asyncio.StreamReader, writer: Writer) -> None:
        pumped.append((reader, writer))
        writer.close()

    door = frontdoor.FrontDoor(Up("wss://relay.example", None, None), secret(), quiet=True)
    monkeypatch.setattr(door, "pump_client_frames", fake_pump)

    async def run() -> None:
        up_reader_holder.append(await reader_with(b"HTTP/1.1 101 Switching Protocols\r\n\r\n"))
        await door.handle(
            await reader_with(b"GET / HTTP/1.1\r\nHost: local\r\nUpgrade: websocket\r\n\r\n"),
            Writer(),
        )

    asyncio.run(run())

    assert pumped and pumped[0][1] is up_writer
    assert b"Connection: close" not in bytes(up_writer.data)


def test_serve_starts_server_and_logs_route(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    class Server:
        async def __aenter__(self) -> Server:
            return self

        async def __aexit__(self, *exc: object) -> None:
            return None

        async def serve_forever(self) -> None:
            raise RuntimeError("stop")

    async def start_server(handler: object, host: str, port: int) -> Server:
        seen["start"] = (handler, host, port)
        return Server()

    monkeypatch.setenv("HTTPS_PROXY", "http://live-proxy:3128")
    monkeypatch.setattr(frontdoor.asyncio, "start_server", start_server)
    door = frontdoor.FrontDoor(
        frontdoor.Upstream("wss://relay.example", "http://proxy:1", None), secret()
    )

    with pytest.raises(RuntimeError, match="stop"):
        asyncio.run(door.serve("127.0.0.1", 9999))

    assert seen["start"][1:] == ("127.0.0.1", 9999)


def test_ca_bundle_prefers_explicit_then_existing_standard_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    explicit = tmp_path / "explicit.pem"
    standard = tmp_path / "standard.pem"
    explicit.write_text("ca", encoding="utf-8")
    standard.write_text("ca", encoding="utf-8")

    monkeypatch.setenv("BUZZ_CA_BUNDLE", str(explicit))
    assert frontdoor.ca_bundle() == str(explicit)

    monkeypatch.delenv("BUZZ_CA_BUNDLE")
    monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "missing.pem"))
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(standard))
    assert frontdoor.ca_bundle() == str(standard)

    monkeypatch.delenv("SSL_CERT_FILE")
    monkeypatch.delenv("REQUESTS_CA_BUNDLE")
    assert frontdoor.ca_bundle() is None


def test_build_validates_environment_and_constructs_frontdoor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("BUZZ_RELAY_URL", raising=False)
    monkeypatch.delenv("BUZZ_PRIVATE_KEY", raising=False)

    with pytest.raises(SystemExit, match="BUZZ_RELAY_URL"):
        frontdoor.build()

    monkeypatch.setenv("BUZZ_RELAY_URL", "wss://relay.example")
    with pytest.raises(SystemExit, match="BUZZ_PRIVATE_KEY"):
        frontdoor.build()

    monkeypatch.setenv("BUZZ_PRIVATE_KEY", "11" * 32)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    door = frontdoor.build(quiet=True)
    assert door.quiet is True
    assert door.upstream.proxy == urlparse("http://proxy.example:3128")
    assert nostr.public_key_hex(door.secret) == nostr.public_key_hex(secret())


def test_main_runs_server_and_swallows_keyboard_interrupt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    served: list[tuple[str, int, bool]] = []

    class Door:
        def __init__(self, quiet: bool) -> None:
            self.quiet = quiet

        async def serve(self, host: str, port: int) -> None:
            served.append((host, port, self.quiet))

    def fake_build(
        relay_url: str | None = None, secret_raw: str | None = None, quiet: bool = False
    ) -> Door:
        del relay_url, secret_raw
        return Door(quiet)

    monkeypatch.setattr(frontdoor, "build", fake_build)
    monkeypatch.setattr(
        frontdoor.sys, "argv", ["frontdoor", "--host", "0.0.0.0", "--port", "9000", "--quiet"]
    )
    frontdoor.main()
    assert served == [("0.0.0.0", 9000, True)]

    def raise_interrupt(coro: object) -> None:
        if hasattr(coro, "close"):
            coro.close()  # type: ignore[union-attr]
        raise KeyboardInterrupt

    monkeypatch.setattr(frontdoor.asyncio, "run", raise_interrupt)
    monkeypatch.setattr(frontdoor.sys, "argv", ["frontdoor"])
    frontdoor.main()


def test_main_uses_default_port_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: list[tuple[str, int]] = []

    async def fake_serve(host: str, port: int) -> None:
        observed.append((host, port))

    monkeypatch.setenv("BUZZ_FRONTDOOR_PORT", "9777")
    monkeypatch.setattr(frontdoor, "build", lambda quiet=False: SimpleNamespace(serve=fake_serve))
    monkeypatch.setattr(frontdoor.sys, "argv", ["frontdoor"])

    frontdoor.main()

    assert observed == [("127.0.0.1", 9777)]
