"""Synchronous client ownership of private keys and per-peer encrypted sessions."""

from dataclasses import dataclass, field
from typing import Optional

from nso_contracts.requests import DEFAULT_RESPONSE_BYTES, RegisterDevice
from nso_contracts.responses import DeviceRegistered, MessageQueued
from nso_contracts.shared import UserId, is_valid_user_id
from nso_logging import MessageLogger
from nso_protocol.encrypted.device import Address, DeviceKeys
from nso_protocol.encrypted.session import Session, initiate, open_envelope, seal
from nso_protocol.encryption import EncryptionError
from option import Err, Ok, Result

from nso_client.messaging import MessagingError, ReceivedMessage
from nso_client.relay_api import RelayApi, RelayError


@dataclass(slots=True, repr=False, eq=False)
class EncryptedMessagingService:
    _relay: RelayApi
    _user: UserId
    _keys: DeviceKeys
    _events: MessageLogger
    _max_response_bytes: int = DEFAULT_RESPONSE_BYTES
    _local: Optional[Address] = field(default=None, init=False)
    # One device per user. Each session also pins the remote UUID and public keys.
    _sessions: dict[UserId, Session] = field(default_factory=dict, init=False)
    _blocked: set[UserId] = field(default_factory=set, init=False)
    _stopped: bool = field(default=False, init=False)

    def register(self, user_id: UserId) -> Result[DeviceRegistered, MessagingError | RelayError]:
        if self._stopped:
            return Err(MessagingError.RESTART_REQUIRED)
        if self._local is not None:
            return Err(MessagingError.ALREADY_REGISTERED)
        if user_id != self._user:
            return Err(MessagingError.WRONG_IDENTITY)
        public = self._keys.public_bundle()
        request = RegisterDevice(
            user_id=user_id, max_response_bytes=self._max_response_bytes, **public.model_dump()
        )
        response = self._relay.register_device(request)
        if response.is_err:
            error = response.unwrap_err()
            self._stopped = error.outcome_unknown
            return Err(error)
        receipt = response.unwrap()
        self._local = self._keys.address(user_id, receipt.device_id)
        return Ok(receipt)

    def send(
        self, peer: UserId, payload: bytes
    ) -> Result[MessageQueued, MessagingError | EncryptionError | RelayError]:
        if self._stopped or peer in self._blocked:
            return Err(MessagingError.RESTART_REQUIRED)
        if self._local is None:
            return Err(MessagingError.NOT_REGISTERED)
        if not is_valid_user_id(peer):
            return Err(MessagingError.INVALID_USER)
        if peer == self._user:
            return Err(MessagingError.SELF_SEND)
        if not payload:
            return Err(MessagingError.EMPTY_MESSAGE)
        session = self._sessions.get(peer)
        if session is None:
            claim = self._relay.claim_bundle(peer)
            if claim.is_err:
                return Err(claim.unwrap_err())
            initial = initiate(self._keys, self._local, claim.unwrap())
            if initial.is_err:
                return Err(initial.unwrap_err())
            session = initial.unwrap()

        prepared = seal(session, payload)
        # A sealed key is spent even on a definite rejection. No retries or resealing.
        self._blocked.add(peer)
        response = self._relay.enqueue_message(prepared.envelope)
        if response.is_err:
            return Err(response.unwrap_err())
        self._sessions[peer] = prepared.session
        self._blocked.remove(peer)
        self._events.sent(prepared.envelope.message_id, len(payload))
        return Ok(response.unwrap())

    def receive(
        self,
    ) -> Result[tuple[ReceivedMessage, ...], MessagingError | EncryptionError | RelayError]:
        if self._stopped:
            return Err(MessagingError.RESTART_REQUIRED)
        if self._local is None:
            return Err(MessagingError.NOT_REGISTERED)
        response = self._relay.drain_messages(self._local.user_id, self._local.device_id)
        if response.is_err:
            error = response.unwrap_err()
            self._stopped = error.outcome_unknown
            return Err(error)

        # The relay has already removed this batch. Stage all peer and device changes
        # privately so a bad tail releases no earlier plaintext or partial transitions.
        candidates = self._sessions.copy()
        keys = self._keys
        batch = []
        envelopes = response.unwrap().messages
        for envelope in envelopes:
            peer = envelope.sender_id
            if peer in self._blocked:
                self._blocked.update(item.sender_id for item in envelopes)
                return Err(MessagingError.RESTART_REQUIRED)
            decoded = open_envelope(keys, self._local, candidates.get(peer), envelope)
            if decoded.is_err:
                self._blocked.update(item.sender_id for item in envelopes)
                return Err(decoded.unwrap_err())
            opened = decoded.unwrap()
            candidates[peer] = opened.session
            keys = opened.keys
            batch.append(ReceivedMessage(envelope.message_id, peer, opened.plaintext))

        self._sessions, self._keys = candidates, keys
        for message in batch:
            self._events.received(message.message_id, len(message.payload))
        return Ok(tuple(batch))
