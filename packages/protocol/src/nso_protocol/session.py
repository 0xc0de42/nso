"""End-to-end authenticated envelopes around client-only session state."""

import json
from dataclasses import dataclass, field, replace

from nso_contracts.models import Envelope, Identity, MessageContext, SessionSetup
from nso_protocol.crypto import ProtocolError, seal, unseal
from nso_protocol.ratchet import Ratchet


@dataclass(frozen=True, slots=True)
class Session:
    ratchet: Ratchet = field(repr=False)
    initiator: Identity
    responder: Identity

    def _aad(self, context: MessageContext) -> bytes:
        # Deterministic encoding of both identities and every public header field.
        payload = {
            "initiator": self.initiator.model_dump(mode="json"),
            "responder": self.responder.model_dump(mode="json"),
            "context": context.model_dump(mode="json"),
        }
        return b"nso/envelope/v1\x00" + json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")

    def encrypt(
        self, sender: str, recipient: str, text: str, setup: SessionSetup | None = None
    ) -> tuple["Session", Envelope]:
        ratchet, header, key = self.ratchet.send()
        context = MessageContext(sender=sender, recipient=recipient, ratchet=header, setup=setup)
        ciphertext, tag = seal(key, text.encode("utf-8"), self._aad(context))
        return replace(self, ratchet=ratchet), Envelope(
            context=context, ciphertext=ciphertext, tag=tag
        )

    def decrypt(self, envelope: Envelope) -> tuple["Session", str]:
        ratchet, key = self.ratchet.receive(envelope.context.ratchet)
        plaintext = unseal(key, envelope.ciphertext, envelope.tag, self._aad(envelope.context))
        try:
            text = plaintext.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProtocolError("invalid message encoding") from exc
        return replace(self, ratchet=ratchet), text
