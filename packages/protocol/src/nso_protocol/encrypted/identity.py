"""Generate the two private halves of a local device identity."""

from dataclasses import dataclass

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat


@dataclass(frozen=True, slots=True, repr=False)
class IdentityFiles:
    """Unencrypted PKCS#8 PEM, exclusively for owner-only storage on this client."""

    agreement: bytes
    signing: bytes


def generate_identity() -> IdentityFiles:
    agreement = X25519PrivateKey.generate()
    signing = Ed25519PrivateKey.generate()
    return IdentityFiles(
        agreement.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()),
        signing.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()),
    )
