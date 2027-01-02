"""Translate storage outcomes into public receipts and metadata-only events."""

from dataclasses import dataclass

from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse, MessageQueued
from nso_contracts.shared import UserId
from nso_logging import ApplicationLogger, RelayEvent
from option import Err, Ok, Result

from nso_server.repository import RelayRepository, RepositoryError

_ERRORS = {
    RepositoryError.DUPLICATE_USER: ErrorCode.DUPLICATE_USER,
    RepositoryError.UNKNOWN_USER: ErrorCode.UNKNOWN_USER,
    RepositoryError.UNKNOWN_DEVICE: ErrorCode.UNKNOWN_DEVICE,
    RepositoryError.DEVICE_MISMATCH: ErrorCode.DEVICE_MISMATCH,
    RepositoryError.MESSAGE_TOO_LARGE: ErrorCode.MESSAGE_TOO_LARGE,
    RepositoryError.MAILBOX_FULL: ErrorCode.MAILBOX_FULL,
}


@dataclass(frozen=True, slots=True)
class Relay:
    repository: RelayRepository
    logger: ApplicationLogger

    def register_device(self, request: RegisterDevice) -> Result[DeviceRegistered, ErrorCode]:
        result = self.repository.register_device(request)
        if result.is_err:
            return Err(_ERRORS[result.unwrap_err()])
        self.logger.info(RelayEvent("device_registered"))
        return Ok(DeviceRegistered(status="registered", device_id=result.unwrap()))

    def claim_bundle(self, user_id: UserId) -> Result[BundleResponse, ErrorCode]:
        result = self.repository.claim_bundle(user_id)
        if result.is_err:
            return Err(_ERRORS[result.unwrap_err()])
        claim = result.unwrap()
        self.logger.info(RelayEvent("bundle_claimed"))
        return Ok(
            BundleResponse(
                user_id=claim.bundle.user_id,
                device_id=claim.device_id,
                identity_key=claim.bundle.identity_key,
                signing_key=claim.bundle.signing_key,
                signed_pre_key=claim.bundle.signed_pre_key,
                one_time_pre_key=claim.one_time_pre_key,
            )
        )

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[MessageQueued, ErrorCode]:
        result = self.repository.enqueue_message(envelope)
        if result.is_err:
            return Err(_ERRORS[result.unwrap_err()])
        message_id = result.unwrap()
        self.logger.info(
            RelayEvent("message_queued", message_id=message_id, byte_count=len(envelope.payload))
        )
        return Ok(MessageQueued(status="queued", message_id=message_id))

    def drain_messages(self, user_id: UserId) -> Result[DrainResponse, ErrorCode]:
        result = self.repository.drain_messages(user_id)
        if result.is_err:
            return Err(_ERRORS[result.unwrap_err()])
        messages = result.unwrap()
        self.logger.info(RelayEvent("mailbox_drained", message_count=len(messages)))
        return Ok(DrainResponse(messages=messages))
