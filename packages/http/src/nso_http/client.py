"""Transport interface for application adapters."""

from typing import Protocol

from option import Result

from nso_http.models import HttpError, HttpRequest, HttpResponse


class HttpClient(Protocol):
    def send(self, request: HttpRequest) -> Result[HttpResponse, HttpError]:
        """Make at most one attempt, without following redirects."""
        ...
