"""Process-local relay storage with independent registry, pre-key and mailbox locks."""

from collections import deque
from dataclasses import dataclass, field
from threading import Lock
from uuid import UUID, uuid4

from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse, MessageQueued
from nso_contracts.shared import PublicBundle, PublicPreKey, UserId
from option import Err, Ok, Result


@dataclass(slots=True, repr=False)
class _Device:
    device_id: UUID
    bundle: PublicBundle
    remaining: deque[PublicPreKey]
    mailbox: list[MessageEnvelope] = field(default_factory=list)


class InMemoryRelayRepository:
    def __init__(self) -> None:
        self._devices: dict[UserId, _Device] = {}
        self._device_ids: set[UUID] = set()
        # Devices are never replaced or removed, so a lookup remains valid
        # after releasing the registry lock and before acquiring a queue lock.
        self._registry_lock = Lock()
        self._prekeys_lock = Lock()
        self._mailboxes_lock = Lock()

    def register_device(self, request: RegisterDevice) -> Result[DeviceRegistered, ErrorCode]:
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
                return Err(ErrorCode.DUPLICATE_USER)
            device_id = uuid4()
            receipt = DeviceRegistered(status="registered", device_id=device_id)
            self._devices[request.user_id] = _Device(device_id, bundle, remaining)
            self._device_ids.add(device_id)
            return Ok(receipt)

    def claim_bundle(self, user_id: UserId) -> Result[BundleResponse, ErrorCode]:
        with self._registry_lock:
            device = self._devices.get(user_id)
            if device is None:
                return Err(ErrorCode.UNKNOWN_USER)
        with self._prekeys_lock:
            response = BundleResponse(
                user_id=user_id,
                device_id=device.device_id,
                identity_key=device.bundle.identity_key,
                signing_key=device.bundle.signing_key,
                signed_pre_key=device.bundle.signed_pre_key,
                one_time_pre_key=device.remaining[0] if device.remaining else None,
            )
            if device.remaining:
                device.remaining.popleft()
            return Ok(response)

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[MessageQueued, ErrorCode]:
        with self._registry_lock:
            recipient = self._devices.get(envelope.recipient_id)
            if recipient is None or envelope.sender_id not in self._devices:
                return Err(ErrorCode.UNKNOWN_USER)
            if envelope.recipient_device_id not in self._device_ids:
                return Err(ErrorCode.UNKNOWN_DEVICE)
            if envelope.recipient_device_id != recipient.device_id:
                return Err(ErrorCode.DEVICE_MISMATCH)
        receipt = MessageQueued(status="queued", message_id=envelope.message_id)
        with self._mailboxes_lock:
            recipient.mailbox.append(envelope)
        return Ok(receipt)

    def drain_messages(self, user_id: UserId) -> Result[DrainResponse, ErrorCode]:
        with self._registry_lock:
            device = self._devices.get(user_id)
            if device is None:
                return Err(ErrorCode.UNKNOWN_USER)
        with self._mailboxes_lock:
            response = DrainResponse(messages=tuple(device.mailbox))
            device.mailbox.clear()
            return Ok(response)
