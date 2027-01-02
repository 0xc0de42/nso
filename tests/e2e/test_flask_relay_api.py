"""Exercise the client adapter and the actual Flask routes without binding a port."""

import logging
from uuid import uuid4

import httpx
from nso_client.relay_api import RelayApi
from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import PublicPreKey, SignedPreKey
from nso_http import HttpPolicy, HttpxClient
from nso_server.main import create_app
from nso_server.repository import InMemoryRelayRepository
from pydantic import AnyHttpUrl


def registration(name: str) -> RegisterDevice:
    return RegisterDevice(
        user_id=name,
        identity_key=b"I" * 32,
        signing_key=b"S" * 32,
        signed_pre_key=SignedPreKey(key_id=1, public_key=b"P" * 32, signature=b"X" * 64),
        one_time_pre_keys=(PublicPreKey(key_id=2, public_key=b"O" * 32),),
    )


def test_client_adapter_against_flask() -> None:
    app = create_app(InMemoryRelayRepository(max_mailbox_size=1), logging.Logger("test"))
    with HttpxClient(HttpPolicy(2, 4096), transport=httpx.WSGITransport(app=app)) as http:
        api = RelayApi(http, AnyHttpUrl("http://relay"))
        alice = api.register_device(registration("alice")).unwrap()
        bob = api.register_device(registration("bob")).unwrap()
        assert alice.device_id != bob.device_id
        assert (
            api.register_device(registration("bob")).unwrap_err().relay_code
            == ErrorCode.DUPLICATE_USER
        )
        assert api.claim_bundle("unknown").unwrap_err().relay_code == ErrorCode.UNKNOWN_USER
        peer = api.claim_bundle("bob").unwrap()
        assert peer.device_id == bob.device_id
        assert peer.one_time_pre_key == registration("bob").one_time_pre_keys[0]
        assert api.claim_bundle("bob").unwrap().one_time_pre_key is None
        envelope = MessageEnvelope(
            message_id=uuid4(),
            sender_id="alice",
            recipient_id="bob",
            recipient_device_id=peer.device_id,
            payload=b"\xffhello",
        )
        assert api.enqueue_message(envelope).unwrap().message_id == envelope.message_id
        assert api.enqueue_message(envelope).unwrap_err().relay_code == ErrorCode.MAILBOX_FULL
        assert api.drain_messages("bob", bob.device_id).unwrap().messages == (envelope,)
        assert api.drain_messages("bob", bob.device_id).unwrap().messages == ()
