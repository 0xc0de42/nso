"""Storage boundary for validated relay operations."""

from typing import Protocol

from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse, MessageQueued
from nso_contracts.shared import UserId
from option import Result


class RelayRepository(Protocol):
    """Each operation is atomic across callers. Rejected requests leave state intact."""

    def register_device(self, request: RegisterDevice) -> Result[DeviceRegistered, ErrorCode]:
        """Assign one device and empty mailbox per user. Reject duplicate registrations."""
        ...

    def claim_bundle(self, user_id: UserId) -> Result[BundleResponse, ErrorCode]:
        """Consume the next public one-time key, returning None in its field after exhaustion."""
        ...

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[MessageQueued, ErrorCode]:
        """Check both users and recipient device, append and echo the sender's message ID."""
        ...

    def drain_messages(self, user_id: UserId) -> Result[DrainResponse, ErrorCode]:
        """Remove and return the entire mailbox in arrival order."""
        ...
