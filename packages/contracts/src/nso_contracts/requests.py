"""JSON request bodies for registration and message enqueueing."""

from typing import Annotated, Final

from pydantic import Field, field_validator

from nso_contracts.shared import MessageEnvelope, PublicBundle, PublicKeyMaterial, PublicPreKey

__all__ = [
    "DEFAULT_RESPONSE_BYTES",
    "MessageEnvelope",
    "PublicKeyBundle",
    "RegisterDevice",
    "ResponseLimit",
]

DEFAULT_RESPONSE_BYTES: Final = 8 * 1024 * 1024
ResponseLimit = Annotated[int, Field(strict=True, ge=1024)]


class PublicKeyBundle(PublicKeyMaterial):
    """Publishable device keys before registration associates them with a user."""

    one_time_pre_keys: tuple[PublicPreKey, ...] = Field(min_length=1)

    @field_validator("one_time_pre_keys")
    @classmethod
    def unique_ids(cls, keys: tuple[PublicPreKey, ...]) -> tuple[PublicPreKey, ...]:
        if len({key.key_id for key in keys}) != len(keys):
            raise ValueError("Duplicate one-time pre-key ID")
        return keys


class RegisterDevice(PublicKeyBundle, PublicBundle):
    """The response budget belongs to the device and stays out of public bundle claims."""

    max_response_bytes: ResponseLimit = DEFAULT_RESPONSE_BYTES
