"""Behavior required of each relay storage adapter."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from nso_contracts.errors import ErrorCode
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.responses import DrainResponse
from nso_contracts.shared import PublicPreKey, SignedPreKey
from nso_server.repository import InMemoryRelayRepository, RelayRepository


@pytest.fixture
def repository() -> RelayRepository:
    return InMemoryRelayRepository()


def registration(user: str) -> RegisterDevice:
    return RegisterDevice(
        user_id=user,
        identity_key=b"I" * 32,
        signing_key=b"S" * 32,
        signed_pre_key=SignedPreKey(key_id=1, public_key=b"P" * 32, signature=b"S" * 64),
        one_time_pre_keys=tuple(PublicPreKey(key_id=i, public_key=bytes([i]) * 32) for i in (2, 3)),
    )


def message(device: UUID, sender: str = "alice", recipient: str = "bob") -> MessageEnvelope:
    return MessageEnvelope(
        message_id=uuid4(),
        sender_id=sender,
        recipient_id=recipient,
        recipient_device_id=device,
        payload=b"\xff\x00",
    )


def test_duplicate_preserves_keys_and_mailbox(repository: RelayRepository) -> None:
    repository.register_device(registration("alice")).unwrap()
    request = registration("bob")
    device = repository.register_device(request).unwrap().device_id
    envelope = message(device)
    repository.enqueue_message(envelope).unwrap()
    first = repository.claim_bundle("bob").unwrap()
    assert repository.register_device(request).unwrap_err() == ErrorCode.DUPLICATE_USER
    second = repository.claim_bundle("bob").unwrap()
    assert (first.one_time_pre_key, second.one_time_pre_key) == request.one_time_pre_keys
    exhausted = repository.claim_bundle("bob").unwrap()
    assert exhausted.one_time_pre_key is None
    assert exhausted.device_id == device
    assert exhausted.identity_key == request.identity_key
    assert exhausted.signing_key == request.signing_key
    assert exhausted.signed_pre_key == request.signed_pre_key
    assert repository.drain_messages("bob").unwrap().messages == (envelope,)


def test_invalid_addresses_do_not_mutate_queues(repository: RelayRepository) -> None:
    alice = repository.register_device(registration("alice")).unwrap().device_id
    bob = repository.register_device(registration("bob")).unwrap().device_id
    assert alice != bob
    assert repository.claim_bundle("Bob").unwrap_err() == ErrorCode.UNKNOWN_USER
    assert repository.drain_messages("Bob").unwrap_err() == ErrorCode.UNKNOWN_USER
    for envelope, expected in (
        (message(bob, sender="missing"), ErrorCode.UNKNOWN_USER),
        (message(bob, recipient="missing"), ErrorCode.UNKNOWN_USER),
        (message(uuid4()), ErrorCode.UNKNOWN_DEVICE),
        (message(alice), ErrorCode.DEVICE_MISMATCH),
    ):
        assert repository.enqueue_message(envelope).unwrap_err() == expected
    assert repository.drain_messages("alice").unwrap().messages == ()
    assert repository.drain_messages("bob").unwrap().messages == ()


def test_fifo_and_recipient_isolation(repository: RelayRepository) -> None:
    repository.register_device(registration("alice")).unwrap()
    bob = repository.register_device(registration("bob")).unwrap().device_id
    batch = (message(bob), message(bob))
    for envelope in batch:
        assert repository.enqueue_message(envelope).unwrap().message_id == envelope.message_id
    assert repository.drain_messages("alice").unwrap().messages == ()
    assert repository.drain_messages("bob").unwrap().messages == batch
    assert repository.drain_messages("bob").unwrap().messages == ()


def test_concurrent_claims_consume_each_key_once(repository: RelayRepository) -> None:
    request = registration("bob")
    repository.register_device(request).unwrap()
    start = Barrier(6, timeout=5)

    def claim(_: int) -> int:
        start.wait()
        key = repository.claim_bundle("bob").unwrap().one_time_pre_key
        return key.key_id if key else 0

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sorted(pool.map(claim, range(6))) == [0, 0, 0, 0, 2, 3]


def test_concurrent_drains_and_enqueue(repository: RelayRepository) -> None:
    repository.register_device(registration("alice")).unwrap()
    bob = repository.register_device(registration("bob")).unwrap().device_id
    batch = (message(bob), message(bob))
    for envelope in batch:
        repository.enqueue_message(envelope).unwrap()
    late = message(bob)
    start = Barrier(3, timeout=5)

    def drain() -> tuple[MessageEnvelope, ...]:
        start.wait()
        return repository.drain_messages("bob").unwrap().messages

    with ThreadPoolExecutor(max_workers=2) as pool:
        drains = [pool.submit(drain) for _ in range(2)]
        start.wait()
        repository.enqueue_message(late).unwrap()
    batches = [future.result() for future in drains]
    batches.append(repository.drain_messages("bob").unwrap().messages)
    assert any(items[:2] == batch for items in batches[:2])
    assert sorted(item.message_id for items in batches for item in items) == sorted(
        item.message_id for item in (*batch, late)
    )


def test_memory_drain_allows_registration_and_claims() -> None:
    repo = InMemoryRelayRepository()
    repo.register_device(registration("bob")).unwrap()
    draining = Event()
    resume = Event()

    def pause_snapshot(*, messages: tuple[MessageEnvelope, ...]) -> DrainResponse:
        draining.set()
        assert resume.wait(timeout=10)
        return DrainResponse(messages=messages)

    with (
        patch("nso_server.repository.memory.DrainResponse", side_effect=pause_snapshot),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        drain = pool.submit(repo.drain_messages, "bob")
        try:
            assert draining.wait(timeout=5)
            claim = pool.submit(repo.claim_bundle, "bob")
            assert claim.result(timeout=3).unwrap().one_time_pre_key is not None
            register = pool.submit(repo.register_device, registration("alice"))
            assert register.result(timeout=3).unwrap().status == "registered"
        finally:
            resume.set()
        assert drain.result(timeout=5).unwrap().messages == ()
