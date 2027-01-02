"""Single-attempt relay operations over a borrowed HTTP client."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from http import HTTPMethod, HTTPStatus
from typing import Optional
from uuid import UUID

from nso_contracts.errors import ErrorCode, ErrorResponse
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import BundleResponse, DeviceRegistered, DrainResponse, MessageQueued
from nso_contracts.shared import UserId, WireModel, is_valid_user_id
from nso_http import (
    HttpClient,
    HttpErrorCode,
    HttpPolicy,
    HttpRequest,
    HttpResponse,
    HttpxClient,
    decode_json,
)
from option import Err, Ok, Result
from pydantic import AnyHttpUrl, ValidationError

from nso_client.startup.config import ClientSettings


class RelayErrorKind(StrEnum):
    INVALID_REQUEST = "invalid_request"
    TRANSPORT = "transport"
    INVALID_RESPONSE = "invalid_response"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class RelayError:
    """Only safe metadata. An unknown outcome must never trigger an automatic retry."""

    kind: RelayErrorKind
    outcome_unknown: bool
    status_code: Optional[int] = None
    relay_code: Optional[ErrorCode] = None
    http_code: Optional[HttpErrorCode] = None


def _invalid(status: int) -> RelayError:
    return RelayError(RelayErrorKind.INVALID_RESPONSE, outcome_unknown=True, status_code=status)


def _parse[T: WireModel](response: HttpResponse, model: type[T]) -> Result[T, RelayError]:
    decoded = decode_json(response)
    if decoded.is_err:
        return Err(_invalid(response.status_code))
    try:
        return Ok(model.model_validate(decoded.unwrap()))
    except ValidationError:
        return Err(_invalid(response.status_code))


@dataclass(frozen=True, slots=True)
class RelayApi:
    http: HttpClient = field(repr=False)
    server_url: AnyHttpUrl = field(repr=False)
    max_response_bytes: Optional[int] = None

    def _post[T: WireModel](
        self, path: str, status: HTTPStatus, model: type[T], body: Optional[WireModel] = None
    ) -> Result[T, RelayError]:
        request = HttpRequest(
            HTTPMethod.POST,
            f"{str(self.server_url).rstrip('/')}/v1/{path}",
            headers=(("Content-Type", "application/json"),) if body is not None else (),
            body=body.model_dump_json().encode() if body is not None else b"",
            return_client_errors=True,
        )
        result = self.http.send(request)
        if result.is_err:
            error = result.unwrap_err()
            return Err(
                RelayError(
                    RelayErrorKind.TRANSPORT,
                    outcome_unknown=error.request_may_have_been_sent,
                    status_code=error.status_code,
                    http_code=error.code,
                )
            )
        response = result.unwrap()
        if response.status_code == status:
            return _parse(response, model)
        if 400 <= response.status_code < 500:
            rejection = _parse(response, ErrorResponse)
            if rejection.is_ok and rejection.unwrap().status == response.status_code:
                return Err(
                    RelayError(
                        RelayErrorKind.REJECTED,
                        outcome_unknown=False,
                        status_code=response.status_code,
                        relay_code=rejection.unwrap().code,
                    )
                )
        return Err(_invalid(response.status_code))

    def register_device(self, registration: RegisterDevice) -> Result[DeviceRegistered, RelayError]:
        # Advertise the same validated budget the HTTP adapter enforces in either mode.
        if self.max_response_bytes is not None:
            registration = registration.model_copy(
                update={"max_response_bytes": self.max_response_bytes}
            )
        return self._post("devices", HTTPStatus.CREATED, DeviceRegistered, registration)

    def claim_bundle(self, user_id: UserId) -> Result[BundleResponse, RelayError]:
        if not is_valid_user_id(user_id):
            return Err(RelayError(RelayErrorKind.INVALID_REQUEST, outcome_unknown=False))
        result = self._post(f"bundles/{user_id}/claim", HTTPStatus.OK, BundleResponse)
        if result.is_ok and result.unwrap().user_id != user_id:
            return Err(_invalid(HTTPStatus.OK))
        return result

    def enqueue_message(self, envelope: MessageEnvelope) -> Result[MessageQueued, RelayError]:
        result = self._post("messages", HTTPStatus.ACCEPTED, MessageQueued, envelope)
        if result.is_ok and result.unwrap().message_id != envelope.message_id:
            return Err(_invalid(HTTPStatus.ACCEPTED))
        return result

    def drain_messages(self, user_id: UserId, device_id: UUID) -> Result[DrainResponse, RelayError]:
        if not is_valid_user_id(user_id):
            return Err(RelayError(RelayErrorKind.INVALID_REQUEST, outcome_unknown=False))
        result = self._post(f"messages/{user_id}/drain", HTTPStatus.OK, DrainResponse)
        if result.is_ok and any(
            message.recipient_id != user_id or message.recipient_device_id != device_id
            for message in result.unwrap().messages
        ):
            return Err(_invalid(HTTPStatus.OK))
        return result


@contextmanager
def open_relay_api(settings: ClientSettings) -> Iterator[RelayApi]:
    """Own one connection pool for the lifetime of a client run."""
    policy = HttpPolicy(settings.timeout_seconds, settings.max_response_bytes)
    with HttpxClient(policy) as http:
        yield RelayApi(http, settings.server_url, policy.max_response_bytes)
