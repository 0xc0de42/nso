"""Process-local relay storage with independent registry, pre-key and mailbox locks."""

from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from uuid import UUID, uuid4

from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import PublicBundle, PublicPreKey, UserId
from option import Err, Ok, Result

from nso_server.repository.interface import ClaimedBundle, RepositoryError


@dataclass(slots=True, repr=False)
class _Device:
    device_id: UUID
    bundle: PublicBundle
    remaining: deque[PublicPreKey]
    mailbox: list[MessageEnvelope] = field(default_factory=list)


class InMemoryRelayRepository:
    def __init__(self, *, max_mailbox_size: int) -> None:
        if type(max_mailbox_size) is not int or max_mailbox_size < 1:
            raise ValueError("Mailbox capacity must be a positive integer")
        self._max_mailbox_size = max_mailbox_size
        self._devices: dict[UserId, _Device] = {}
        self._device_ids: set[UUID] = set()
        # Devices are never replaced or removed, so a lookup remains valid
        # after releasing the registry lock and before acquiring a queue lock.
        self._registry_lock = Lock()
        self._prekeys_lock = Lock()
        self._mailboxes_lock = Lock()

    def register_device(self, request: RegisterDevice) -> Result[UUID, RepositoryError]:
        # Keep the reusable public fields separate so consumed keys leave storage.
        bundle = PublicBundle(
            user_id=request.user_id,
            identity_key=request.identity_key,
            signing_key=request.signing_key,
            signed_pre_key=request.signed_pre_key,
        )
        remaining = deque(request.one_time_pre_keys)
        with self._registry_lock:
            if request.user_id in self._devices:
                return Err(RepositoryError.DUPLICATE_USER)
            device_id = uuid4()
            self._devices[request.user_id] = _Device(device_id, bundle, remaining)
            self._device_ids.add(device_id)
            return Ok(device_id)

    def claim_bundle(self, user_id: UserId) -> Result[ClaimedBundle, RepositoryError]:
        with self._registry_lock:
            device = self._devices.get(user_id)
            if device is None:
                return Err(RepositoryError.UNKNOWN_USER)
        with self._prekeys_lock:
            response = ClaimedBundle(
                device_id=device.device_id,
                bundle=device.bundle,
                one_time_pre_key=device.remaining[0] if device.remaining else None,
            )
            if device.remaining:
                device.remaining.popleft()
            return Ok(response)

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[UUID, RepositoryError]:
        with self._registry_lock:
            recipient = self._devices.get(envelope.recipient_id)
            if recipient is None or envelope.sender_id not in self._devices:
                return Err(RepositoryError.UNKNOWN_USER)
            if envelope.recipient_device_id not in self._device_ids:
                return Err(RepositoryError.UNKNOWN_DEVICE)
            if envelope.recipient_device_id != recipient.device_id:
                return Err(RepositoryError.DEVICE_MISMATCH)
        with self._mailboxes_lock:
            if len(recipient.mailbox) >= self._max_mailbox_size:
                return Err(RepositoryError.MAILBOX_FULL)
            recipient.mailbox.append(envelope)
        return Ok(envelope.message_id)

    def drain_messages(
        self, user_id: UserId
    ) -> Result[tuple[MessageEnvelope, ...], RepositoryError]:
        with self._registry_lock:
            device = self._devices.get(user_id)
            if device is None:
                return Err(RepositoryError.UNKNOWN_USER)
        with self._mailboxes_lock:
            response = tuple(device.mailbox)
            device.mailbox.clear()
            return Ok(response)
