"""Exercise the JSON boundary shared by the client and relay."""

from base64 import b64encode
from uuid import UUID

import pytest
from nso_contracts.errors import ErrorCode, ErrorResponse
from nso_contracts.requests import RegisterDevice
from nso_contracts.responses import BundleResponse, DrainResponse, MessageEnvelope
from pydantic import ValidationError


def encoded(data: bytes) -> str:
    return b64encode(data).decode("ascii")


@pytest.fixture
def registration() -> dict[str, object]:
    return {
        "user_id": "Alice_1-dev",
        "identity_key": encoded(b"I" * 32),
        "signing_key": encoded(b"S" * 32),
        "signed_pre_key": {
            "key_id": 1,
            "public_key": encoded(b"P" * 32),
            "signature": encoded(b"X" * 64),
        },
        "one_time_pre_keys": [{"key_id": 2, "public_key": encoded(b"O" * 32)}],
    }


@pytest.fixture
def envelope() -> dict[str, str]:
    return {
        "message_id": str(UUID(int=3)),
        "sender_id": "Alice_1-dev",
        "recipient_id": "bob",
        "recipient_device_id": str(UUID(int=2)),
        "payload": encoded(b"\x00\xfb\xffhello"),
    }


def test_registration_round_trip_and_snapshot(registration: dict[str, object]) -> None:
    request = RegisterDevice.model_validate(registration)
    assert request.model_dump(mode="json") == {**registration, "max_response_bytes": 8388608}
    assert RegisterDevice.model_validate_json(request.model_dump_json()) == request
    assert request.identity_key == b"I" * 32
    assert request.signed_pre_key.signature == b"X" * 64
    batch = registration["one_time_pre_keys"]
    assert isinstance(batch, list)
    batch.clear()
    assert isinstance(request.one_time_pre_keys, tuple)
    assert request.one_time_pre_keys[0].public_key == b"O" * 32
    with pytest.raises(ValidationError):
        request.one_time_pre_keys[0].key_id = 99  # type: ignore[misc]


def test_claim_requires_explicit_null_when_exhausted(registration: dict[str, object]) -> None:
    registration.pop("one_time_pre_keys")
    registration["device_id"] = str(UUID(int=1))
    with pytest.raises(ValidationError):
        BundleResponse.model_validate(registration)
    registration["one_time_pre_key"] = None
    bundle = BundleResponse.model_validate(registration)
    assert bundle.model_dump(mode="json") == registration


@pytest.mark.parametrize(
    "invalid",
    [
        {"user_id": ""},
        {"user_id": " alice"},
        {"user_id": "alice/bob"},
        {"user_id": "alíce"},
        {"user_id": "bob\N{FULLWIDTH DIGIT THREE}"},
        {"identity_key": encoded(b"I" * 31)},
        {"signing_key": encoded(b"S" * 33)},
        {"identity_key": "!" + encoded(b"I" * 32)},
        {"private_key": "forbidden"},
        {"max_response_bytes": 0},
        {"max_response_bytes": 1023},
        {"max_response_bytes": "4096"},
        {"max_response_bytes": True},
        {"one_time_pre_keys": []},
        {"one_time_pre_keys": [{"key_id": 2, "public_key": encoded(b"O" * 32)}] * 2},
        {
            "signed_pre_key": {
                "key_id": 1,
                "public_key": encoded(b"P" * 32),
                "signature": encoded(b"X" * 63),
            }
        },
    ],
)
def test_invalid_registration(registration: dict[str, object], invalid: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RegisterDevice.model_validate({**registration, **invalid})


@pytest.mark.parametrize("key_id", [True, 0, -1, "2", 1.5])
def test_strict_positive_key_ids(registration: dict[str, object], key_id: object) -> None:
    registration["one_time_pre_keys"] = [{"key_id": key_id, "public_key": encoded(b"O" * 32)}]
    with pytest.raises(ValidationError):
        RegisterDevice.model_validate(registration)


def test_enqueue_and_delivery_share_one_envelope(envelope: dict[str, str]) -> None:
    message = MessageEnvelope.model_validate(envelope)
    assert message.message_id == UUID(int=3)
    assert message.recipient_device_id == UUID(int=2)
    assert message.payload == b"\x00\xfb\xffhello"
    assert "hello" not in repr(message)
    batch = DrainResponse(messages=(message,))
    assert batch.model_dump(mode="json") == {"messages": [envelope]}
    assert DrainResponse.model_validate_json(batch.model_dump_json()) == batch


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("sender_id", ".."),
        ("recipient_id", "bob\n"),
        ("message_id", "wrong"),
        ("recipient_device_id", "wrong"),
        ("ciphertext", "AA=="),
        ("payload", ""),
        ("payload", "AA!=="),
        ("payload", "AA==\n"),
        ("payload", "AA==="),
        ("payload", "AB=="),
    ],
)
def test_invalid_envelope(envelope: dict[str, str], field: str, invalid: str) -> None:
    envelope[field] = invalid
    with pytest.raises(ValidationError):
        MessageEnvelope.model_validate(envelope)


def test_device_address_is_required(envelope: dict[str, str]) -> None:
    del envelope["recipient_device_id"]
    with pytest.raises(ValidationError):
        MessageEnvelope.model_validate(envelope)


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("invalid_request", 400),
        ("unknown_user", 404),
        ("unknown_device", 404),
        ("route_not_found", 404),
        ("method_not_allowed", 405),
        ("duplicate_user", 409),
        ("mailbox_full", 409),
        ("device_mismatch", 409),
        ("message_too_large", 413),
        ("unsupported_media_type", 415),
    ],
)
def test_public_errors_round_trip(code: str, status: int) -> None:
    error = ErrorResponse.from_code(ErrorCode(code))
    assert error.status == status
    assert error.model_dump(mode="json") == {"code": code, "message": error.message}
    assert ErrorResponse.model_validate_json(error.model_dump_json()) == error


def test_error_rejects_arbitrary_diagnostics() -> None:
    with pytest.raises(ValidationError) as caught:
        ErrorResponse.model_validate({"code": "invalid_request", "message": "private input"})
    assert "private input" not in str(caught.value)
