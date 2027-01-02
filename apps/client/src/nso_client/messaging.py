"""One synchronous client run. Plain mode caches addresses, never session keys."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Optional, Protocol
from uuid import UUID, uuid4

from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import DeviceRegistered, MessageQueued
from nso_contracts.shared import UserId, is_valid_user_id
from nso_logging import MessageLogger
from nso_protocol.encryption import EncryptionError, MessageEncryption
from nso_protocol.keys import BundleGenerationError, KeyBundleGenerator
from option import Err, Ok, Result

from nso_client.relay_api import RelayApi, RelayError


class MessagingError(StrEnum):
    WRONG_IDENTITY = "wrong_identity"
    RESTART_REQUIRED = "restart_required"
    SELF_SEND = "self_send"
    NOT_REGISTERED = "not_registered"
    ALREADY_REGISTERED = "already_registered"
    INVALID_USER = "invalid_user"
    EMPTY_MESSAGE = "empty_message"
    LOCAL_RELAY_REQUIRED = "local_relay_required"


@dataclass(frozen=True, slots=True)
class _Device:
    user_id: UserId
    device_id: UUID


@dataclass(frozen=True, slots=True)
class ReceivedMessage:
    """Sender identity is a claim in plain mode."""

    message_id: UUID
    sender_id: UserId
    payload: bytes = field(repr=False)


class ChatService(Protocol):
    """Public commands shared by the synthetic and encrypted modes."""

    def register(
        self, user_id: UserId
    ) -> Result[DeviceRegistered, MessagingError | BundleGenerationError | RelayError]: ...

    def send(
        self, peer: UserId, payload: bytes
    ) -> Result[MessageQueued, MessagingError | EncryptionError | RelayError]: ...

    def receive(
        self,
    ) -> Result[tuple[ReceivedMessage, ...], MessagingError | EncryptionError | RelayError]: ...


@dataclass(slots=True, repr=False, eq=False)
class MessagingService:
    _relay: RelayApi
    _keys: KeyBundleGenerator
    _encryption: MessageEncryption
    _events: MessageLogger
    _device: Optional[_Device] = field(default=None, init=False)
    _peers: dict[UserId, UUID] = field(default_factory=dict, init=False)

    def register(
        self, user_id: UserId
    ) -> Result[DeviceRegistered, MessagingError | BundleGenerationError | RelayError]:
        if self._device is not None:
            return Err(MessagingError.ALREADY_REGISTERED)
        if not is_valid_user_id(user_id):
            return Err(MessagingError.INVALID_USER)
        bundle = self._keys.generate()
        if bundle.is_err:
            return Err(bundle.unwrap_err())
        request = RegisterDevice(user_id=user_id, **bundle.unwrap().model_dump())
        response = self._relay.register_device(request)
        if response.is_err:
            return Err(response.unwrap_err())
        receipt = response.unwrap()
        self._device = _Device(user_id, receipt.device_id)
        return Ok(receipt)

    def _resolve(self, peer: UserId) -> Result[UUID, RelayError]:
        if peer not in self._peers:
            claim = self._relay.claim_bundle(peer)
            if claim.is_err:
                return Err(claim.unwrap_err())
            # A directory lookup still works after the final one-time key is consumed.
            self._peers[peer] = claim.unwrap().device_id
        return Ok(self._peers[peer])

    def send(
        self, peer: UserId, payload: bytes
    ) -> Result[MessageQueued, MessagingError | EncryptionError | RelayError]:
        if self._device is None:
            return Err(MessagingError.NOT_REGISTERED)
        if not is_valid_user_id(peer):
            return Err(MessagingError.INVALID_USER)
        if not payload:
            return Err(MessagingError.EMPTY_MESSAGE)
        address = self._resolve(peer)
        if address.is_err:
            return Err(address.unwrap_err())
        message_id = uuid4()
        encoded = self._encryption.encrypt(payload, context=message_id.bytes)
        if encoded.is_err:
            return Err(encoded.unwrap_err())
        envelope = MessageEnvelope(
            message_id=message_id,
            sender_id=self._device.user_id,
            recipient_id=peer,
            recipient_device_id=address.unwrap(),
            payload=encoded.unwrap(),
        )
        response = self._relay.enqueue_message(envelope)
        if response.is_err:
            return Err(response.unwrap_err())
        self._events.sent(message_id, payload)
        return Ok(response.unwrap())

    def receive(
        self,
    ) -> Result[tuple[ReceivedMessage, ...], MessagingError | EncryptionError | RelayError]:
        """Drain once. A successful remote drain cannot be undone on a local failure."""
        if self._device is None:
            return Err(MessagingError.NOT_REGISTERED)
        response = self._relay.drain_messages(self._device.user_id, self._device.device_id)
        if response.is_err:
            return Err(response.unwrap_err())
        batch = []
        for envelope in response.unwrap().messages:
            decoded = self._encryption.decrypt(envelope.payload, context=envelope.message_id.bytes)
            if decoded.is_err:
                return Err(decoded.unwrap_err())
            batch.append(ReceivedMessage(envelope.message_id, envelope.sender_id, decoded.unwrap()))
        for message in batch:
            self._events.received(message.message_id, message.payload)
        return Ok(tuple(batch))
