"""Storage boundary for validated relay operations."""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional, Protocol
from uuid import UUID

from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import PublicBundle, PublicPreKey, UserId
from option import Result


class RepositoryError(Enum):
    UNKNOWN_USER = auto()
    UNKNOWN_DEVICE = auto()
    DEVICE_MISMATCH = auto()
    DUPLICATE_USER = auto()
    MESSAGE_TOO_LARGE = auto()
    MAILBOX_FULL = auto()


@dataclass(frozen=True, slots=True)
class ClaimedBundle:
    device_id: UUID
    bundle: PublicBundle
    one_time_pre_key: Optional[PublicPreKey]


class RelayRepository(Protocol):
    """Each operation is atomic across callers. Rejected requests leave state intact."""

    def register_device(self, request: RegisterDevice) -> Result[UUID, RepositoryError]:
        """Assign one device and empty mailbox per user. Reject duplicate registrations."""
        ...

    def claim_bundle(self, user_id: UserId) -> Result[ClaimedBundle, RepositoryError]:
        """Consume the next public one-time key, returning None in its field after exhaustion."""
        ...

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[UUID, RepositoryError]:
        """Check both users and recipient device, append and echo the sender's message ID."""
        ...

    def drain_messages(
        self, user_id: UserId
    ) -> Result[tuple[MessageEnvelope, ...], RepositoryError]:
        """Remove the largest FIFO batch that fits the registered response limit."""
        ...
