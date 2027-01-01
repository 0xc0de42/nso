"""Client-side message protection for one peer session."""

from enum import StrEnum
from typing import Protocol

from option import Result


class EncryptionMode(StrEnum):
    PLAIN = "PLAIN"
    ENCRYPTED = "ENCRYPTED"


class ProtectionError(StrEnum):
    UNAVAILABLE = "unavailable"
    INVALID_STATE = "invalid_state"
    AUTHENTICATION_FAILED = "authentication_failed"


class MessageProtection(Protocol):
    """Bind messages to public context. Advance session state only on success."""

    def seal(self, plaintext: bytes, *, context: bytes) -> Result[bytes, ProtectionError]:
        """Protect a message for the peer."""
        ...

    def open(self, ciphertext: bytes, *, context: bytes) -> Result[bytes, ProtectionError]:
        """Return plaintext only after verifying the message and its context."""
        ...
