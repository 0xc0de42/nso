from nso_protocol.protection import MessageProtection, ProtectionError
from option import Err, Result


class Unavailable:
    def seal(self, plaintext: bytes, *, context: bytes) -> Result[bytes, ProtectionError]:
        return Err(ProtectionError.UNAVAILABLE)

    def open(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, ProtectionError]:
        return Err(ProtectionError.UNAVAILABLE)


def test_unavailable_protection_is_explicit() -> None:
    protection: MessageProtection = Unavailable()
    assert protection.seal(b"fixture", context=b"id").unwrap_err() is ProtectionError.UNAVAILABLE
    assert protection.open(b"fixture", context=b"id").unwrap_err() is ProtectionError.UNAVAILABLE
