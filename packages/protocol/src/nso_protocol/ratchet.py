"""In-order Double Ratchet state transitions; no skipped-key cache."""

from dataclasses import dataclass, field, replace

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from nso_contracts.models import RatchetHeader
from nso_protocol.crypto import MessageKey, ProtocolError, chain_step, dh, public_hex, root_step


@dataclass(frozen=True, slots=True)
class Ratchet:
    """An immutable candidate state; callers commit only authenticated transitions."""

    root: bytes = field(repr=False)
    local: X25519PrivateKey = field(repr=False)
    remote: str | None
    send_chain: bytes | None = field(default=None, repr=False)
    receive_chain: bytes | None = field(default=None, repr=False)
    sent: int = 0
    received: int = 0
    previous_sent: int = 0
    dh_steps: int = 0

    @classmethod
    def initiator(cls, shared: bytes, peer_signed_prekey: str) -> "Ratchet":
        local = X25519PrivateKey.generate()
        root, sending = root_step(shared, dh(local, peer_signed_prekey))
        return cls(root, local, peer_signed_prekey, send_chain=sending)

    @classmethod
    def responder(cls, shared: bytes, local_signed_prekey: X25519PrivateKey) -> "Ratchet":
        return cls(shared, local_signed_prekey, None)

    def send(self) -> tuple["Ratchet", RatchetHeader, MessageKey]:
        if self.send_chain is None:
            raise ProtocolError("sending chain is not initialized")
        next_chain, key = chain_step(self.send_chain)
        header = RatchetHeader(
            public=public_hex(self.local),
            previous_count=self.previous_sent,
            number=self.sent,
        )
        return replace(self, send_chain=next_chain, sent=self.sent + 1), header, key

    def receive(self, header: RatchetHeader) -> tuple["Ratchet", MessageKey]:
        candidate = self
        if header.public != self.remote:
            # In-order delivery means there must be no unprocessed earlier messages.
            if header.previous_count != self.received or header.number != 0:
                raise ProtocolError("unexpected ratchet transition")
            root, receiving = root_step(self.root, dh(self.local, header.public))
            local = X25519PrivateKey.generate()
            root, sending = root_step(root, dh(local, header.public))
            candidate = Ratchet(
                root=root,
                local=local,
                remote=header.public,
                send_chain=sending,
                receive_chain=receiving,
                previous_sent=self.sent,
                dh_steps=self.dh_steps + 1,
            )
        if header.number != candidate.received or candidate.receive_chain is None:
            raise ProtocolError("unexpected message number")
        next_chain, key = chain_step(candidate.receive_chain)
        return replace(candidate, receive_chain=next_chain, received=candidate.received + 1), key
