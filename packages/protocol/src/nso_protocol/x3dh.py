"""Extended Triple Diffie-Hellman session establishment."""

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from nso_contracts.models import PreKeyBundle, SessionSetup
from nso_protocol.crypto import ProtocolError, dh, master_key, public_hex
from nso_protocol.keys import SIGNED_PREKEY_ID, DeviceKeys


def initiate(keys: DeviceKeys, bundle: PreKeyBundle) -> tuple[bytes, SessionSetup]:
    """Verify the peer's signed prekey before deriving the initial shared secret."""
    signed = bundle.signed_prekey
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(bundle.identity.signing)).verify(
            bytes.fromhex(signed.signature), bytes.fromhex(signed.public)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ProtocolError("invalid signed prekey signature") from exc

    ephemeral = X25519PrivateKey.generate()
    material = (
        dh(keys.agreement, signed.public)
        + dh(ephemeral, bundle.identity.agreement)
        + dh(ephemeral, signed.public)
    )
    opk = bundle.one_time_prekey
    if opk is not None:
        material += dh(ephemeral, opk.public)

    setup = SessionSetup(
        initiator_identity=keys.identity,
        ephemeral=public_hex(ephemeral),
        signed_prekey_id=signed.id,
        one_time_prekey_id=opk.id if opk is not None else None,
    )
    return master_key(material), setup


def respond(keys: DeviceKeys, setup: SessionSetup) -> bytes:
    """Derive the matching secret; OPK consumption follows authentication."""
    if setup.signed_prekey_id != SIGNED_PREKEY_ID:
        raise ProtocolError("unknown signed prekey")
    material = (
        dh(keys.signed_prekey, setup.initiator_identity.agreement)
        + dh(keys.agreement, setup.ephemeral)
        + dh(keys.signed_prekey, setup.ephemeral)
    )
    if setup.one_time_prekey_id is not None:
        opk = keys.one_time_prekeys.get(setup.one_time_prekey_id)
        if opk is None:
            raise ProtocolError("unknown or already consumed one-time prekey")
        material += dh(opk, setup.ephemeral)
    return master_key(material)
