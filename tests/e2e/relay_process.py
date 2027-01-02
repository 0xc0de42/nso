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


def main() -> None:
    logger = configure_logger(logging.Logger("test.relay"), "DEBUG")
    app = create_app(InMemoryRelayRepository(max_mailbox_size=20), logger)

    @app.after_request
    def observe(response: Response) -> Response:
        # Observe successful claims without consuming any additional keys.
        if request.endpoint == "relay.claim_bundle" and response.status_code == 200:
            body = response.get_json()
            key = body["one_time_pre_key"]
            with Path("claims").open("a") as stream:
                print(json.dumps([body["user_id"], key and key["key_id"]]), file=stream)
        if request.endpoint == "relay.enqueue_message" and response.status_code == 202:
            marker = b"nso-synthetic-"
            body = request.get_data()
            payload = b64decode(request.get_json()["payload"], validate=True)
            if marker in body or marker in payload:
                mode = "plain"
            else:
                packet = json.loads(payload)
                mode = "encrypted"
                if set(packet) != {"header", "ciphertext", "tag"} or marker in b64decode(
                    packet["ciphertext"], validate=True
                ):
                    mode = "unexpected"
            with Path("wire").open("a") as stream:
                print(mode, file=stream)
        return response

    with werkzeug_logging(logger), make_server("127.0.0.1", 0, app) as server:
        print(server.server_port, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
