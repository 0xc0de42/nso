"""Client orchestration: registration, session establishment and message exchange."""

import asyncio
from dataclasses import dataclass

from pydantic import TypeAdapter

from nso_client.transport import RelayClientError, RelayPort
from nso_contracts.models import Envelope, UserId
from nso_protocol.crypto import MAX_MESSAGE_BYTES, ProtocolError
from nso_protocol.keys import DeviceKeys
from nso_protocol.ratchet import Ratchet
from nso_protocol.session import Session
from nso_protocol.x3dh import initiate, respond

_users = TypeAdapter(UserId)


@dataclass(frozen=True, slots=True)
class ReceivedMessage:
    peer: str
    text: str


@dataclass(frozen=True, slots=True)
class RejectedMessage:
    peer: str
    reason: str


@dataclass(frozen=True, slots=True)
class SessionStatus:
    sent_in_chain: int
    received_in_chain: int
    dh_steps: int


class ChatClient:
    """One registered device and independent client-local state for each peer."""

    def __init__(self, user: str, keys: DeviceKeys, relay: RelayPort) -> None:
        self.user = _users.validate_python(user)
        self._keys = keys
        self._relay = relay
        self._sessions: dict[str, Session] = {}
        self._registered = False
        self._failed_peers: set[str] = set()
        # Foreground send and background polling cannot concurrently change a session.
        self._lock = asyncio.Lock()

    async def register(self) -> None:
        async with self._lock:
            if not self._registered:
                await self._relay.register(self._keys.registration(self.user))
                self._registered = True

    def _require_registered(self) -> None:
        if not self._registered:
            raise ProtocolError("register the device first")

    async def send(self, peer: str, text: str) -> None:
        peer = _users.validate_python(peer)
        if peer == self.user:
            raise ProtocolError("cannot start a session with yourself")
        if not text or len(text.encode("utf-8")) > MAX_MESSAGE_BYTES:
            raise ProtocolError("message must contain 1 to 4096 UTF-8 bytes")

        async with self._lock:
            self._require_registered()
            if peer in self._failed_peers:
                raise ProtocolError("session stopped after an unsuccessful submission")
            session = self._sessions.get(peer)
            setup = None
            if session is None:
                bundle = await self._relay.fetch_bundle(peer)
                shared, setup = initiate(self._keys, bundle)
                session = Session(
                    ratchet=Ratchet.initiator(shared, bundle.signed_prekey.public),
                    initiator=self._keys.identity,
                    responder=bundle.identity,
                )
            candidate, envelope = session.encrypt(self.user, peer, text, setup)
            try:
                await self._relay.submit(envelope)
            except RelayClientError:
                # A lost HTTP response may mean the envelope was accepted. Never reuse its key.
                self._failed_peers.add(peer)
                raise
            self._sessions[peer] = candidate

    def _receive(self, envelope: Envelope) -> ReceivedMessage:
        context = envelope.context
        peer = context.sender
        if context.recipient != self.user or peer == self.user:
            raise ProtocolError("invalid message recipient or sender")

        if peer in self._failed_peers:
            raise ProtocolError("session stopped after an unsuccessful submission")
        session = self._sessions.get(peer)
        setup = context.setup
        if session is None:
            if setup is None:
                raise ProtocolError("missing session setup")
            shared = respond(self._keys, setup)
            session = Session(
                ratchet=Ratchet.responder(shared, self._keys.signed_prekey),
                initiator=setup.initiator_identity,
                responder=self._keys.identity,
            )
        elif setup is not None:
            raise ProtocolError("unexpected new session setup")

        # Neither the ratchet nor the private OPK is consumed until authentication succeeds.
        candidate, text = session.decrypt(envelope)
        if setup is not None and setup.one_time_prekey_id is not None:
            del self._keys.one_time_prekeys[setup.one_time_prekey_id]
        self._sessions[peer] = candidate
        return ReceivedMessage(peer, text)

    async def poll(self) -> tuple[ReceivedMessage | RejectedMessage, ...]:
        async with self._lock:
            self._require_registered()
            outcomes: list[ReceivedMessage | RejectedMessage] = []
            for envelope in await self._relay.poll(self.user):
                try:
                    outcomes.append(self._receive(envelope))
                except ProtocolError as exc:
                    outcomes.append(RejectedMessage(envelope.context.sender, str(exc)))
            return tuple(outcomes)

    def status(self, peer: str) -> SessionStatus | None:
        session = self._sessions.get(peer)
        if session is None:
            return None
        state = session.ratchet
        return SessionStatus(state.sent, state.received, state.dh_steps)
