from collections.abc import Iterator
from http import HTTPMethod
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from nso_http import HttpPolicy, HttpRequest, HttpxClient, decode_json


@pytest.fixture
def relay_url() -> Iterator[str]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            size = int(self.headers["Content-Length"])
            body = self.rfile.read(size)
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}"
        server.shutdown()
        thread.join(timeout=2)
        assert not thread.is_alive()


def test_real_http_round_trip(relay_url: str) -> None:
    with HttpxClient(HttpPolicy(timeout_seconds=2, max_response_bytes=1024)) as client:
        for number in range(2):
            request = HttpRequest(
                HTTPMethod.POST,
                f"{relay_url}/messages",
                (("Content-Type", "application/json"),),
                f'{{"number":{number}}}'.encode(),
            )
            response = client.send(request).unwrap()
            assert response.status_code == 202
            assert decode_json(response).unwrap() == {"number": number}
