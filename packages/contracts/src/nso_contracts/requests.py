"""JSON request bodies for registration and message enqueueing."""

from pydantic import Field, field_validator

from nso_contracts.shared import MessageEnvelope, PublicBundle, PublicPreKey

__all__ = ["MessageEnvelope", "RegisterDevice"]


class RegisterDevice(PublicBundle):
    one_time_pre_keys: tuple[PublicPreKey, ...] = Field(min_length=1)

    @field_validator("one_time_pre_keys")
    @classmethod
    def unique_ids(cls, keys: tuple[PublicPreKey, ...]) -> tuple[PublicPreKey, ...]:
        if len({key.key_id for key in keys}) != len(keys):
            raise ValueError("Duplicate one-time pre-key ID")
        return keys
