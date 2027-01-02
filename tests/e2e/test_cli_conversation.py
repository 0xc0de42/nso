"""Drive real, independently configured CLI processes against one loopback relay."""

from uuid import UUID

import pytest

from .processes import Demo


def test_assignment_round_trip(demo: Demo) -> None:
    alice, bob = demo.start("alice", "bob")
    alice.send("bob", "A1 hello 🐍")
    bob.receive("alice: A1 hello 🐍")
    bob.receive()
    bob.send("alice", "B1 hi")
    alice.receive("bob: B1 hi")


def test_consecutive_sends_and_direction_changes(demo: Demo) -> None:
    alice, bob = demo.start("alice", "bob")
    ids = [alice.send("bob", text) for text in ("A1", "A2")]
    bob.receive("alice: A1", "alice: A2")
    ids.extend(bob.send("alice", text) for text in ("B1", "B2"))
    alice.receive("bob: B1", "bob: B2")
    ids.append(alice.send("bob", "A3"))
    bob.receive("alice: A3")
    assert len(set(ids)) == 5
    assert len(demo.claims("bob")) == 1
    assert len(demo.claims("alice")) == (0 if demo.encrypted else 1)


def test_five_interleaved_mailboxes(demo: Demo) -> None:
    alice, bob, carol, dave, eve = demo.start("alice", "bob", "carol", "dave", "eve")
    alice.send("bob", "AB1")
    alice.send("carol", "AC1")
    bob.send("dave", "BD1")
    carol.send("dave", "CD1")
    eve.receive()
    bob.receive("alice: AB1")
    carol.receive("alice: AC1")
    dave.receive("bob: BD1", "carol: CD1")
    bob.send("alice", "BA1")
    carol.send("alice", "CA1")
    dave.send("bob", "DB1")
    alice.receive("bob: BA1", "carol: CA1")
    alice.send("bob", "AB2")
    bob.receive("dave: DB1", "alice: AB2")
    for client in (alice, bob, carol, dave, eve):
        client.receive()


def test_exhaustion_keeps_directory_available(demo: Demo) -> None:
    alice, bob, carol, dave = demo.start("alice", "bob", "carol", "dave", batch=2)
    for peer in (alice, carol, dave):
        peer.send("bob", "hello")
    first, second, third = demo.claims("bob")
    assert first and second and first != second
    assert third is None
    bob.receive("alice: hello", "carol: hello", "dave: hello")
    bob.send("dave", "reply")
    dave.receive("bob: reply")


def test_unknown_peer_then_explicit_send(demo: Demo) -> None:
    (alice,) = demo.start("alice")
    assert not alice.command("send bob too-early")
    assert b"Unknown user." in alice.errors()
    (bob,) = demo.start("bob")
    assert isinstance(alice.send("bob", "later"), UUID)
    bob.receive("alice: later")
    bob.receive()


def test_eof_and_interrupted_startup(demo: Demo) -> None:
    (alice,) = demo.start("alice")
    alice.finish(eof=True)
    with pytest.raises(AssertionError, match="exited"):
        demo.launch(["-c", "pass"]).read_until(b"never")


def test_startup_timeout_reaps_child(demo: Demo) -> None:
    child = demo.launch(["-c", "input()"])
    with pytest.raises(AssertionError, match="timed out"):
        child.read_until(b"never", timeout=0.05)
    child.close()
    assert child.process.poll() is not None


def test_large_mailbox_keeps_remaining_messages(demo: Demo) -> None:
    alice, bob = demo.start("alice", "bob")
    # Each encoded envelope fits the 1 MB test profile. Two together exceed it in either mode.
    first, second = "a" * 400_000, "b" * 400_000
    alice.send("bob", first)
    alice.send("bob", second)
    bob.receive("alice: " + first)
    bob.receive("alice: " + second)
    bob.receive()
    bob.send("alice", "received both")
    alice.receive("bob: received both")
