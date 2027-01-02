"""Private device material and the only public projection registered with the relay."""

from dataclasses import dataclass, replace
from uuid import UUID

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from nso_contracts.requests import PublicKeyBundle
from nso_contracts.shared import PublicPreKey, SignedPreKey, UserId
from option import Err, Ok, Result

from nso_protocol.encrypted.identity import IdentityFiles
from nso_protocol.encryption import EncryptionError

SIGNED_ID = 1


@dataclass(frozen=True, slots=True)
class Address:
    user_id: UserId
    device_id: UUID
    identity: bytes
    signing: bytes


@dataclass(frozen=True, slots=True, repr=False)
class DeviceKeys:
    identity: X25519PrivateKey
    signing: Ed25519PrivateKey
    signed: X25519PrivateKey
    one_time: tuple[tuple[int, X25519PrivateKey], ...]

    def address(self, user_id: UserId, device_id: UUID) -> Address:
        return Address(
            user_id,
            device_id,
            self.identity.public_key().public_bytes_raw(),
            self.signing.public_key().public_bytes_raw(),
        )

    def public_bundle(self) -> PublicKeyBundle:
        signed = self.signed.public_key().public_bytes_raw()
        return PublicKeyBundle(
            identity_key=self.identity.public_key().public_bytes_raw(),
            signing_key=self.signing.public_key().public_bytes_raw(),
            signed_pre_key=SignedPreKey(
                key_id=SIGNED_ID, public_key=signed, signature=self.signing.sign(signed)
            ),
            one_time_pre_keys=tuple(
                PublicPreKey(key_id=i, public_key=key.public_key().public_bytes_raw())
                for i, key in self.one_time
            ),
        )

    def retire(self, key_id: int) -> "DeviceKeys":
        return replace(self, one_time=tuple(item for item in self.one_time if item[0] != key_id))


def create_device(files: IdentityFiles, batch_size: int) -> Result[DeviceKeys, EncryptionError]:
    """Validate client-local PEM input. Generate unrelated registration keys per run."""
    if type(batch_size) is not int or batch_size <= 0:
        return Err(EncryptionError.INVALID_STATE)
    try:
        identity = load_pem_private_key(files.agreement, password=None)
        signing = load_pem_private_key(files.signing, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        return Err(EncryptionError.INVALID_IDENTITY)
    if not isinstance(identity, X25519PrivateKey) or not isinstance(signing, Ed25519PrivateKey):
        return Err(EncryptionError.INVALID_IDENTITY)
    batch = tuple((i, X25519PrivateKey.generate()) for i in range(2, batch_size + 2))
    return Ok(DeviceKeys(identity, signing, X25519PrivateKey.generate(), batch))
