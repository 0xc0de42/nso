"""In-memory public key directory and ciphertext-only message relay."""

from collections import deque
from dataclasses import dataclass, field
from threading import Lock

from nso_contracts.models import Envelope, PreKey, PreKeyBundle, Registration


class RelayError(RuntimeError):
    """An expected relay operation failure."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(slots=True)
class _Device:
    registration: Registration
    prekeys: deque[PreKey]
    inbox: deque[Envelope] = field(default_factory=deque)


class Relay:
    """Atomic prekey allocation and FIFO delivery across concurrent requests."""

    def __init__(self) -> None:
        self._devices: dict[str, _Device] = {}
        self._lock = Lock()

    def _device(self, user: str) -> _Device:
        device = self._devices.get(user)
        if device is None:
            raise RelayError(404, "unknown device")
        return device

    def register(self, registration: Registration) -> None:
        with self._lock:
            if registration.user in self._devices:
                raise RelayError(409, "device already registered")
            self._devices[registration.user] = _Device(
                # Store the immutable public identity/signed key without duplicating consumed OPKs.
                registration.model_copy(update={"one_time_prekeys": ()}),
                deque(registration.one_time_prekeys),
            )

    def fetch_bundle(self, user: str) -> PreKeyBundle:
        with self._lock:
            device = self._device(user)
            return PreKeyBundle(
                identity=device.registration.identity,
                signed_prekey=device.registration.signed_prekey,
                one_time_prekey=device.prekeys.popleft() if device.prekeys else None,
            )

    def submit(self, envelope: Envelope) -> None:
        with self._lock:
            self._device(envelope.context.sender)
            self._device(envelope.context.recipient).inbox.append(envelope)

    def poll(self, user: str) -> tuple[Envelope, ...]:
        with self._lock:
            inbox = self._device(user).inbox
            messages = tuple(inbox)
            inbox.clear()
            return messages
