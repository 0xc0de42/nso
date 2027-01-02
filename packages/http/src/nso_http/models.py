"""Immutable HTTP values and validated transport policy."""

from dataclasses import dataclass, field
from enum import StrEnum
from http import HTTPMethod
from math import isfinite
from typing import Optional

type Headers = tuple[tuple[str, str], ...]


def _headers_snapshot(headers: Headers) -> Headers:
    snapshot = tuple((key, value) for key, value in headers)
    if any(not isinstance(key, str) or not isinstance(value, str) for key, value in snapshot):
        raise ValueError("HTTP header names and values must be strings")
    return snapshot


@dataclass(frozen=True, slots=True)
class HttpPolicy:
    timeout_seconds: float
    max_response_bytes: int

    def __post_init__(self) -> None:
        if isinstance(self.timeout_seconds, bool) or not isfinite(self.timeout_seconds):
            raise ValueError("HTTP timeout must be finite and positive")
        if self.timeout_seconds <= 0:
            raise ValueError("HTTP timeout must be finite and positive")
        if type(self.max_response_bytes) is not int or self.max_response_bytes <= 0:
            raise ValueError("HTTP response limit must be a positive integer")


@dataclass(frozen=True, slots=True)
class HttpRequest:
    method: HTTPMethod
    url: str = field(repr=False)
    headers: Headers = field(default=(), repr=False)
    body: bytes = field(default=b"", repr=False)
    return_client_errors: bool = field(default=False, kw_only=True)

    def __post_init__(self) -> None:
        if not isinstance(self.method, HTTPMethod):
            raise ValueError("HTTP method must be an HTTPMethod member")
        if not isinstance(self.url, str) or not isinstance(self.body, bytes):
            raise ValueError("HTTP request requires a string URL and bytes body")
        object.__setattr__(self, "headers", _headers_snapshot(self.headers))


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    headers: Headers = field(repr=False)
    body: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.status_code) is not int or not 100 <= self.status_code <= 599:
            raise ValueError("Invalid HTTP status code")
        if not isinstance(self.body, bytes):
            raise ValueError("HTTP response body must be bytes")
        object.__setattr__(self, "headers", _headers_snapshot(self.headers))


class HttpErrorCode(StrEnum):
    INVALID_REQUEST = "invalid_request"
    TIMEOUT = "timeout"
    TRANSPORT = "transport"
    STATUS = "http_status"
    RESPONSE_TOO_LARGE = "response_too_large"
    INVALID_JSON = "invalid_json"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class HttpError:
    """Safe error metadata without request URLs, payloads or exception text."""

    code: HttpErrorCode
    status_code: Optional[int] = None
    request_may_have_been_sent: bool = False
