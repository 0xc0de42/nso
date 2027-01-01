"""HTTP contract for the development relay before messaging is implemented."""

from base64 import b64decode
from uuid import UUID

import pytest
from nso_server.main import app

STUB_PATHS = (
    "/v1/devices",
    "/v1/bundles/alice/claim",
    "/v1/messages",
    "/v1/messages/bob/drain",
)


def test_health() -> None:
    response = app.test_client().get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_register_device() -> None:
    response = app.test_client().post("/v1/devices", json={"marker": "ignored"})
    assert response.status_code == 201
    body = response.get_json()
    assert body == {"status": "registered", "device_id": str(UUID(body["device_id"]))}


@pytest.mark.parametrize("user_id", ["alice", "bob"])
def test_claim_bundle(user_id: str) -> None:
    response = app.test_client().post(f"/v1/bundles/{user_id}/claim")
    assert response.status_code == 200
    bundle = response.get_json()
    assert bundle["user_id"] == user_id
    assert UUID(bundle["device_id"])
    for field in ("identity_key", "signing_key"):
        assert len(b64decode(bundle[field], validate=True)) == 32
    for field in ("signed_pre_key", "one_time_pre_key"):
        assert isinstance(bundle[field]["key_id"], int)
        assert len(b64decode(bundle[field]["public_key"], validate=True)) == 32
    assert len(b64decode(bundle["signed_pre_key"]["signature"], validate=True)) == 64


def test_enqueue_returns_receipt_without_storing_input() -> None:
    client = app.test_client()
    response = client.post("/v1/messages", json={"recipient_id": "bob", "marker": "ignored"})
    assert response.status_code == 202
    body = response.get_json()
    assert body == {"status": "queued", "message_id": str(UUID(body["message_id"]))}
    drained = client.post("/v1/messages/bob/drain")
    assert drained.status_code == 200
    assert drained.get_json() == {"messages": []}


@pytest.mark.parametrize("path", STUB_PATHS)
def test_stub_rejects_get(path: str) -> None:
    assert app.test_client().get(path).status_code == 405


def test_health_rejects_post() -> None:
    assert app.test_client().post("/health").status_code == 405


def test_missing_recipient_does_not_match_drain() -> None:
    assert app.test_client().post("/v1/messages/drain").status_code == 404


@pytest.mark.parametrize("path", ["/v1/bundles/bad%20id/claim", "/v1/messages/bad%20id/drain"])
def test_invalid_path_id_is_a_safe_client_error(path: str) -> None:
    response = app.test_client().post(path)
    assert response.status_code == 400
    assert response.get_json() == {"code": "invalid_request", "message": "Invalid request."}
