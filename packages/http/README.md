# nso-http

Synchronous HTTP transport for NSO application adapters, backed by HTTPX.
Python 3.12 is required. Runtime dependencies are HTTPX and `option`.

## Public interface

| Type or function | Purpose |
| --- | --- |
| `HttpRequest` | Frozen, slotted HTTP method, URL, header snapshot and bytes body |
| `HttpResponse` | Frozen, slotted status, header snapshot and bytes body |
| `HttpPolicy` | Required positive timeout and maximum decoded response-body size |
| `HttpClient` | Protocol exposing `send(request) -> Result[HttpResponse, HttpError]` |
| `HttpxClient` | Owns the connection pool and implements `HttpClient` |
| `decode_json` | Returns UTF-8 JSON as `Result[object, HttpError]` |
| `HttpError` | Safe error code, optional status and whether dispatch may have happened |

Construct policy from the application's validated configuration. The package
has no timeout or response-size defaults and does not load environment files.
Request headers and bodies may be omitted when the HTTP operation has none.

```python
from http import HTTPMethod

from nso_http import HttpPolicy, HttpRequest, HttpxClient, decode_json

policy = HttpPolicy(timeout_seconds=5, max_response_bytes=65536)
with HttpxClient(policy) as client:
    result = client.send(HttpRequest(HTTPMethod.GET, "http://127.0.0.1:8000/health"))
    if result.is_ok:
        payload = decode_json(result.unwrap())
        # Validate payload against an application contract before using it.
    else:
        error = result.unwrap_err()
        # The application decides how to present or handle the failure.
```

## Behavior

- Each send makes at most one application attempt. The default HTTP transport
  disables connection retries. Redirects become status errors and are never
  followed. A supplied test transport must also honor this contract.
- By default only 2xx statuses return `Ok`. Set the request's keyword-only
  `return_client_errors=True` to also receive bounded 4xx responses for
  application-level error validation. Callers must check the status before
  decoding a success model. Redirects and 5xx responses still return `Err`.
  Error values never contain response bodies or headers.
- Response bodies are streamed and checked against the configured decoded-byte
  limit, including error bodies. The stream closes on success, status errors,
  size errors and read failures. This limits retained response data, not the
  total memory used internally by a transport or decompressor.
- The timeout applies to HTTPX network phases. It is not a total elapsed-time
  deadline. The package has no background workers, admission queue or retry loop.
- Process proxy and certificate environment overrides are disabled. HTTPS uses
  the default transport's certificate verification. Application settings remain
  responsible for choosing the URL and policy.
- Use the context manager or call `close()`. Sending after close returns a
  `closed` error. Custom transports supplied to the client are closed with it.
- Transport errors conservatively set `request_may_have_been_sent=True`.
  A timeout does not establish whether a relay processed the request. The
  application must not infer that retrying a mutation is safe.

## Error boundary

The adapter catches specific HTTPX and JSON-decoding failures to return `Err`.
Invalid UTF-8, malformed JSON, nonstandard NaN/Infinity constants and excessive
JSON nesting return `invalid_json`. Unexpected programming errors propagate.
Invalid model or policy construction raises `ValueError` to the caller.

The package does not log or terminate the process. Error values omit URLs,
raw bodies and exception text. Request and response representations hide URLs,
headers and bodies. Callers still need to keep those fields out of their logs
and control logging enabled for third-party libraries.

Application adapters own endpoint paths, request serialization, response schema
validation and mappings from HTTP errors to domain errors. This package does
not register devices, claim keys, enqueue messages or implement polling.

## Tests

From the workspace root, run

```sh
uv run --locked --all-packages pytest packages/http/tests
```

Tests cover a real loopback POST exchange, mocked failures, single-attempt
behavior, redirects, response limits, stream cleanup, JSON decoding and
immutable header snapshots.
