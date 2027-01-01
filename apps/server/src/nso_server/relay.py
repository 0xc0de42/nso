"""Stateless relay stubs. The fixture bytes have no cryptographic meaning."""

from base64 import b64encode
from uuid import UUID

from nso_contracts.responses import (
    BundleResponse,
    DeviceRegistered,
    DrainResponse,
    MessageQueued,
    PublicPreKey,
    SignedPreKey,
)

_STUB_DEVICE_ID = UUID(int=1)
_STUB_MESSAGE_ID = UUID(int=2)


def health() -> dict[str, str]:
    return {"status": "ok"}


def register_device() -> DeviceRegistered:
    return DeviceRegistered(status="registered", device_id=_STUB_DEVICE_ID)


def claim_bundle(user_id: str) -> BundleResponse:
    return BundleResponse(
        user_id=user_id,
        device_id=_STUB_DEVICE_ID,
        identity_key=b64encode(b"I" * 32),
        signing_key=b64encode(b"S" * 32),
        signed_pre_key=SignedPreKey(
            key_id=1, public_key=b64encode(b"P" * 32), signature=b64encode(b"X" * 64)
        ),
        one_time_pre_key=PublicPreKey(key_id=2, public_key=b64encode(b"O" * 32)),
    )


def enqueue_message() -> MessageQueued:
    return MessageQueued(status="queued", message_id=_STUB_MESSAGE_ID)


def drain_messages(user_id: str) -> DrainResponse:
    return DrainResponse(messages=())
