import json
from collections.abc import Iterator
from http import HTTPMethod

import httpx
import pytest
from nso_http import HttpErrorCode, HttpPolicy, HttpRequest, HttpResponse, HttpxClient, decode_json


def test_success_preserves_request_and_response() -> None:
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(201, headers={"x-receipt": "yes"}, content=b'{"ok":true}')

    with HttpxClient(HttpPolicy(2, 1024), transport=httpx.MockTransport(respond)) as client:
        result = client.send(HttpRequest(HTTPMethod.POST, "http://relay/v1/devices", (), b"data"))
    response = result.unwrap()
    assert response.status_code == 201
    assert ("x-receipt", "yes") in response.headers
    assert decode_json(response).unwrap() == {"ok": True}
    assert len(calls) == 1
    assert calls[0].method == "POST"
    assert calls[0].content == b"data"
    assert calls[0].extensions["timeout"]["read"] == 2
    assert client.send(HttpRequest(HTTPMethod.GET, "http://relay")).unwrap_err().code == (
        HttpErrorCode.CLOSED
    )


@pytest.mark.parametrize("status", [301, 302, 307, 308, 400, 404, 429, 500, 503])
def test_status_failure_never_retries_or_redirects(status: int) -> None:
    calls = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status, headers={"Location": "http://relay/next"}, content=b"secret")

    with HttpxClient(HttpPolicy(1, 100), transport=httpx.MockTransport(respond)) as client:
        error = client.send(HttpRequest(HTTPMethod.POST, "http://relay/messages")).unwrap_err()
    assert calls == 1
    assert error.code == HttpErrorCode.STATUS
    assert error.status_code == status
    assert error.request_may_have_been_sent
    assert "secret" not in repr(error)


@pytest.mark.parametrize("kind", [httpx.ReadTimeout, httpx.ConnectError, httpx.ReadError])
def test_transport_failure_is_safe_and_single_attempt(kind: type[httpx.TransportError]) -> None:
    calls = 0

    def fail(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise kind("private-marker", request=request)

    with HttpxClient(HttpPolicy(1, 100), transport=httpx.MockTransport(fail)) as client:
        error = client.send(
            HttpRequest(HTTPMethod.POST, "http://relay/private-marker")
        ).unwrap_err()
    assert calls == 1
    assert error.request_may_have_been_sent
    assert error.code == (
        HttpErrorCode.TIMEOUT if kind is httpx.ReadTimeout else HttpErrorCode.TRANSPORT
    )
    assert "private-marker" not in repr(error)


class BodyStream(httpx.SyncByteStream):
    def __init__(self, chunks: tuple[bytes, ...], *, fail: bool = False) -> None:
        self.chunks = chunks
        self.closed = False
        self.fail = fail

    def __iter__(self) -> Iterator[bytes]:
        yield from self.chunks
        if self.fail:
            raise httpx.ReadError("private-marker")

    def close(self) -> None:
        self.closed = True


@pytest.mark.parametrize("status", [200, 500])
@pytest.mark.parametrize("size", [5, 6])
def test_stream_limit_and_cleanup(status: int, size: int) -> None:
    stream = BodyStream((b"abc", b"def"[: size - 3]))
    transport = httpx.MockTransport(lambda request: httpx.Response(status, stream=stream))
    with HttpxClient(HttpPolicy(1, 5), transport=transport) as client:
        result = client.send(HttpRequest(HTTPMethod.GET, "http://relay"))
    assert stream.closed
    if size > 5:
        assert result.unwrap_err().code == HttpErrorCode.RESPONSE_TOO_LARGE
    elif status == 200:
        assert result.unwrap().body == b"abcde"
    else:
        assert result.unwrap_err().code == HttpErrorCode.STATUS


def test_partial_read_failure_discards_body_and_closes_stream() -> None:
    stream = BodyStream((b"private-marker",), fail=True)
    transport = httpx.MockTransport(lambda request: httpx.Response(200, stream=stream))
    with HttpxClient(HttpPolicy(1, 100), transport=transport) as client:
        error = client.send(HttpRequest(HTTPMethod.GET, "http://relay")).unwrap_err()
    assert stream.closed
    assert error.code == HttpErrorCode.TRANSPORT
    assert "private-marker" not in repr(error)


@pytest.mark.parametrize("url", ["/relative", "file:///tmp/data", "http://[", "http://relay:bad"])
def test_invalid_url_never_dispatches(url: str) -> None:
    def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail("Invalid URL was dispatched")

    with HttpxClient(HttpPolicy(1, 100), transport=httpx.MockTransport(unexpected)) as client:
        error = client.send(HttpRequest(HTTPMethod.GET, url)).unwrap_err()
    assert error.code == HttpErrorCode.INVALID_REQUEST
    assert not error.request_may_have_been_sent


@pytest.mark.parametrize("body", [b"\xff", b"{", b"NaN", b'{"x": Infinity}', b"\x00"])
def test_bad_json_returns_safe_error(body: bytes) -> None:
    error = decode_json(HttpResponse(200, (), body)).unwrap_err()
    assert error.code == HttpErrorCode.INVALID_JSON


@pytest.mark.parametrize("value", [{"text": "hello"}, [1, 2], None, True, "hello"])
def test_valid_json(value: object) -> None:
    assert decode_json(HttpResponse(200, (), json.dumps(value).encode())).unwrap() == value


def test_unexpected_programming_error_propagates() -> None:
    def broken(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("programming error")

    with (
        HttpxClient(HttpPolicy(1, 100), transport=httpx.MockTransport(broken)) as client,
        pytest.raises(RuntimeError) as error,
    ):
        client.send(HttpRequest(HTTPMethod.GET, "http://relay"))
    assert str(error.value) == "programming error"


def test_decoded_compressed_body_obeys_limit() -> None:
    import gzip

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200, headers={"Content-Encoding": "gzip"}, content=gzip.compress(b"x" * 100)
        )
    )
    with HttpxClient(HttpPolicy(1, 10), transport=transport) as client:
        assert client.send(HttpRequest(HTTPMethod.GET, "http://relay")).unwrap_err().code == (
            HttpErrorCode.RESPONSE_TOO_LARGE
        )


@pytest.mark.parametrize("status", [307, 409, 503])
def test_opt_in_only_exposes_bounded_client_errors(status: int) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(status, content=b"private-marker"))
    request = HttpRequest(HTTPMethod.POST, "http://relay", return_client_errors=True)
    with HttpxClient(HttpPolicy(1, 100), transport=transport) as client:
        result = client.send(request)
        if status == 409:
            assert result.unwrap().body == b"private-marker"
            assert "private-marker" not in repr(result.unwrap())
        else:
            assert result.unwrap_err().code == HttpErrorCode.STATUS
    with HttpxClient(HttpPolicy(1, 5), transport=transport) as client:
        assert client.send(request).unwrap_err().code == HttpErrorCode.RESPONSE_TOO_LARGE
