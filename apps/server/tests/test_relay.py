import asyncio

import httpx

from nso_contracts.models import (
    Envelope,
    Identity,
    MessageContext,
    PreKey,
    RatchetHeader,
    Registration,
    SignedPreKey,
)
from nso_server.main import create_app


def registration(user: str, count: int) -> Registration:
    key = "12" * 32
    return Registration(
        user=user,
        identity=Identity(agreement=key, signing=key),
        signed_prekey=SignedPreKey(id=1, public=key, signature="ab" * 64),
        one_time_prekeys=tuple(
            PreKey(id=n, public=n.to_bytes(32, "big").hex()) for n in range(1, count + 1)
        ),
    )


def test_relay_register_allocate_prekeys_and_drain_fifo() -> None:
    async def check() -> None:
        app = create_app()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            for user, count in [("alice", 0), ("bob", 2)]:
                body = registration(user, count).model_dump(mode="json")
                assert (await http.post("/devices", json=body)).status_code == 201
                assert (await http.post("/devices", json=body)).status_code == 409

            # Concurrent bundle requests must never receive the same OPK.
            bundles = await asyncio.gather(*(http.post("/devices/bob/bundle") for _ in range(3)))
            assert all(response.status_code == 200 for response in bundles)
            opks = [response.json()["one_time_prekey"] for response in bundles]
            assert sorted(key["id"] for key in opks if key is not None) == [1, 2]
            assert opks.count(None) == 1
            assert (await http.post("/devices/unknown/bundle")).status_code == 404

            messages = [
                Envelope(
                    context=MessageContext(
                        sender="alice",
                        recipient="bob",
                        ratchet=RatchetHeader(public="12" * 32, previous_count=0, number=n),
                    ),
                    ciphertext="ac" * 16,
                    tag="ab" * 32,
                )
                for n in range(2)
            ]
            for message in messages:
                assert (
                    await http.post("/messages", json=message.model_dump(mode="json"))
                ).status_code == 202
            assert (await http.post("/devices/alice/inbox")).json() == []
            received = (await http.post("/devices/bob/inbox")).json()
            assert received == [message.model_dump(mode="json") for message in messages]
            assert (await http.post("/devices/bob/inbox")).json() == []

    asyncio.run(check())
