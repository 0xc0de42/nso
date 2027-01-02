"""Run the real Flask app on a kernel-assigned port for one scenario."""

import json
import logging
from base64 import b64decode
from pathlib import Path

from flask import Response, request
from nso_logging import configure_logger, werkzeug_logging
from nso_server.main import create_app
from nso_server.repository import InMemoryRelayRepository
from werkzeug.serving import make_server


def check_registration() -> None:
    """Keep the public HTTP field allowlist independent of the client serializer."""
    bundle = request.get_json()
    if (
        set(bundle)
        != {
            "user_id",
            "identity_key",
            "signing_key",
            "signed_pre_key",
            "one_time_pre_keys",
            "max_response_bytes",
        }
        or bundle["max_response_bytes"] != 1_000_000
        or set(bundle["signed_pre_key"]) != {"key_id", "public_key", "signature"}
        or any(set(key) != {"key_id", "public_key"} for key in bundle["one_time_pre_keys"])
    ):
        raise AssertionError("Unexpected registration fields")


def inspect_payload() -> str:
    marker = b"nso-synthetic-"
    envelope = request.get_json()
    if set(envelope) != {
        "message_id",
        "sender_id",
        "recipient_id",
        "recipient_device_id",
        "payload",
    }:
        return "unexpected"
    payload = b64decode(envelope["payload"], validate=True)
    if marker in request.get_data() or marker in payload:
        return "unexpected"
    packet = json.loads(payload)
    if set(packet) != {"header", "ciphertext", "tag"}:
        return "unexpected"
    header = packet["header"]
    if set(header) != {
        "version",
        "session_id",
        "sender_device_id",
        "dh",
        "previous",
        "number",
        "kind",
        "setup",
    }:
        return "unexpected"
    if header["setup"] is not None and set(header["setup"]) != {
        "identity",
        "signing",
        "ephemeral",
        "signed_id",
        "one_time_id",
    }:
        return "unexpected"
    if marker in b64decode(packet["ciphertext"], validate=True):
        return "unexpected"
    return "encrypted"


def main() -> None:
    logger = configure_logger(logging.Logger("test.relay"), "DEBUG")
    app = create_app(InMemoryRelayRepository(max_mailbox_size=20), logger)

    @app.after_request
    def observe(response: Response) -> Response:
        if request.endpoint == "relay.register_device" and response.status_code == 201:
            check_registration()
        # Observe successful claims without consuming any additional keys.
        if request.endpoint == "relay.claim_bundle" and response.status_code == 200:
            body = response.get_json()
            key = body["one_time_pre_key"]
            with Path("claims").open("a") as stream:
                print(json.dumps([body["user_id"], key and key["key_id"]]), file=stream)
        if request.endpoint == "relay.enqueue_message" and response.status_code == 202:
            mode = inspect_payload()
            with Path("wire").open("a") as stream:
                print(mode, file=stream)
        return response

    with werkzeug_logging(logger), make_server("127.0.0.1", 0, app) as server:
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
