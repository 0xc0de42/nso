"""Transport port and its HTTP adapter; messages are already encrypted here."""

from typing import Protocol

import httpx
from pydantic import TypeAdapter, ValidationError

from nso_contracts.models import Envelope, PreKeyBundle, Registration, UserId

_users = TypeAdapter(UserId)
_inbox = TypeAdapter(tuple[Envelope, ...])


class RelayClientError(RuntimeError):
    """An unusable relay response or network failure."""


class RelayPort(Protocol):
    async def register(self, registration: Registration) -> None: ...
    async def fetch_bundle(self, user: str) -> PreKeyBundle: ...
    async def submit(self, envelope: Envelope) -> None: ...
    async def poll(self, user: str) -> tuple[Envelope, ...]: ...


class HttpRelay:
    """Minimal HTTP implementation of the relay port."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def _post(self, path: str, payload: str | None = None) -> httpx.Response:
        try:
            response = await self._client.post(
                path, content=payload, headers={"Content-Type": "application/json"}
            )
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as exc:
            raise RelayClientError(f"relay returned HTTP {exc.response.status_code}") from exc
        except httpx.RequestError as exc:
            raise RelayClientError("relay unavailable") from exc

    async def register(self, registration: Registration) -> None:
        await self._post("/devices", registration.model_dump_json())

    async def fetch_bundle(self, user: str) -> PreKeyBundle:
        user = _users.validate_python(user)
        response = await self._post(f"/devices/{user}/bundle")
        try:
            return PreKeyBundle.model_validate_json(response.content)
        except ValidationError as exc:
            raise RelayClientError("invalid public key bundle") from exc

    async def submit(self, envelope: Envelope) -> None:
        await self._post("/messages", envelope.model_dump_json())

    async def poll(self, user: str) -> tuple[Envelope, ...]:
        user = _users.validate_python(user)
        response = await self._post(f"/devices/{user}/inbox")
        try:
            return _inbox.validate_json(response.content)
        except ValidationError as exc:
            raise RelayClientError("invalid message queue response") from exc
