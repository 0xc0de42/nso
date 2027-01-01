"""HTTP behavior of a relay with isolated application state."""

import logging
from base64 import b64encode
from uuid import UUID, uuid4

import pytest
from flask.testing import FlaskClient
from nso_contracts.errors import ErrorResponse
from nso_server.main import create_app
from nso_server.repository import InMemoryRelayRepository


@pytest.fixture
def client() -> FlaskClient:
    app = create_app(InMemoryRelayRepository(max_mailbox_size=2), logging.Logger("test"))
    app.testing = True
    return app.test_client()


def bundle(name: str) -> dict[str, object]:
    return dict(
        user_id=name,
        identity_key=b64encode(b"I" * 32).decode(),
        signing_key=b64encode(b"S" * 32).decode(),
        signed_pre_key=dict(
            key_id=1,
            public_key=b64encode(b"P" * 32).decode(),
            signature=b64encode(b"X" * 64).decode(),
        ),
        one_time_pre_keys=[dict(key_id=2, public_key=b64encode(b"O" * 32).decode())],
    )


def register(client: FlaskClient, name: str) -> str:
    response = client.post("/v1/devices", json=bundle(name))
    assert response.status_code == 201
    body = response.get_json()
    assert body["status"] == "registered"
    return str(UUID(body["device_id"]))


def envelope(device: str) -> dict[str, str]:
    return dict(
        message_id=str(uuid4()),
        sender_id="alice",
        recipient_id="bob",
        recipient_device_id=device,
        payload="SGVsbG8=",
    )


def test_claim_once_and_reject_duplicates(client: FlaskClient) -> None:
    device = register(client, "bob")
    claim = client.post("/v1/bundles/bob/claim")
    assert claim.status_code == 200
    assert claim.get_json()["device_id"] == device
    assert claim.get_json()["one_time_pre_key"]["key_id"] == 2
    duplicate = client.post("/v1/devices", json=bundle("bob"))
    assert duplicate.status_code == 409
    assert duplicate.get_json()["code"] == "duplicate_user"
    assert client.post("/v1/bundles/bob/claim").get_json()["one_time_pre_key"] is None


def test_delivery_and_capacity_recovery(client: FlaskClient) -> None:
    alice = register(client, "alice")
    bob = register(client, "bob")
    batch = [envelope(bob), envelope(bob)]
    for item in batch:
        receipt = client.post("/v1/messages", json=item)
        assert receipt.status_code == 202
        assert receipt.get_json() == dict(status="queued", message_id=item["message_id"])
    full = client.post("/v1/messages", json=envelope(bob))
    assert full.status_code == 409
    assert full.get_json()["code"] == "mailbox_full"
    assert client.post("/v1/messages/alice/drain").get_json() == {"messages": []}
    assert client.post("/v1/messages/bob/drain").get_json() == {"messages": batch}
    assert client.post("/v1/messages/bob/drain").get_json() == {"messages": []}
    assert client.post("/v1/messages", json=envelope(bob)).status_code == 202
    reply = dict(envelope(alice), sender_id="bob", recipient_id="alice")
    assert client.post("/v1/messages", json=reply).status_code == 202
    assert client.post("/v1/messages/alice/drain").get_json() == {"messages": [reply]}


def test_wrong_device_is_rejected(client: FlaskClient) -> None:
    alice = register(client, "alice")
    register(client, "bob")
    for device, status, code in [
        (alice, 409, "device_mismatch"),
        (str(uuid4()), 404, "unknown_device"),
    ]:
        response = client.post("/v1/messages", json=envelope(device))
        assert response.status_code == status
        assert response.get_json()["code"] == code
    assert client.post("/v1/messages/bob/drain").get_json() == {"messages": []}


@pytest.mark.parametrize("path", ["/v1/devices", "/v1/messages"])
def test_invalid_json_and_models_are_safe(client: FlaskClient, path: str) -> None:
    for response, status in [
        (client.post(path, data="private-marker"), 415),
        (client.post(path, data="{private-marker", content_type="application/json"), 400),
        (client.post(path, json={"message": "private-marker"}), 400),
    ]:
        assert response.status_code == status
        assert ErrorResponse.model_validate_json(response.data).status == status
        assert b"private-marker" not in response.data
    register(client, "alice")


@pytest.mark.parametrize(
    ("path", "code", "status"),
    [
        ("/v1/bundles/bad%20id/claim", "invalid_request", 400),
        ("/v1/messages/bad%20id/drain", "invalid_request", 400),
        ("/v1/messages/alice/drain", "unknown_user", 404),
        ("/v1/bundles/alice/claim", "unknown_user", 404),
        ("/v1/missing", "route_not_found", 404),
        ("/health", "method_not_allowed", 405),
    ],
)
def test_path_errors(client: FlaskClient, path: str, code: str, status: int) -> None:
    response = client.post(path)
    assert response.status_code == status
    assert response.get_json()["code"] == code
    if status == 405:
        assert "GET" in response.headers["Allow"]
    assert client.get("/health").get_json() == {"status": "ok"}


def test_apps_do_not_share_state(client: FlaskClient) -> None:
    register(client, "alice")
    other = create_app(InMemoryRelayRepository(max_mailbox_size=1), logging.Logger("other"))
    assert other.test_client().post("/v1/bundles/alice/claim").status_code == 404
