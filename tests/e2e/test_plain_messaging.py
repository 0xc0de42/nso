"""Two independent plain clients talking through one Flask relay."""

import logging
from unittest.mock import create_autospec

import httpx
from nso_client.messaging import MessagingService
from nso_client.relay_api import RelayApi, RelayError
from nso_contracts.errors import ErrorCode
from nso_http import HttpPolicy, HttpxClient
from nso_logging import MessageLogger
from nso_protocol.plain import PlainEncryption, PlainKeyBundleGenerator
from nso_server.main import create_app
from nso_server.repository import InMemoryRelayRepository
from pydantic import AnyHttpUrl


def test_plain_round_trip_cache_and_exhaustion() -> None:
    app = create_app(InMemoryRelayRepository(max_mailbox_size=2), logging.Logger("test"))
    events = create_autospec(MessageLogger, instance=True)
    with HttpxClient(HttpPolicy(2, 4096), transport=httpx.WSGITransport(app=app)) as http:
        relay = RelayApi(http, AnyHttpUrl("http://127.0.0.1"))
        alice = MessagingService(relay, PlainKeyBundleGenerator(1), PlainEncryption(), events)
        bob = MessagingService(relay, PlainKeyBundleGenerator(2), PlainEncryption(), events)
        alice.register("alice").unwrap()
        failure = alice.send("bob", b"early").unwrap_err()
        assert isinstance(failure, RelayError) and failure.relay_code == ErrorCode.UNKNOWN_USER
        events.sent.assert_not_called()
        bob.register("bob").unwrap()
        first = alice.send("bob", b"one").unwrap()
        second = alice.send("bob", b"\xfftwo").unwrap()
        assert first.message_id != second.message_id
        events.sent.assert_called_with(second.message_id, b"\xfftwo")
        assert relay.claim_bundle("bob").unwrap().one_time_pre_key is not None
        batch = bob.receive().unwrap()
        assert [(m.sender_id, m.message_id, m.payload) for m in batch] == [
            ("alice", first.message_id, b"one"),
            ("alice", second.message_id, b"\xfftwo"),
        ]
        assert bob.receive().unwrap() == ()
        assert events.received.call_count == 2
        assert relay.claim_bundle("alice").unwrap().one_time_pre_key is not None
        reply = bob.send("alice", b"reply").unwrap()
        (message,) = alice.receive().unwrap()
        assert message.message_id == reply.message_id
        assert message.sender_id == "bob"
        assert message.payload == b"reply"
        assert "reply" not in repr(message)
        events.received.assert_called_with(reply.message_id, b"reply")
