"""Public wire contracts; no private keys or plaintext cross this boundary."""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

UserId = Annotated[str, Field(pattern=r"^[A-Za-z0-9+_.-]{1,64}$")]
PublicKey = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Signature = Annotated[str, Field(pattern=r"^[0-9a-f]{128}$")]
KeyId = Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]
Counter = Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
# One UTF-8 message is at most 4096 bytes plus one AES padding block.
Ciphertext = Annotated[str, Field(pattern=r"^(?:[0-9a-f]{32})+$", max_length=8224)]
Tag = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class WireModel(BaseModel):
    """Immutable validated boundary data."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Identity(WireModel):
    agreement: PublicKey
    signing: PublicKey


class PreKey(WireModel):
    id: KeyId
    public: PublicKey


class SignedPreKey(PreKey):
    signature: Signature


class Registration(WireModel):
    user: UserId
    identity: Identity
    signed_prekey: SignedPreKey
    one_time_prekeys: Annotated[tuple[PreKey, ...], Field(max_length=1000)]

    @model_validator(mode="after")
    def unique_prekeys(self) -> Self:
        ids = {key.id for key in self.one_time_prekeys}
        values = {key.public for key in self.one_time_prekeys}
        if len(ids) != len(self.one_time_prekeys) or len(values) != len(ids):
            raise ValueError("one-time prekeys must be unique")
        return self


class PreKeyBundle(WireModel):
    identity: Identity
    signed_prekey: SignedPreKey
    one_time_prekey: PreKey | None = None


class SessionSetup(WireModel):
    initiator_identity: Identity
    ephemeral: PublicKey
    signed_prekey_id: KeyId
    one_time_prekey_id: KeyId | None = None


class RatchetHeader(WireModel):
    public: PublicKey
    previous_count: Counter
    number: Counter


class MessageContext(WireModel):
    sender: UserId
    recipient: UserId
    ratchet: RatchetHeader
    setup: SessionSetup | None = None


class Envelope(WireModel):
    context: MessageContext
    ciphertext: Ciphertext
    tag: Tag
