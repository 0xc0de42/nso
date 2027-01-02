"""Ordered Double Ratchet. Every transition returns a candidate immutable snapshot."""

from dataclasses import dataclass, replace
from typing import Optional

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from option import Err, Ok, Result

from nso_protocol.encrypted.primitives import MessageKeys, advance, derive, exchange
from nso_protocol.encryption import EncryptionError


def _root_step(
    root: bytes, private: X25519PrivateKey, public: bytes
) -> Result[tuple[bytes, bytes], EncryptionError]:
    shared = exchange(private, public)
    if shared.is_err:
        return Err(shared.unwrap_err())
    step = derive(shared.unwrap(), root, b"root", 64)
    return Ok((step[:32], step[32:]))


@dataclass(frozen=True, slots=True, repr=False)
class Ratchet:
    root: bytes
    local: X25519PrivateKey
    remote: bytes
    sending: bytes
    receiving: Optional[bytes]
    sent: int = 0
    received: int = 0
    previous_sent: int = 0
    previous_received: int = 0

    @classmethod
    def initiate(cls, secret: bytes, signed: bytes) -> Result["Ratchet", EncryptionError]:
        local = X25519PrivateKey.generate()
        step = _root_step(secret, local, signed)
        if step.is_err:
            return Err(step.unwrap_err())
        root, sending = step.unwrap()
        return Ok(cls(root, local, signed, sending, None))

    @classmethod
    def turn(
        cls, root: bytes, local: X25519PrivateKey, remote: bytes, sent: int, received: int
    ) -> Result["Ratchet", EncryptionError]:
        """Receive using the old local pair, then prepare a fresh pair for our reply."""
        incoming = _root_step(root, local, remote)
        if incoming.is_err:
            return Err(incoming.unwrap_err())
        intermediate, receiving = incoming.unwrap()
        fresh = X25519PrivateKey.generate()
        outgoing = _root_step(intermediate, fresh, remote)
        if outgoing.is_err:
            return Err(outgoing.unwrap_err())
        new_root, sending = outgoing.unwrap()
        return Ok(
            cls(
                new_root,
                fresh,
                remote,
                sending,
                receiving,
                previous_sent=sent,
                previous_received=received,
            )
        )

    def next_send(self) -> tuple["Ratchet", MessageKeys]:
        chain, keys = advance(self.sending)
        return replace(self, sending=chain, sent=self.sent + 1), keys

    def next_receive(
        self, number: int, previous: int
    ) -> Result[tuple["Ratchet", MessageKeys], EncryptionError]:
        if self.receiving is None or number != self.received or previous != self.previous_received:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        chain, keys = advance(self.receiving)
        return Ok((replace(self, receiving=chain, received=number + 1), keys))
