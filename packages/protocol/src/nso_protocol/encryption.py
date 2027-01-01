"""Client-side message encryption for one peer session."""

from enum import StrEnum
from typing import Protocol

from option import Result


class EncryptionMode(StrEnum):
    PLAIN = "PLAIN"
    ENCRYPTED = "ENCRYPTED"


class EncryptionError(StrEnum):
    UNAVAILABLE = "unavailable"
    INVALID_STATE = "invalid_state"
    AUTHENTICATION_FAILED = "authentication_failed"


class MessageEncryption(Protocol):
    """Bind messages to public context. Advance session state only on success."""

    def encrypt(self, plaintext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        """Encrypt a message for the peer."""
        ...

    def decrypt(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, EncryptionError]:
        """Return plaintext only after verifying the message and its context."""
        ...
