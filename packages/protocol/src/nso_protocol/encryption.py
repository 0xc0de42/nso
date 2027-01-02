"""Client-side message encryption for one peer session."""

from enum import StrEnum
from typing import Protocol

from option import Result


class EncryptionMode(StrEnum):
    PLAIN = "PLAIN"
    ENCRYPTED = "ENCRYPTED"


class EncryptionError(StrEnum):
    UNAVAILABLE = "unavailable"
    INVALID_IDENTITY = "invalid_identity"
    INVALID_STATE = "invalid_state"
    AUTHENTICATION_FAILED = "authentication_failed"


class MessageEncryption(Protocol):
    """Encrypted sessions bind public context and advance state only on success."""

    def encrypt(self, plaintext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        """Prepare bytes for the peer. PLAIN passes synthetic bytes through."""
        ...

    def decrypt(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        """ENCRYPTED must verify message and context. PLAIN authenticates neither."""
        ...
