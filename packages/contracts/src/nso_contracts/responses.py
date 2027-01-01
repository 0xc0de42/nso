"""Public relay responses. Binary fields use standard Base64 in JSON."""

from typing import Literal, Optional
from uuid import UUID

from pydantic import Base64Bytes, BaseModel, ConfigDict


class WireModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DeviceRegistered(WireModel):
    status: Literal["registered"]
    device_id: UUID


class PublicPreKey(WireModel):
    key_id: int
    public_key: Base64Bytes


class SignedPreKey(PublicPreKey):
    signature: Base64Bytes


class BundleResponse(WireModel):
    user_id: str
    device_id: UUID
    identity_key: Base64Bytes
    signing_key: Base64Bytes
    signed_pre_key: SignedPreKey
    one_time_pre_key: Optional[PublicPreKey]


class MessageQueued(WireModel):
    status: Literal["queued"]
    message_id: UUID


class MessageEnvelope(WireModel):
    message_id: UUID
    sender_id: str
    recipient_id: str
    ciphertext: Base64Bytes


class DrainResponse(WireModel):
    messages: tuple[MessageEnvelope, ...]
