"""Public relay responses. Binary fields use standard Base64 in JSON."""

from typing import Literal, Optional
from uuid import UUID

from nso_contracts.shared import (
    MessageEnvelope,
    PublicBundle,
    PublicPreKey,
    SignedPreKey,
    WireModel,
)

__all__ = [
    "BundleResponse",
    "DeviceRegistered",
    "DrainResponse",
    "MessageEnvelope",
    "MessageQueued",
    "PublicPreKey",
    "SignedPreKey",
    "WireModel",
]


class DeviceRegistered(WireModel):
    status: Literal["registered"]
    device_id: UUID


class BundleResponse(PublicBundle):
    device_id: UUID
    one_time_pre_key: Optional[PublicPreKey]


class MessageQueued(WireModel):
    status: Literal["queued"]
    message_id: UUID


class DrainResponse(WireModel):
    messages: tuple[MessageEnvelope, ...]
