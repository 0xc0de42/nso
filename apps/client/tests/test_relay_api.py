"""Client-side relay protocol checks against an injected transport."""

from base64 import b64encode
from pathlib import Path
from uuid import UUID

import httpx
import pytest
from nso_client.relay_api import RelayApi, RelayErrorKind, open_relay_api
from nso_client.startup.config import load_config
from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope
from nso_http import HttpErrorCode, HttpPolicy, HttpxClient
from pydantic import AnyHttpUrl

DEVICE = UUID(int=1)
URL = AnyHttpUrl("http://relay/prefix/")
MESSAGE = MessageEnvelope(
    message_id=UUID(int=2),
    sender_id="alice",
    recipient_id="bob",
    recipient_device_id=DEVICE,
    payload=b"private-marker",
)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (200, b"not-json-private-marker"),
        (200, b'{"messages":null}'),
        (200, b'{"messages":[],"extra":"private-marker"}'),
        (201, b'{"messages":[]}'),
        (409, b'{"code":"mailbox_full","message":"private-marker"}'),
        (404, b'{"code":"mailbox_full","message":"Mailbox full."}'),
        (400, b"invalid-json"),
    ],
)
def test_untrusted_responses_are_uncertain(status: int, body: bytes) -> None:
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(status, content=body)

    with HttpxClient(HttpPolicy(1, 1024), transport=httpx.MockTransport(respond)) as http:
        err = RelayApi(http, URL).drain_messages("bob", DEVICE).unwrap_err()
    assert len(calls) == 1
    assert err.kind == RelayErrorKind.INVALID_RESPONSE
    assert err.outcome_unknown
    assert "private-marker" not in repr(err)


def test_valid_rejection_and_envelope_serialization() -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert str(request.url) == "http://relay/prefix/v1/messages"
        assert request.headers["content-type"] == "application/json"
        assert MessageEnvelope.model_validate_json(request.content) == MESSAGE
        return httpx.Response(409, json={"code": "mailbox_full", "message": "Mailbox full."})

    with HttpxClient(HttpPolicy(1, 1024), transport=httpx.MockTransport(respond)) as http:
        err = RelayApi(http, URL).enqueue_message(MESSAGE).unwrap_err()
    assert err.kind == RelayErrorKind.REJECTED
    assert err.relay_code == ErrorCode.MAILBOX_FULL
    assert err.status_code == 409
    assert not err.outcome_unknown


@pytest.mark.parametrize("field", ["recipient_id", "recipient_device_id"])
def test_wrong_destination_rejects_whole_batch(field: str) -> None:
    valid = MESSAGE.model_dump(mode="json")
    bad = {**valid, field: "eve" if field == "recipient_id" else str(UUID(int=9))}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"messages": [valid, bad]}))
    with HttpxClient(HttpPolicy(1, 4096), transport=transport) as http:
        err = RelayApi(http, URL).drain_messages("bob", DEVICE).unwrap_err()
    assert err.kind == RelayErrorKind.INVALID_RESPONSE
    assert err.outcome_unknown
    assert "private-marker" not in repr(err)


def test_mismatched_receipt_and_claim() -> None:
    key = b64encode(b"K" * 32).decode()
    bundle = dict(
        user_id="eve",
        device_id=str(DEVICE),
        identity_key=key,
        signing_key=key,
        signed_pre_key=dict(key_id=1, public_key=key, signature=b64encode(b"S" * 64).decode()),
        one_time_pre_key=None,
    )

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/claim"):
            return httpx.Response(200, json=bundle)
        return httpx.Response(202, json=dict(status="queued", message_id=str(UUID(int=9))))

    with HttpxClient(HttpPolicy(1, 1024), transport=httpx.MockTransport(respond)) as http:
        api = RelayApi(http, URL)
        assert api.claim_bundle("eve").unwrap().one_time_pre_key is None
        assert api.claim_bundle("bob").unwrap_err().outcome_unknown
        assert api.enqueue_message(MESSAGE).unwrap_err().outcome_unknown


@pytest.mark.parametrize(
    ("exception", "code"),
    [(httpx.ReadTimeout, HttpErrorCode.TIMEOUT), (httpx.ConnectError, HttpErrorCode.TRANSPORT)],
)
def test_single_attempt_transport_failure(
    exception: type[httpx.TransportError], code: HttpErrorCode
) -> None:
    calls = 0

    def fail(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise exception("private-marker")

    with HttpxClient(HttpPolicy(1, 1024), transport=httpx.MockTransport(fail)) as http:
        err = RelayApi(http, URL).enqueue_message(MESSAGE).unwrap_err()
    assert calls == 1
    assert err.kind == RelayErrorKind.TRANSPORT
    assert err.http_code == code
    assert err.outcome_unknown
    assert "private-marker" not in repr(err)


def test_invalid_path_is_local_and_owned_client_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NSO_CLIENT_PREKEY_BATCH_SIZE", "1")
    monkeypatch.setenv("NSO_CLIENT_ENV", "dev")
    with open_relay_api(load_config()) as api:
        for result in (api.claim_bundle("../alice"), api.drain_messages("a?b", DEVICE)):
            error = result.unwrap_err()
            assert error.kind == RelayErrorKind.INVALID_REQUEST
            assert not error.outcome_unknown
    closed = api.claim_bundle("bob").unwrap_err()
    assert closed.http_code == HttpErrorCode.CLOSED
    assert not closed.outcome_unknown
