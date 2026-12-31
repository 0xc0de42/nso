"""Bootstrap checks for the relay's health endpoint."""

import asyncio

import httpx

from nso_server.main import app


def test_health() -> None:
    async def check() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")
            assert response.status_code == 200
            assert response.json() == {"status": "ok"}

    asyncio.run(check())
