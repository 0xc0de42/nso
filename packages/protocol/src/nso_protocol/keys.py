"""Client-owned identity and prekey material."""

from dataclasses import dataclass, field

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from nso_contracts.models import Identity, PreKey, Registration, SignedPreKey
from nso_protocol.crypto import ProtocolError, public_hex

SIGNED_PREKEY_ID = 1
DEFAULT_PREKEY_COUNT = 100


@dataclass(slots=True)
class DeviceKeys:
    """Private device keys held only by a client process."""

    agreement: X25519PrivateKey = field(repr=False)
    signing: Ed25519PrivateKey = field(repr=False)
    signed_prekey: X25519PrivateKey = field(repr=False)
    one_time_prekeys: dict[int, X25519PrivateKey] = field(repr=False)

    @classmethod
    def generate(cls, count: int = DEFAULT_PREKEY_COUNT) -> "DeviceKeys":
        if not 0 <= count <= 1000:
            raise ProtocolError("prekey count must be between 0 and 1000")
        return cls(
            agreement=X25519PrivateKey.generate(),
            signing=Ed25519PrivateKey.generate(),
            signed_prekey=X25519PrivateKey.generate(),
            one_time_prekeys={n: X25519PrivateKey.generate() for n in range(1, count + 1)},
        )

    @property
    def identity(self) -> Identity:
        return Identity(
            agreement=public_hex(self.agreement),
            signing=self.signing.public_key().public_bytes_raw().hex(),
        )

    def registration(self, user: str) -> Registration:
        signed_public = public_hex(self.signed_prekey)
        signature = self.signing.sign(bytes.fromhex(signed_public)).hex()
        return Registration(
            user=user,
            identity=self.identity,
            signed_prekey=SignedPreKey(
                id=SIGNED_PREKEY_ID, public=signed_public, signature=signature
            ),
            one_time_prekeys=tuple(
                PreKey(id=key_id, public=public_hex(key))
                for key_id, key in self.one_time_prekeys.items()
            ),
        )
