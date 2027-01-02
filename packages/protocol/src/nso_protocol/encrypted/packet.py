"""Canonical client packet carried by the existing opaque envelope payload."""

import json
from typing import Annotated, Literal, Optional
from uuid import UUID

from nso_contracts.shared import Binary, PublicKey, WireModel
from option import Err, Ok, Result
from pydantic import Field, ValidationError

from nso_protocol.encrypted.device import Address
from nso_protocol.encryption import EncryptionError

Counter = Annotated[int, Field(strict=True, ge=0, lt=2**64)]
KeyId = Annotated[int, Field(strict=True, gt=0)]


class Setup(WireModel):
    identity: PublicKey
    signing: PublicKey
    ephemeral: PublicKey
    signed_id: KeyId
    one_time_id: Optional[KeyId]


class Header(WireModel):
    version: Literal[1]
    session_id: UUID
    sender_device_id: UUID
    dh: PublicKey
    previous: Counter
    number: Counter


class Initial(Header):
    kind: Literal["initial"]
    setup: Setup


class Established(Header):
    kind: Literal["established"]
    setup: None


class Packet(WireModel):
    header: Annotated[Initial | Established, Field(discriminator="kind")]
    ciphertext: Binary = Field(min_length=16, repr=False)
    tag: Binary = Field(min_length=32, max_length=32, repr=False)


def parse_packet(data: bytes) -> Result[Packet, EncryptionError]:
    """Require the exact wire encoding, including unique fields and canonical Base64."""
    try:
        packet = Packet.model_validate_json(data)
    except ValidationError:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    if packet.model_dump_json().encode() != data or len(packet.ciphertext) % 16:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    return Ok(packet)


def context(sender: Address, recipient: Address, message_id: UUID, header: Header) -> bytes:
    """Frame the public routing and session data separately from the ciphertext."""
    data = json.dumps(
        [
            "nso-v1",
            str(message_id),
            sender.user_id,
            str(sender.device_id),
            sender.identity.hex(),
            sender.signing.hex(),
            recipient.user_id,
            str(recipient.device_id),
            recipient.identity.hex(),
            recipient.signing.hex(),
            header.model_dump(mode="json"),
        ],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("ascii")
    return len(data).to_bytes(8) + data
