"""Stable relay errors with fixed public text and HTTP status."""

from enum import StrEnum
from http import HTTPStatus
from typing import Self

from pydantic import model_validator

from nso_contracts.shared import WireModel


class ErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    UNKNOWN_USER = "unknown_user"
    UNKNOWN_DEVICE = "unknown_device"
    ROUTE_NOT_FOUND = "route_not_found"
    METHOD_NOT_ALLOWED = "method_not_allowed"
    MESSAGE_TOO_LARGE = "message_too_large"
    MAILBOX_FULL = "mailbox_full"
    DUPLICATE_USER = "duplicate_user"
    DEVICE_MISMATCH = "device_mismatch"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"


_ERRORS = {
    ErrorCode.INVALID_REQUEST: (HTTPStatus.BAD_REQUEST, "Invalid request."),
    ErrorCode.UNKNOWN_USER: (HTTPStatus.NOT_FOUND, "Unknown user."),
    ErrorCode.UNKNOWN_DEVICE: (HTTPStatus.NOT_FOUND, "Unknown device."),
    ErrorCode.ROUTE_NOT_FOUND: (HTTPStatus.NOT_FOUND, "Route not found."),
    ErrorCode.METHOD_NOT_ALLOWED: (HTTPStatus.METHOD_NOT_ALLOWED, "Method not allowed."),
    ErrorCode.MESSAGE_TOO_LARGE: (
        HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
        "Message too large for recipient.",
    ),
    ErrorCode.MAILBOX_FULL: (HTTPStatus.CONFLICT, "Mailbox full."),
    ErrorCode.DUPLICATE_USER: (HTTPStatus.CONFLICT, "User already registered."),
    ErrorCode.DEVICE_MISMATCH: (HTTPStatus.CONFLICT, "Device does not belong to recipient."),
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: (HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Expected JSON."),
}


class ErrorResponse(WireModel):
    code: ErrorCode
    message: str

    @classmethod
    def from_code(cls, code: ErrorCode) -> Self:
        return cls(code=code, message=_ERRORS[code][1])

    @property
    def status(self) -> HTTPStatus:
        return _ERRORS[self.code][0]

    @model_validator(mode="after")
    def validate_message(self) -> Self:
        if self.message != _ERRORS[self.code][1]:
            raise ValueError("Unexpected relay error message")
        return self
