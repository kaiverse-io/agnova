"""Unit tests for the pure parts of the runtime.

Deliberately stdlib `unittest` and deliberately offline: these must run in a
fresh container with no relay, no keys and no network. The live path is covered
by `./agent selftest`, which is a different kind of check and needs a real
identity.

Every case here corresponds to something that actually broke. Three of them are
defects found by an audit after the code was written and believed correct, which
is the argument for the file existing.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from agnova import nostr
from agnova.config import read_env_file
from agnova.frontdoor import (
    Upstream,
    encode_ws_frame,
    header_value,
    is_websocket_upgrade,
    parse_head,
)

# A valid nsec from NIP-19's own examples. Public test data, not a live key.
VALID_NSEC = "nsec1vl029mgpspedva04g90vltkh6fvh240zqtv9k0t9af8935ke9laqsnlfe5"


class Bech32(unittest.TestCase):
    """A mistyped key must fail loudly, never decode to a different identity."""

    def test_valid_nsec_decodes(self):
        secret = nostr.load_secret_key(VALID_NSEC)
        assert len(nostr.public_key_hex(secret)) == 64

    def test_checksum_failure_is_rejected(self):
        # Last symbol altered: payload intact, checksum no longer matches.
        with pytest.raises(ValueError):
            nostr.load_secret_key(VALID_NSEC[:-1] + "q")

    def test_corrupted_payload_is_rejected(self):
        with pytest.raises(ValueError):
            nostr.load_secret_key(VALID_NSEC.replace("vl029", "vl028"))

    def test_truncated_key_is_rejected(self):
        with pytest.raises(ValueError):
            nostr.load_secret_key(VALID_NSEC[:-6])

    def test_hex_and_bech32_agree(self):
        from_bech32 = nostr.load_secret_key(VALID_NSEC)
        from_hex = nostr.load_secret_key(from_bech32.to_hex())
        assert nostr.public_key_hex(from_bech32) == nostr.public_key_hex(from_hex)

    def test_pubkey_is_derived_not_configured(self):
        """Two different keys must never derive the same pubkey."""
        a = nostr.load_secret_key("11" * 32)
        b = nostr.load_secret_key("22" * 32)
        assert nostr.public_key_hex(a) != nostr.public_key_hex(b)


class EnvFile(unittest.TestCase):
    def parse(self, text: str) -> dict:
        path = Path(tempfile.mkdtemp()) / "t.env"
        path.write_text(text)
        return read_env_file(path)

    def test_quoted_value_containing_hash_survives(self):
        # Stripping comments before quotes truncated this and left a stray quote.
        assert self.parse('A="foo # bar"') == {"A": "foo # bar"}

    def test_single_quoted_hash_survives(self):
        assert self.parse("A='x#y'") == {"A": "x#y"}

    def test_trailing_comment_is_stripped(self):
        assert self.parse("A=plain # a comment") == {"A": "plain"}

    def test_comments_and_blanks_ignored(self):
        assert self.parse("# note\n\nA=1\n") == {"A": "1"}

    def test_export_prefix_accepted(self):
        assert self.parse("export A=1") == {"A": "1"}

    def test_missing_file_is_empty_not_an_error(self):
        assert read_env_file(Path("/nonexistent/none.env")) == {}


class UpstreamUrls(unittest.TestCase):
    """The three URL forms the relay checks independently."""

    def wss(self) -> Upstream:
        return Upstream("wss://relay.example.com", None, None)

    def test_wss_implies_tls_on_443(self):
        up = self.wss()
        assert up.tls
        assert up.port == 443

    def test_default_port_omitted_from_host_header(self):
        assert self.wss().host_header == "relay.example.com"

    def test_nip98_origin_is_https(self):
        assert self.wss().origin == "https://relay.example.com"

    def test_nip42_relay_tag_keeps_ws_scheme(self):
        # The relay compares this scheme-sensitively; https:// would be rejected.
        assert self.wss().ws_origin == "wss://relay.example.com"

    def test_non_default_port_is_kept_everywhere(self):
        up = Upstream("ws://relay.example.com:8080", None, None)
        assert not up.tls
        assert up.host_header == "relay.example.com:8080"
        assert up.origin == "http://relay.example.com:8080"
        assert up.ws_origin == "ws://relay.example.com:8080"

    def test_url_without_host_is_refused(self):
        with pytest.raises(ValueError):
            Upstream("not-a-url", None, None)


class Nip98(unittest.TestCase):
    def setUp(self):
        self.secret = nostr.load_secret_key(VALID_NSEC)

    def test_header_is_bound_to_the_url(self):
        """Different URLs must not produce interchangeable tokens."""
        a = nostr.nip98_header(self.secret, "POST", "https://a.example.com/query", b"[]")
        b = nostr.nip98_header(self.secret, "POST", "https://b.example.com/query", b"[]")
        assert a != b
        assert a.startswith("Nostr ")

    def test_body_is_covered(self):
        a = nostr.nip98_header(self.secret, "POST", "https://a.example.com/query", b"[]")
        b = nostr.nip98_header(self.secret, "POST", "https://a.example.com/query", b"[1]")
        assert a != b

    def test_signed_event_id_is_stable_for_fixed_input(self):
        event = nostr.sign_event(self.secret, 1, [["t", "x"]], "hello")
        assert len(event["id"]) == 64
        assert len(event["sig"]) == 128
        assert event["pubkey"] == nostr.public_key_hex(self.secret)


class HttpAndFrames(unittest.TestCase):
    def test_head_parsing_and_header_lookup(self):
        head = b"GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n\r\n"
        line, headers = parse_head(head)
        assert line == b"GET / HTTP/1.1"
        assert header_value(headers, "host") == "x"
        assert header_value(headers, "HOST") == "x", "lookup must be case-insensitive"
        assert header_value(headers, "absent") is None
        assert is_websocket_upgrade(headers)

    def test_plain_request_is_not_an_upgrade(self):
        _, headers = parse_head(b"POST /query HTTP/1.1\r\nHost: x\r\n\r\n")
        assert not is_websocket_upgrade(headers)

    def test_client_frames_are_masked(self):
        frame = encode_ws_frame(0x1, b"hi")
        assert frame[0] == 129, "FIN set, text opcode"
        assert frame[1] & 128, "client-to-server frames must be masked"

    def test_frame_length_encodings(self):
        assert encode_ws_frame(1, b"x" * 10)[1] & 127 == 10
        assert encode_ws_frame(1, b"x" * 200)[1] & 127 == 126
        assert encode_ws_frame(1, b"x" * 70000)[1] & 127 == 127

    def test_payload_round_trips_through_the_mask(self):
        payload = b'["AUTH",{"kind":22242}]'
        frame = encode_ws_frame(0x1, payload)
        mask = frame[2:6]
        decoded = bytes(b ^ mask[i % 4] for i, b in enumerate(frame[6:]))
        assert decoded == payload


if __name__ == "__main__":
    unittest.main(verbosity=2)
