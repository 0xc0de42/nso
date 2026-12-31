import asyncio

import httpx
import pytest

from nso_client.client import ChatClient, ReceivedMessage, RejectedMessage
from nso_client.transport import HttpRelay
from nso_contracts.models import Envelope
from nso_protocol.keys import DeviceKeys
from nso_server.main import create_app
from nso_server.relay import Relay


@pytest.mark.parametrize("one_time_prekeys", [0, 1])
def test_real_http_round_trip_and_followup_messages(one_time_prekeys: int) -> None:
    async def check() -> None:
        relay = Relay()
        app = create_app(relay)
        wire: list[Envelope] = []

        async def capture(request: httpx.Request) -> None:
            if request.url.path == "/messages":
                assert b"secret message" not in request.content
                wire.append(Envelope.model_validate_json(request.content))

        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                event_hooks={"request": [capture]},
            ) as alice_http,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
                event_hooks={"request": [capture]},
            ) as bob_http,
        ):
            alice = ChatClient("alice", DeviceKeys.generate(1), HttpRelay(alice_http))
            bob_keys = DeviceKeys.generate(one_time_prekeys)
            bob = ChatClient("bob", bob_keys, HttpRelay(bob_http))
            await alice.register()
            await bob.register()

            # Bob does not need to poll or do any session work before Alice sends.
            await alice.send("bob", "secret message 1")
            await alice.send("bob", "secret message 2")
            assert await bob.poll() == (
                ReceivedMessage("alice", "secret message 1"),
                ReceivedMessage("alice", "secret message 2"),
            )
            assert await bob.poll() == ()
            assert not bob_keys.one_time_prekeys
            await bob.send("alice", "secret message reply")
            assert await alice.poll() == (ReceivedMessage("bob", "secret message reply"),)
            await alice.send("bob", "secret message 3")
            assert await bob.poll() == (ReceivedMessage("alice", "secret message 3"),)
            assert len(wire) == 4
            assert wire[0].context.setup is not None
            assert all(envelope.context.setup is None for envelope in wire[1:])
            assert wire[0].context.ratchet.public == wire[1].context.ratchet.public
            assert wire[3].context.ratchet.public != wire[0].context.ratchet.public
            assert len({envelope.ciphertext for envelope in wire}) == 4

    asyncio.run(check())


def test_tampered_initial_message_does_not_consume_private_prekey_or_session() -> None:
    async def check() -> None:
        relay = Relay()
        app = create_app(relay)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as http:
            alice = ChatClient("alice", DeviceKeys.generate(1), HttpRelay(http))
            bob_keys = DeviceKeys.generate(1)
            bob = ChatClient("bob", bob_keys, HttpRelay(http))
            await alice.register()
            await bob.register()
            await alice.send("bob", "hello")
            (original,) = relay.poll("bob")

            relay.submit(original.model_copy(update={"tag": "00" * 32}))
            (rejected,) = await bob.poll()
            assert isinstance(rejected, RejectedMessage)
            assert bob.status("alice") is None
            assert len(bob_keys.one_time_prekeys) == 1

            relay.submit(original)
            assert await bob.poll() == (ReceivedMessage("alice", "hello"),)
            assert not bob_keys.one_time_prekeys
            before = bob.status("alice")
            relay.submit(original)
            (replay,) = await bob.poll()
            assert isinstance(replay, RejectedMessage)
            assert bob.status("alice") == before

            await alice.send("bob", "next")
            (next_message,) = relay.poll("bob")
            relay.submit(next_message.model_copy(update={"tag": "00" * 32}))
            (invalid,) = await bob.poll()
            assert isinstance(invalid, RejectedMessage)
            assert bob.status("alice") == before
            relay.submit(next_message)
            assert await bob.poll() == (ReceivedMessage("alice", "next"),)

    asyncio.run(check())
