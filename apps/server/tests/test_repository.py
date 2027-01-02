"""Behavior required of each relay storage adapter."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from nso_contracts.requests import MessageEnvelope, RegisterDevice
from nso_contracts.shared import PublicPreKey, SignedPreKey
from nso_server.repository import (
    ClaimedBundle,
    InMemoryRelayRepository,
    RelayRepository,
    RepositoryError,
)


@pytest.fixture
def repository() -> RelayRepository:
    return InMemoryRelayRepository(max_mailbox_size=10)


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
    device = repository.register_device(request).unwrap()
    envelope = message(device)
    repository.enqueue_message(envelope).unwrap()
    first = repository.claim_bundle("bob").unwrap()
    assert repository.register_device(request).unwrap_err() == RepositoryError.DUPLICATE_USER
    second = repository.claim_bundle("bob").unwrap()
    assert (first.one_time_pre_key, second.one_time_pre_key) == request.one_time_pre_keys
    exhausted = repository.claim_bundle("bob").unwrap()
    assert exhausted.one_time_pre_key is None
    assert exhausted.device_id == device
    assert exhausted.bundle.identity_key == request.identity_key
    assert exhausted.bundle.signing_key == request.signing_key
    assert exhausted.bundle.signed_pre_key == request.signed_pre_key
    assert repository.drain_messages("bob").unwrap() == (envelope,)


def test_invalid_addresses_do_not_mutate_queues(repository: RelayRepository) -> None:
    alice = repository.register_device(registration("alice")).unwrap()
    bob = repository.register_device(registration("bob")).unwrap()
    assert alice != bob
    assert repository.claim_bundle("Bob").unwrap_err() == RepositoryError.UNKNOWN_USER
    assert repository.drain_messages("Bob").unwrap_err() == RepositoryError.UNKNOWN_USER
    for envelope, expected in (
        (message(bob, sender="missing"), RepositoryError.UNKNOWN_USER),
        (message(bob, recipient="missing"), RepositoryError.UNKNOWN_USER),
        (message(uuid4()), RepositoryError.UNKNOWN_DEVICE),
        (message(alice), RepositoryError.DEVICE_MISMATCH),
    ):
        assert repository.enqueue_message(envelope).unwrap_err() == expected
    assert repository.drain_messages("alice").unwrap() == ()
    assert repository.drain_messages("bob").unwrap() == ()


def test_fifo_and_recipient_isolation(repository: RelayRepository) -> None:
    repository.register_device(registration("alice")).unwrap()
    bob = repository.register_device(registration("bob")).unwrap()
    batch = (message(bob), message(bob))
    for envelope in batch:
        assert repository.enqueue_message(envelope).unwrap() == envelope.message_id
    assert repository.drain_messages("alice").unwrap() == ()
    assert repository.drain_messages("bob").unwrap() == batch
    assert repository.drain_messages("bob").unwrap() == ()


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
    bob = repository.register_device(registration("bob")).unwrap()
    batch = (message(bob), message(bob))
    for envelope in batch:
        repository.enqueue_message(envelope).unwrap()
    late = message(bob)
    start = Barrier(3, timeout=5)

    def drain() -> tuple[MessageEnvelope, ...]:
        start.wait()
        return repository.drain_messages("bob").unwrap()

    with ThreadPoolExecutor(max_workers=2) as pool:
        drains = [pool.submit(drain) for _ in range(2)]
        start.wait()
        repository.enqueue_message(late).unwrap()
    batches = [future.result() for future in drains]
    batches.append(repository.drain_messages("bob").unwrap())
    assert any(items[:2] == batch for items in batches[:2])
    assert sorted(item.message_id for items in batches for item in items) == sorted(
        item.message_id for item in (*batch, late)
    )


def test_memory_claim_allows_registration_and_drains() -> None:
    repo = InMemoryRelayRepository(max_mailbox_size=10)
    repo.register_device(registration("bob")).unwrap()
    claiming = Event()
    resume = Event()

    def pause_claim(**kwargs: Any) -> ClaimedBundle:
        claiming.set()
        assert resume.wait(timeout=10)
        return ClaimedBundle(**kwargs)

    with (
        patch("nso_server.repository.memory.ClaimedBundle", side_effect=pause_claim),
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        pending = pool.submit(repo.claim_bundle, "bob")
        try:
            assert claiming.wait(timeout=5)
            drain = pool.submit(repo.drain_messages, "bob")
            assert drain.result(timeout=3).unwrap() == ()
            register = pool.submit(repo.register_device, registration("alice"))
            assert isinstance(register.result(timeout=3).unwrap(), UUID)
        finally:
            resume.set()
        assert pending.result(timeout=5).unwrap().one_time_pre_key is not None


def test_last_mailbox_slot_is_atomic() -> None:
    repo = InMemoryRelayRepository(max_mailbox_size=1)
    repo.register_device(registration("alice")).unwrap()
    bob = repo.register_device(registration("bob")).unwrap()
    start = Barrier(2, timeout=5)

    def send(envelope: MessageEnvelope) -> UUID | RepositoryError:
        start.wait()
        result = repo.enqueue_message(envelope)
        return result.unwrap() if result.is_ok else result.unwrap_err()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(send, (message(bob), message(bob))))
    (queued,) = repo.drain_messages("bob").unwrap()
    assert set(results) == {queued.message_id, RepositoryError.MAILBOX_FULL}
    repo.enqueue_message(message(bob)).unwrap()


def test_concurrent_bounded_drains_do_not_overlap(repository: RelayRepository) -> None:
    repository.register_device(registration("alice")).unwrap()
    request = registration("bob").model_copy(update={"max_response_bytes": 1024})
    bob = repository.register_device(request).unwrap()
    messages = [message(bob).model_copy(update={"payload": bytes(500)}) for _ in range(3)]
    for item in messages:
        repository.enqueue_message(item).unwrap()
    start = Barrier(2, timeout=5)

    def drain(_: int) -> UUID:
        start.wait()
        (item,) = repository.drain_messages("bob").unwrap()
        return item.message_id

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert set(pool.map(drain, range(2))) == {item.message_id for item in messages[:2]}
    assert repository.drain_messages("bob").unwrap() == (messages[2],)
