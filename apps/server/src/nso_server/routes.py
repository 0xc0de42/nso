"""Map HTTP requests to relay operations and serialize their responses."""

from http import HTTPStatus

from flask import Blueprint, Response, jsonify
from nso_contracts.errors import ErrorCode, ErrorResponse
from nso_contracts.shared import is_valid_user_id

from nso_server import relay

routes = Blueprint("relay", __name__)


def _error(code: ErrorCode) -> Response:
    error = ErrorResponse.from_code(code)
    response = jsonify(error.model_dump(mode="json"))
    response.status_code = error.status
    return response


@routes.get("/health")
def health() -> Response:
    return jsonify(relay.health())


@routes.post("/v1/devices")
def register_device() -> tuple[Response, HTTPStatus]:
    receipt = relay.register_device()
    return jsonify(receipt.model_dump(mode="json")), HTTPStatus.CREATED


@routes.post("/v1/bundles/<user_id>/claim")
def claim_bundle(user_id: str) -> Response:
    if not is_valid_user_id(user_id):
        return _error(ErrorCode.INVALID_REQUEST)
    bundle = relay.claim_bundle(user_id)
    return jsonify(bundle.model_dump(mode="json"))


@routes.post("/v1/messages")
def enqueue_message() -> tuple[Response, HTTPStatus]:
    receipt = relay.enqueue_message()
    return jsonify(receipt.model_dump(mode="json")), HTTPStatus.ACCEPTED


@routes.post("/v1/messages/<user_id>/drain")
def drain_messages(user_id: str) -> Response:
    if not is_valid_user_id(user_id):
        return _error(ErrorCode.INVALID_REQUEST)
    batch = relay.drain_messages(user_id)
    return jsonify(batch.model_dump(mode="json"))
