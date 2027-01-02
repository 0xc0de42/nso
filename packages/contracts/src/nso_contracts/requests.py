"""JSON request bodies for registration and message enqueueing."""

from pydantic import Field, field_validator

from nso_contracts.shared import MessageEnvelope, PublicBundle, PublicKeyMaterial, PublicPreKey

__all__ = ["MessageEnvelope", "PublicKeyBundle", "RegisterDevice"]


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
    """A user and the full batch of public keys for their device."""
