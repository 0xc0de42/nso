"""Messaging lifecycle and single-attempt failure handling."""

import logging
from unittest.mock import create_autospec, patch
from uuid import uuid4

import pytest
from nso_client.messaging import MessagingError, MessagingService
from nso_client.relay_api import RelayApi, RelayError, RelayErrorKind
from nso_client.startup.config import ClientSettings, RuntimeConfig
from nso_client.startup.env import Profile
from nso_client.startup.messaging import open_messaging
from nso_contracts.requests import MessageEnvelope
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse
from nso_logging import MessageLogger
from nso_protocol.encryption import EncryptionError, EncryptionMode
from nso_protocol.keys import BundleGenerationError, KeyBundleGenerator
from nso_protocol.plain import PlainEncryption, PlainKeyBundleGenerator
from option import Err, Ok
from pydantic import AnyHttpUrl


def runtime(
    profile: Profile = Profile.DEV,
    mode: EncryptionMode = EncryptionMode.PLAIN,
    url: str = "http://127.0.0.1:8000",
) -> RuntimeConfig:
    logger = logging.Logger("test")
    settings = ClientSettings(
        environment=profile,
        encryption_mode=mode,
        server_url=AnyHttpUrl(url),
        timeout_seconds=1,
        max_response_bytes=4096,
        log_level="DEBUG",
        prekey_batch_size=2,
        identity=None,
    )
    return RuntimeConfig(settings, logger, MessageLogger(logger, mode == EncryptionMode.PLAIN))


@pytest.mark.parametrize(
    "config",
    [
        runtime(Profile.PROD, EncryptionMode.ENCRYPTED),
        runtime(mode=EncryptionMode.ENCRYPTED),
        runtime(url="http://127.0.0.1.example.org"),
    ],
)
def test_unsupported_runtime_never_opens_http(
    config: RuntimeConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(settings: ClientSettings) -> None:
        pytest.fail("Unexpected relay access")

    monkeypatch.setattr("nso_client.startup.messaging.open_relay_api", forbidden)
    with open_messaging(config) as result:
        assert result.is_err


def test_local_guards_and_failed_registration() -> None:
    relay = create_autospec(RelayApi, instance=True)
    keys = create_autospec(KeyBundleGenerator, instance=True)
    client = MessagingService(relay, keys, PlainEncryption(), runtime().messages)
    assert client.receive().unwrap_err() is MessagingError.NOT_REGISTERED
    assert client.send("bob", b"x").unwrap_err() is MessagingError.NOT_REGISTERED
    assert client.register("bad/name").unwrap_err() is MessagingError.INVALID_USER
    keys.generate.assert_not_called()
    keys.generate.return_value = Err(BundleGenerationError.UNAVAILABLE)
    assert client.register("alice").unwrap_err() is BundleGenerationError.UNAVAILABLE
    assert not relay.mock_calls

    keys.generate.return_value = PlainKeyBundleGenerator(2).generate()
    unknown = RelayError(RelayErrorKind.TRANSPORT, outcome_unknown=True)
    relay.register_device.return_value = Err(unknown)
    assert client.register("alice").unwrap_err() == unknown
    relay.register_device.assert_called_once()
    assert client.receive().unwrap_err() is MessagingError.NOT_REGISTERED

    relay.register_device.return_value = Ok(
        DeviceRegistered(status="registered", device_id=uuid4())
    )
    client.register("alice").unwrap()
    assert client.register("bob").unwrap_err() is MessagingError.ALREADY_REGISTERED
    assert client.send("bad/name", b"x").unwrap_err() is MessagingError.INVALID_USER
    assert client.send("bob", b"").unwrap_err() is MessagingError.EMPTY_MESSAGE
    assert len(relay.mock_calls) == 2


def test_uncertain_operations_are_never_retried_or_logged_as_success() -> None:
    relay = create_autospec(RelayApi, instance=True)
    events = create_autospec(MessageLogger, instance=True)
    keys = PlainKeyBundleGenerator(1)
    encryption = create_autospec(PlainEncryption, instance=True)
    client = MessagingService(relay, keys, encryption, events)
    relay.register_device.return_value = Ok(
        DeviceRegistered(status="registered", device_id=uuid4())
    )
    client.register("alice").unwrap()
    unknown = RelayError(RelayErrorKind.INVALID_RESPONSE, outcome_unknown=True)
    relay.claim_bundle.return_value = Err(unknown)
    assert client.send("bob", b"x").unwrap_err() == unknown
    relay.claim_bundle.assert_called_once_with("bob")
    relay.enqueue_message.assert_not_called()

    bundle = keys.generate().unwrap()
    relay.claim_bundle.return_value = Ok(
        BundleResponse(
            user_id="bob",
            device_id=uuid4(),
            one_time_pre_key=None,
            **bundle.model_dump(exclude={"one_time_pre_keys"}),
        )
    )
    encryption.encrypt.return_value = Err(EncryptionError.UNAVAILABLE)
    assert client.send("bob", b"x").unwrap_err() is EncryptionError.UNAVAILABLE
    relay.enqueue_message.assert_not_called()
    encryption.encrypt.return_value = Ok(b"x")
    relay.enqueue_message.return_value = Err(unknown)
    assert client.send("bob", b"x").unwrap_err() == unknown
    relay.enqueue_message.assert_called_once()
    assert relay.claim_bundle.call_count == 2
    relay.drain_messages.return_value = Err(unknown)
    assert client.receive().unwrap_err() == unknown
    relay.drain_messages.assert_called_once()
    assert not events.mock_calls


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "localhost"])
def test_factory_uses_configured_batch_and_closes_pool(host: str) -> None:
    config = runtime(url=f"http://{host}:8000")
    with patch("nso_client.startup.messaging.open_relay_api") as open_api:
        pool = open_api.return_value
        relay = pool.__enter__.return_value
        relay.register_device.return_value = Ok(
            DeviceRegistered(status="registered", device_id=uuid4())
        )
        with open_messaging(config) as result:
            result.unwrap().register("alice").unwrap()
            open_api.assert_called_once_with(config.settings)
            request = relay.register_device.call_args.args[0]
            assert request.user_id == "alice"
            assert len(request.one_time_pre_keys) == config.settings.prekey_batch_size
            pool.__exit__.assert_not_called()
        pool.__exit__.assert_called_once()


def test_failed_decryption_does_not_log_partial_batch() -> None:
    relay = create_autospec(RelayApi, instance=True)
    events = create_autospec(MessageLogger, instance=True)
    encryption = create_autospec(PlainEncryption, instance=True)
    client = MessagingService(relay, PlainKeyBundleGenerator(1), encryption, events)
    device = uuid4()
    relay.register_device.return_value = Ok(DeviceRegistered(status="registered", device_id=device))
    client.register("bob").unwrap()
    batch = tuple(
        MessageEnvelope(
            message_id=uuid4(),
            sender_id="alice",
            recipient_id="bob",
            recipient_device_id=device,
            payload=payload,
        )
        for payload in (b"one", b"two")
    )
    relay.drain_messages.return_value = Ok(DrainResponse(messages=batch))
    encryption.decrypt.side_effect = [Ok(b"one"), Err(EncryptionError.INVALID_STATE)]
    assert client.receive().unwrap_err() is EncryptionError.INVALID_STATE
    relay.drain_messages.assert_called_once_with("bob", device)
    events.received.assert_not_called()
