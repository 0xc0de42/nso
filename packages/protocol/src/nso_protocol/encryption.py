"""Client-side message encryption for one peer session."""

from enum import StrEnum


class EncryptionMode(StrEnum):
    ENCRYPTED = "ENCRYPTED"


class EncryptionError(StrEnum):
    INVALID_IDENTITY = "invalid_identity"
    INVALID_STATE = "invalid_state"
    AUTHENTICATION_FAILED = "authentication_failed"
