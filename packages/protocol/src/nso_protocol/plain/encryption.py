"""Byte-preserving local test mode without confidentiality or authentication."""

from option import Ok, Result

from nso_protocol.encryption import EncryptionError


class PlainEncryption:
    """Ignore context in both directions. Only use with synthetic messages."""

    __slots__ = ()

    def encrypt(self, plaintext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        return Ok(plaintext)

    def decrypt(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        return Ok(ciphertext)
