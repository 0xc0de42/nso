"""Application errors, received messages and the CLI service boundary."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from nso_contracts.responses import DeviceRegistered, MessageQueued
from nso_contracts.shared import UserId
from nso_protocol.encryption import EncryptionError
from option import Result

from nso_client.relay_api import RelayError


class MessagingError(StrEnum):
    WRONG_IDENTITY = "wrong_identity"
    RESTART_REQUIRED = "restart_required"
    SELF_SEND = "self_send"
    NOT_REGISTERED = "not_registered"
    ALREADY_REGISTERED = "already_registered"
    INVALID_USER = "invalid_user"
    EMPTY_MESSAGE = "empty_message"


@dataclass(frozen=True, slots=True)
class ReceivedMessage:
    message_id: UUID
    sender_id: UserId
    payload: bytes = field(repr=False)


class ChatService(Protocol):
    """Public operations available to the interactive prompt."""

    def register(
        self, user_id: UserId
    ) -> Result[DeviceRegistered, MessagingError | RelayError]: ...

    def send(
        self, peer: UserId, payload: bytes
    ) -> Result[MessageQueued, MessagingError | EncryptionError | RelayError]: ...

    def receive(
        self,
    ) -> Result[tuple[ReceivedMessage, ...], MessagingError | EncryptionError | RelayError]: ...
