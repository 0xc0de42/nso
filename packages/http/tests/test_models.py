from dataclasses import FrozenInstanceError
from http import HTTPMethod

import pytest
from nso_http.models import HttpPolicy, HttpRequest, HttpResponse


def test_request_snapshots_headers_and_hides_payload() -> None:
    headers = [("Authorization", "private-marker")]
    request = HttpRequest(
        method=HTTPMethod.POST,
        url="http://localhost/private-marker",
        headers=headers,  # type: ignore[arg-type]
        body=b"private-marker",
    )
    headers.clear()
    assert request.headers == (("Authorization", "private-marker"),)
    assert "private-marker" not in repr(request)
    assert not hasattr(request, "__dict__")
    with pytest.raises(FrozenInstanceError):
        request.body = b"changed"  # type: ignore[misc]


def test_response_hides_body_and_headers() -> None:
    response = HttpResponse(200, (("Set-Cookie", "private-marker"),), b"private-marker")
    assert "private-marker" not in repr(response)


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_timeout(timeout: float) -> None:
    with pytest.raises(ValueError):
        HttpPolicy(timeout_seconds=timeout, max_response_bytes=100)


@pytest.mark.parametrize("limit", [0, -1, True])
def test_invalid_response_limit(limit: int) -> None:
    with pytest.raises(ValueError):
        HttpPolicy(timeout_seconds=1, max_response_bytes=limit)
