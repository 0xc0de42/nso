import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from nso_protocol.crypto import ProtocolError, chain_step, public_hex, seal, unseal
from nso_protocol.ratchet import Ratchet


def test_chain_derives_distinct_message_keys_and_authenticates() -> None:
    next_chain, first = chain_step(bytes(32))
    _, second = chain_step(next_chain)
    assert first != second
    assert first.encryption != first.authentication
    ciphertext, tag = seal(first, b"hello", b"header")
    assert unseal(first, ciphertext, tag, b"header") == b"hello"
    with pytest.raises(ProtocolError, match="authentication"):
        unseal(first, ciphertext, tag, b"modified header")
    with pytest.raises(ProtocolError, match="authentication"):
        unseal(first, "00" * (len(ciphertext) // 2), tag, b"header")


def test_ratchet_direction_changes_and_in_order_delivery() -> None:
    bob_key = X25519PrivateKey.generate()
    shared = bytes(range(32))
    alice = Ratchet.initiator(shared, public_hex(bob_key))
    bob = Ratchet.responder(shared, bob_key)

    alice, first, mk1 = alice.send()
    alice, second, mk2 = alice.send()
    assert first.public == second.public
    assert (first.number, second.number) == (0, 1)
    assert mk1 != mk2
    # Skipping the first envelope is out of scope and explicitly rejected.
    with pytest.raises(ProtocolError):
        bob.receive(second)
    bob, bob_mk1 = bob.receive(first)
    bob, bob_mk2 = bob.receive(second)
    assert (bob_mk1, bob_mk2) == (mk1, mk2)
    assert alice.send_chain == bob.receive_chain
    assert bob.dh_steps == 1
    with pytest.raises(ProtocolError):
        bob.receive(first)

    bob, reply, reply_key = bob.send()
    assert reply.public != first.public
    alice, received_reply_key = alice.receive(reply)
    assert received_reply_key == reply_key
    assert alice.receive_chain == bob.send_chain
    assert alice.send_chain != alice.receive_chain

    alice, next_msg, next_msg_key = alice.send()
    assert next_msg.public != first.public
    assert next_msg.previous_count == 2
    bob, received_next_key = bob.receive(next_msg)
    assert received_next_key == next_msg_key
    assert bob.dh_steps == 2
