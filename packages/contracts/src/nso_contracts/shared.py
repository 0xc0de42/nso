"""Public values shared by requests and responses."""

from base64 import b64decode, b64encode
from string import ascii_letters, digits
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    PlainSerializer,
    StrictBytes,
)

_USER_ID_CHARS = frozenset(ascii_letters + digits + "_-")


class WireModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


def is_valid_user_id(value: str) -> bool:
    """Accept a case-sensitive identifier that fits in one URL path segment."""
    return bool(value) and all(char in _USER_ID_CHARS for char in value)


def _validate_user_id(value: str) -> str:
    if not is_valid_user_id(value):
        raise ValueError("Invalid user ID")
    return value


def _encode(value: bytes) -> str:
    return b64encode(value).decode("ascii")


def _decode(value: object) -> object:
    """Accept raw bytes in Python and canonical standard Base64 strings on the wire."""
    if not isinstance(value, str):
        return value
    decoded = b64decode(value, validate=True)
    if _encode(decoded) != value:
        raise ValueError("Noncanonical Base64")
    return decoded


UserId = Annotated[str, AfterValidator(_validate_user_id)]
Binary = Annotated[
    StrictBytes,
    BeforeValidator(_decode),
    PlainSerializer(_encode, when_used="json"),
]
PublicKey = Annotated[Binary, Field(min_length=32, max_length=32)]


class PublicPreKey(WireModel):
    key_id: Annotated[int, Field(strict=True, gt=0)]
    public_key: PublicKey


class SignedPreKey(PublicPreKey):
    signature: Annotated[Binary, Field(min_length=64, max_length=64)]


class PublicKeyMaterial(WireModel):
    identity_key: PublicKey
    signing_key: PublicKey
    signed_pre_key: SignedPreKey


class PublicBundle(PublicKeyMaterial):
    user_id: UserId


class MessageEnvelope(WireModel):
    """The sender supplies the same addressed envelope the recipient drains."""

    message_id: UUID
    sender_id: UserId
    recipient_id: UserId
    recipient_device_id: UUID
    payload: Binary = Field(min_length=1, repr=False)
