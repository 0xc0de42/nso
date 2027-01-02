"""Validate external JSON and map relay outcomes to HTTP responses."""

from http import HTTPStatus

from flask import Blueprint, Response, jsonify, request
from nso_contracts.errors import ErrorCode, ErrorResponse
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import WireModel, is_valid_user_id
from option import Err, Ok, Result
from pydantic import ValidationError
from werkzeug.exceptions import MethodNotAllowed

from nso_server.relay import Relay


def _error(code: ErrorCode) -> Response:
    error = ErrorResponse.from_code(code)
    response = jsonify(error.model_dump(mode="json"))
    response.status_code = error.status
    return response


def _body[T: WireModel](model: type[T]) -> Result[T, ErrorCode]:
    if not request.is_json:
        return Err(ErrorCode.UNSUPPORTED_MEDIA_TYPE)
    data = request.get_data()
    try:
        return Ok(model.model_validate_json(data))
    except ValidationError:
        return Err(ErrorCode.INVALID_REQUEST)


def _respond[T: WireModel](result: Result[T, ErrorCode], status: HTTPStatus) -> Response:
    if result.is_err:
        return _error(result.unwrap_err())
    # Keep the exact compact encoding used to budget mailbox drains.
    return Response(result.unwrap().model_dump_json(), status=status, mimetype="application/json")


def create_routes(relay: Relay) -> Blueprint:
    routes = Blueprint("relay", __name__)

    @routes.get("/health")
    def health() -> Response:
        return jsonify(status="ok")

    @routes.post("/v1/devices")
    def register_device() -> Response:
        body = _body(RegisterDevice)
        if body.is_err:
            return _error(body.unwrap_err())
        return _respond(relay.register_device(body.unwrap()), HTTPStatus.CREATED)

    @routes.post("/v1/bundles/<user_id>/claim")
    def claim_bundle(user_id: str) -> Response:
        if not is_valid_user_id(user_id):
            return _error(ErrorCode.INVALID_REQUEST)
        return _respond(relay.claim_bundle(user_id), HTTPStatus.OK)

    @routes.post("/v1/messages")
    def enqueue_message() -> Response:
        body = _body(MessageEnvelope)
        if body.is_err:
            return _error(body.unwrap_err())
        return _respond(relay.enqueue_message(body.unwrap()), HTTPStatus.ACCEPTED)

    @routes.post("/v1/messages/<user_id>/drain")
    def drain_messages(user_id: str) -> Response:
        if not is_valid_user_id(user_id):
            return _error(ErrorCode.INVALID_REQUEST)
        return _respond(relay.drain_messages(user_id), HTTPStatus.OK)

    @routes.app_errorhandler(404)
    def unknown_route(error: Exception) -> Response:
        return _error(ErrorCode.ROUTE_NOT_FOUND)

    @routes.app_errorhandler(MethodNotAllowed)
    def wrong_method(error: MethodNotAllowed) -> Response:
        response = _error(ErrorCode.METHOD_NOT_ALLOWED)
        response.allow.update(error.valid_methods or ())
        return response

    return routes
