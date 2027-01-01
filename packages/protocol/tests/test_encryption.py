from nso_protocol.encryption import EncryptionError, MessageEncryption
from option import Err, Result


class Unavailable:
    def encrypt(self, plaintext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        return Err(EncryptionError.UNAVAILABLE)

    def decrypt(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        return Err(EncryptionError.UNAVAILABLE)


def test_unavailable_encryption_is_explicit() -> None:
    encryption: MessageEncryption = Unavailable()
    assert encryption.encrypt(b"fixture", context=b"id").unwrap_err() is EncryptionError.UNAVAILABLE
    assert encryption.decrypt(b"fixture", context=b"id").unwrap_err() is EncryptionError.UNAVAILABLE
