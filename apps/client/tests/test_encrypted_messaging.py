"""Public relay transactions must not prematurely commit local key or session changes."""

from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from nso_client.encrypted import EncryptedMessagingService
from nso_client.messaging import MessagingError
from nso_client.relay_api import RelayApi, RelayError, RelayErrorKind
from nso_contracts.errors import ErrorCode
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse, MessageQueued
from nso_logging import MessageLogger
from nso_protocol.encrypted.device import DeviceKeys, create_device
from nso_protocol.encrypted.identity import generate_identity
from nso_protocol.encrypted.session import initiate, seal
from option import Err, Ok

UNKNOWN = RelayError(RelayErrorKind.TRANSPORT, True)
REJECTED = RelayError(RelayErrorKind.REJECTED, False, relay_code=ErrorCode.MAILBOX_FULL)


def keys() -> DeviceKeys:
    return create_device(generate_identity(), 2).unwrap()


def test_encrypted_registration_requires_the_seeded_user() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "alice", keys(), logger)
    assert service.send("bob", b"hi").unwrap_err() is MessagingError.NOT_REGISTERED
    assert service.receive().unwrap_err() is MessagingError.NOT_REGISTERED
    assert service.register("eve").unwrap_err() is MessagingError.WRONG_IDENTITY
    api.register_device.assert_not_called()
    api.register_device.return_value = Err(UNKNOWN)
    assert service.register("alice").unwrap_err() == UNKNOWN
    assert service.register("alice").unwrap_err() is MessagingError.RESTART_REQUIRED
    api.register_device.assert_called_once()
    assert not logger.mock_calls


def test_rejected_registration_never_publishes_a_device() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "alice", keys(), logger)
    error = RelayError(RelayErrorKind.REJECTED, False, relay_code=ErrorCode.DUPLICATE_USER)
    api.register_device.return_value = Err(error)
    assert service.register("alice").unwrap_err() == error
    assert service.send("bob", b"hi").unwrap_err() is MessagingError.NOT_REGISTERED
    assert service.receive().unwrap_err() is MessagingError.NOT_REGISTERED
    api.register_device.assert_called_once()
    api.claim_bundle.assert_not_called()
    api.drain_messages.assert_not_called()
    assert not logger.mock_calls


@pytest.mark.parametrize("failure", [UNKNOWN, REJECTED])
def test_no_reseal_after_failed_enqueue(failure: RelayError) -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "alice", keys(), logger)
    api.register_device.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.register("alice").unwrap()
    assert service.register("alice").unwrap_err() is MessagingError.ALREADY_REGISTERED
    assert service.send("alice", b"x").is_err
    assert service.send("bad/name", b"x").unwrap_err() is MessagingError.INVALID_USER
    assert service.send("bob", b"").unwrap_err() is MessagingError.EMPTY_MESSAGE
    api.claim_bundle.assert_not_called()
    api.claim_bundle.return_value = Ok(
        BundleResponse(
            user_id="bob",
            device_id=uuid4(),
            **keys().public_bundle().model_dump(exclude={"one_time_pre_keys"}),
            one_time_pre_key=None,
        )
    )
    api.enqueue_message.side_effect = lambda msg: Ok(
        MessageQueued(status="queued", message_id=msg.message_id)
    )
    service.send("bob", b"hello").unwrap()
    before = service._sessions["bob"]
    api.enqueue_message.side_effect = None
    api.enqueue_message.return_value = Err(failure)
    assert service.send("bob", b"uncertain").unwrap_err() == failure
    assert service.send("bob", b"next").unwrap_err() is MessagingError.RESTART_REQUIRED
    assert service._sessions["bob"] is before
    api.claim_bundle.assert_called_once_with("bob")
    assert api.enqueue_message.call_count == 2
    logger.sent.assert_called_once()


def test_bad_second_envelope_discards_whole_batch_and_key_retirement() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    a, b = keys(), keys()
    service = EncryptedMessagingService(api, "bob", b, logger)
    device_id = uuid4()
    api.register_device.return_value = Ok(
        DeviceRegistered(status="registered", device_id=device_id)
    )
    service.register("bob").unwrap()
    bundle = b.public_bundle()
    peer = BundleResponse(
        user_id="bob",
        device_id=device_id,
        **bundle.model_dump(exclude={"one_time_pre_keys"}),
        one_time_pre_key=bundle.one_time_pre_keys[0],
    )
    initial = initiate(a, a.address("alice", uuid4()), peer).unwrap()
    first = seal(initial, b"one")
    second = seal(first.session, b"two")
    bad = second.envelope.model_copy(update={"message_id": uuid4()})
    api.drain_messages.return_value = Ok(DrainResponse(messages=(first.envelope, bad)))
    assert service.receive().is_err
    assert not service._sessions
    assert service._keys is b
    assert not logger.mock_calls
    assert service.send("alice", b"next").unwrap_err() is MessagingError.RESTART_REQUIRED


def test_uncertain_drain_stops_client() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "bob", keys(), logger)
    api.register_device.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.register("bob").unwrap()
    api.drain_messages.return_value = Err(UNKNOWN)
    assert service.receive().unwrap_err() == UNKNOWN
    assert service.receive().unwrap_err() is MessagingError.RESTART_REQUIRED
    api.drain_messages.assert_called_once()
    assert not logger.mock_calls


def test_unrelated_peers_keep_independent_snapshots() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "alice", keys(), logger)
    api.register_device.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.register("alice").unwrap()
    peers = ("bob", "carol")
    api.claim_bundle.side_effect = [
        Ok(
            BundleResponse(
                user_id=name,
                device_id=uuid4(),
                one_time_pre_key=None,
                **keys().public_bundle().model_dump(exclude={"one_time_pre_keys"}),
            )
        )
        for name in peers
    ]
    api.enqueue_message.side_effect = lambda m: Ok(
        MessageQueued(status="queued", message_id=m.message_id)
    )
    service.send("bob", b"one").unwrap()
    service.send("carol", b"two").unwrap()
    bob, carol = (service._sessions[peer] for peer in peers)
    assert bob.session_id != carol.session_id
    service.send("bob", b"three").unwrap()
    assert service._sessions["carol"] is carol
    assert service._sessions["bob"] is not bob
    assert api.claim_bundle.call_count == 2


def test_bad_signature_leaves_no_session_or_receipt() -> None:
    api = create_autospec(RelayApi, instance=True)
    logger = create_autospec(MessageLogger, instance=True)
    service = EncryptedMessagingService(api, "alice", keys(), logger)
    api.register_device.return_value = Ok(DeviceRegistered(status="registered", device_id=uuid4()))
    service.register("alice").unwrap()
    public = keys().public_bundle()
    bad = public.signed_pre_key.model_copy(update={"signature": bytes(64)})
    api.claim_bundle.return_value = Ok(
        BundleResponse(
            user_id="bob",
            device_id=uuid4(),
            one_time_pre_key=None,
            signed_pre_key=bad,
            identity_key=public.identity_key,
            signing_key=public.signing_key,
        )
    )
    assert service.send("bob", b"private").is_err
    assert not service._sessions
    api.enqueue_message.assert_not_called()
    assert not logger.mock_calls


def test_uncertain_claim_does_not_retry_or_enqueue() -> None:
    relay = create_autospec(RelayApi, instance=True)
    events = create_autospec(MessageLogger, instance=True)
    client = EncryptedMessagingService(relay, "alice", keys(), events)
    relay.register_device.return_value = Ok(
        DeviceRegistered(status="registered", device_id=uuid4())
    )
    client.register("alice").unwrap()
    relay.claim_bundle.return_value = Err(UNKNOWN)
    assert client.send("bob", b"x").unwrap_err() == UNKNOWN
    relay.claim_bundle.assert_called_once_with("bob")
    relay.enqueue_message.assert_not_called()
    assert not events.mock_calls
