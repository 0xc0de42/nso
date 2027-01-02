"""Prepare and authenticate envelopes without mutating the caller's device or sessions."""

from dataclasses import dataclass, replace
from typing import Optional
from uuid import UUID, uuid4

from nso_contracts.requests import MessageEnvelope
from nso_contracts.responses import BundleResponse
from option import Err, Ok, Result

from nso_protocol.encrypted import agreement
from nso_protocol.encrypted.device import Address, DeviceKeys
from nso_protocol.encrypted.packet import (
    Established,
    Header,
    Initial,
    Packet,
    Setup,
    context,
    parse_packet,
)
from nso_protocol.encrypted.ratchet import Ratchet
from nso_protocol.encryption import EncryptionError


@dataclass(frozen=True, slots=True, repr=False)
class Session:
    session_id: UUID
    local: Address
    peer: Address
    ratchet: Ratchet
    # Only the initial chain carries setup. Keep accepting it until the peer turns.
    outbound_setup: Optional[Setup]
    inbound_setup: Optional[Setup]


@dataclass(frozen=True, slots=True, repr=False)
class Sealed:
    session: Session
    envelope: MessageEnvelope


@dataclass(frozen=True, slots=True, repr=False)
class Opened:
    session: Session
    keys: DeviceKeys
    plaintext: bytes


def initiate(
    keys: DeviceKeys, local: Address, bundle: BundleResponse
) -> Result[Session, EncryptionError]:
    agreement_result = agreement.start(keys, bundle)
    if agreement_result.is_err:
        return Err(agreement_result.unwrap_err())
    setup, secret = agreement_result.unwrap()
    initial = Ratchet.initiate(secret, bundle.signed_pre_key.public_key)
    if initial.is_err:
        return Err(initial.unwrap_err())
    peer = Address(bundle.user_id, bundle.device_id, bundle.identity_key, bundle.signing_key)
    return Ok(Session(uuid4(), local, peer, initial.unwrap(), setup, None))


def seal(session: Session, plaintext: bytes) -> Sealed:
    """Only commit this proposed session after checking the enqueue receipt."""
    state = session.ratchet
    fields = Header(
        version=1,
        session_id=session.session_id,
        sender_device_id=session.local.device_id,
        dh=state.local.public_key().public_bytes_raw(),
        previous=state.previous_sent,
        number=state.sent,
    ).model_dump()
    header: Initial | Established
    if session.outbound_setup is not None:
        header = Initial(**fields, kind="initial", setup=session.outbound_setup)
    else:
        header = Established(**fields, kind="established", setup=None)
    message_id = uuid4()
    advanced, message_keys = state.next_send()
    aad = context(session.local, session.peer, message_id, header)
    ciphertext, tag = message_keys.encrypt(plaintext, aad)
    packet = Packet(header=header, ciphertext=ciphertext, tag=tag)
    envelope = MessageEnvelope(
        message_id=message_id,
        sender_id=session.local.user_id,
        recipient_id=session.peer.user_id,
        recipient_device_id=session.peer.device_id,
        payload=packet.model_dump_json().encode(),
    )
    return Sealed(replace(session, ratchet=advanced), envelope)


def _respond(
    keys: DeviceKeys, local: Address, sender: str, header: Initial
) -> Result[Session, EncryptionError]:
    setup = header.setup
    secret = agreement.accept(keys, setup)
    if secret.is_err:
        return Err(secret.unwrap_err())
    initial = Ratchet.turn(secret.unwrap(), keys.signed, header.dh, 0, 0)
    if initial.is_err:
        return Err(initial.unwrap_err())
    peer = Address(sender, header.sender_device_id, setup.identity, setup.signing)
    return Ok(Session(header.session_id, local, peer, initial.unwrap(), None, setup))


def _continue(session: Session, header: Initial | Established) -> Result[Session, EncryptionError]:
    if header.session_id != session.session_id or header.sender_device_id != session.peer.device_id:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    state = session.ratchet
    if header.dh == state.remote:
        if header.setup != session.inbound_setup:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        return Ok(session)

    if header.setup is not None or header.number != 0 or header.previous != state.received:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    turned = Ratchet.turn(state.root, state.local, header.dh, state.sent, state.received)
    if turned.is_err:
        return Err(turned.unwrap_err())
    return Ok(replace(session, ratchet=turned.unwrap(), outbound_setup=None, inbound_setup=None))


def open_envelope(
    keys: DeviceKeys, local: Address, prior: Optional[Session], envelope: MessageEnvelope
) -> Result[Opened, EncryptionError]:
    if (
        envelope.recipient_id != local.user_id
        or envelope.recipient_device_id != local.device_id
        or envelope.sender_id == local.user_id
    ):
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    parsed = parse_packet(envelope.payload)
    if parsed.is_err:
        return Err(parsed.unwrap_err())
    packet = parsed.unwrap()
    header = packet.header
    retire = None
    if prior is None:
        if not isinstance(header, Initial) or header.number or header.previous:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        candidate = _respond(keys, local, envelope.sender_id, header)
        retire = header.setup.one_time_id
    else:
        if prior.local != local or prior.peer.user_id != envelope.sender_id:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        candidate = _continue(prior, header)
    if candidate.is_err:
        return Err(candidate.unwrap_err())

    session = candidate.unwrap()
    step = session.ratchet.next_receive(header.number, header.previous)
    if step.is_err:
        return Err(step.unwrap_err())
    advanced, message_keys = step.unwrap()
    aad = context(session.peer, local, envelope.message_id, header)
    decoded = message_keys.decrypt(packet.ciphertext, aad, packet.tag)
    if decoded.is_err or not decoded.unwrap():
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    if retire is not None:
        keys = keys.retire(retire)
    return Ok(Opened(replace(session, ratchet=advanced), keys, decoded.unwrap()))
