"""The relay service emits only approved metadata for successful operations."""

import json
import logging
from uuid import uuid4

import pytest
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import PublicPreKey, SignedPreKey
from nso_logging import configure_logger
from nso_server.relay import Relay
from nso_server.repository import InMemoryRelayRepository


def test_events_exclude_content_and_failed_operations(capsys: pytest.CaptureFixture[str]) -> None:
    logger = configure_logger(logging.Logger("relay"), "DEBUG")
    relay = Relay(InMemoryRelayRepository(max_mailbox_size=1), logger)
    request = RegisterDevice(
        user_id="alice",
        identity_key=b"I" * 32,
        signing_key=b"S" * 32,
        signed_pre_key=SignedPreKey(key_id=1, public_key=b"P" * 32, signature=b"X" * 64),
        one_time_pre_keys=(PublicPreKey(key_id=2, public_key=b"O" * 32),),
    )
    device = relay.register_device(request).unwrap().device_id
    assert relay.register_device(request).is_err
    relay.claim_bundle("alice").unwrap()
    envelope = MessageEnvelope(
        message_id=uuid4(),
        sender_id="alice",
        recipient_id="alice",
        recipient_device_id=device,
        payload=b"secret",
    )
    relay.enqueue_message(envelope).unwrap()
    assert relay.enqueue_message(envelope).is_err
    relay.drain_messages("alice").unwrap()
    records = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    for record in records:
        for field in ("timestamp", "level", "logger"):
            record.pop(field)
    assert records == [
        {"event": "device_registered"},
        {"event": "bundle_claimed"},
        {"event": "message_queued", "message_id": str(envelope.message_id), "byte_count": 6},
        {"event": "mailbox_drained", "message_count": 1},
    ]
