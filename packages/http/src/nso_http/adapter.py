"""Single-attempt HTTPX adapter and JSON decoding boundary."""

import json
from contextlib import closing
from types import TracebackType
from typing import Optional, Self
from urllib.parse import urlsplit

import httpx
from option import Err, Ok, Result

from nso_http.models import HttpError, HttpErrorCode, HttpPolicy, HttpRequest, HttpResponse


class HttpxClient:
    """Own one connection pool. Close it when the application's session ends.

    A supplied transport is owned by this client and must also honor the
    single-attempt contract. The production transport disables connect retries.
    HTTPX timeouts apply to network phases, not a whole-operation deadline.
    """

    def __init__(
        self, policy: HttpPolicy, *, transport: Optional[httpx.BaseTransport] = None
    ) -> None:
        self._policy = policy
        self._client = httpx.Client(
            transport=transport
            if transport is not None
            else httpx.HTTPTransport(retries=0, trust_env=False),
            timeout=policy.timeout_seconds,
            follow_redirects=False,
            trust_env=False,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_value: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def send(self, request: HttpRequest) -> Result[HttpResponse, HttpError]:
        if self._client.is_closed:
            return Err(HttpError(HttpErrorCode.CLOSED))
        try:
            urlsplit(request.url)  # Reject malformed bracketed hosts before URL normalization.
            url = httpx.URL(request.url)
            if url.scheme not in {"http", "https"} or not url.host:
                return Err(HttpError(HttpErrorCode.INVALID_REQUEST))
            prepared = self._client.build_request(
                request.method.value, url, headers=request.headers, content=request.body
            )
        except (httpx.InvalidURL, ValueError):
            return Err(HttpError(HttpErrorCode.INVALID_REQUEST))

        try:
            with closing(
                self._client.send(prepared, stream=True, follow_redirects=False)
            ) as response:
                body = bytearray()
                for chunk in response.iter_bytes(
                    chunk_size=min(self._policy.max_response_bytes + 1, 65536)
                ):
                    if len(body) + len(chunk) > self._policy.max_response_bytes:
                        return Err(
                            HttpError(HttpErrorCode.RESPONSE_TOO_LARGE, response.status_code, True)
                        )
                    body.extend(chunk)
                client_error = 400 <= response.status_code < 500
                if not 200 <= response.status_code < 300 and not (
                    request.return_client_errors and client_error
                ):
                    return Err(HttpError(HttpErrorCode.STATUS, response.status_code, True))
                return Ok(
                    HttpResponse(
                        response.status_code, tuple(response.headers.multi_items()), bytes(body)
                    )
                )
        except httpx.TimeoutException:
            return Err(HttpError(HttpErrorCode.TIMEOUT, request_may_have_been_sent=True))
        except httpx.RequestError:
            return Err(HttpError(HttpErrorCode.TRANSPORT, request_may_have_been_sent=True))


def _reject_constant(value: str) -> None:
    raise ValueError("Non-finite numbers are not valid JSON")


def decode_json(response: HttpResponse) -> Result[object, HttpError]:
    """Decode UTF-8 JSON. Application adapters validate the resulting shape."""
    try:
        value: object = json.loads(response.body.decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        # UnicodeDecodeError and JSONDecodeError both derive from ValueError.
        return Err(HttpError(HttpErrorCode.INVALID_JSON, response.status_code, True))
    return Ok(value)
