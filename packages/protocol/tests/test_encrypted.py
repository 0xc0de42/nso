"""Two client-owned snapshots exercise setup, authentication and both ratchets."""

from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from nso_contracts.responses import BundleResponse
from nso_protocol.encrypted.device import DeviceKeys, create_device
from nso_protocol.encrypted.identity import IdentityFiles, generate_identity
from nso_protocol.encrypted.packet import Packet
from nso_protocol.encrypted.session import initiate, open_envelope, seal


def check_key(condition: bool) -> None:
    """Keep pytest assertion rewriting from including secret bytes in CI output."""
    if not condition:
        pytest.fail("Key comparison failed")


def device() -> DeviceKeys:
    return create_device(generate_identity(), 3).unwrap()


def claim(keys: DeviceKeys, *, exhausted: bool = False) -> BundleResponse:
    bundle = keys.public_bundle()
    return BundleResponse(
        user_id="bob",
        device_id=uuid4(),
        **bundle.model_dump(exclude={"one_time_pre_keys"}),
        one_time_pre_key=None if exhausted else bundle.one_time_pre_keys[0],
    )


def test_public_projection_and_malformed_identity() -> None:
    identity = generate_identity()
    keys = create_device(identity, 3).unwrap()
    bundle = keys.public_bundle()
    assert [p.key_id for p in bundle.one_time_pre_keys] == [2, 3, 4]
    assert set(bundle.model_dump()) == {
        "identity_key",
        "signing_key",
        "signed_pre_key",
        "one_time_pre_keys",
    }
    check_key(bundle.identity_key == keys.identity.public_key().public_bytes_raw())
    check_key(bundle.signing_key == keys.signing.public_key().public_bytes_raw())
    check_key(bundle.signed_pre_key.public_key == keys.signed.public_key().public_bytes_raw())
    for published, (key_id, private) in zip(bundle.one_time_pre_keys, keys.one_time, strict=True):
        assert published.key_id == key_id
        check_key(published.public_key == private.public_key().public_bytes_raw())
    Ed25519PublicKey.from_public_bytes(bundle.signing_key).verify(
        bundle.signed_pre_key.signature, bundle.signed_pre_key.public_key
    )
    assert "PRIVATE KEY" not in repr(keys)
    assert create_device(IdentityFiles(identity.signing, identity.agreement), 1).is_err
    assert create_device(IdentityFiles(b"invalid", identity.signing), 1).is_err
    assert create_device(identity, 0).is_err


@pytest.mark.parametrize("exhausted", [False, True])
def test_ratchet_and_repeated_setup(exhausted: bool) -> None:
    a, b = device(), device()
    bundle = claim(b, exhausted=exhausted)
    alice, bob = a.address("alice", uuid4()), b.address("bob", bundle.device_id)
    initial = initiate(a, alice, bundle).unwrap()
    first = seal(initial, b"same")
    second = seal(first.session, b"same")
    a1 = Packet.model_validate_json(first.envelope.payload)
    a2 = Packet.model_validate_json(second.envelope.payload)
    assert a1.header.setup == a2.header.setup and a1.header.setup is not None
    assert a1.header.dh == a2.header.dh
    assert (a1.header.number, a2.header.number) == (0, 1)
    assert a1.ciphertext != a2.ciphertext
    assert initial.ratchet.sent == 0
    r1 = open_envelope(b, bob, None, first.envelope).unwrap()
    assert len(b.one_time) == 3
    assert len(r1.keys.one_time) == (3 if exhausted else 2)
    assert r1.plaintext == b"same"
    check_key(r1.session.ratchet.receiving == first.session.ratchet.sending)
    check_key(r1.session.ratchet.sending != first.session.ratchet.sending)
    assert open_envelope(r1.keys, bob, r1.session, first.envelope).is_err
    r2 = open_envelope(r1.keys, bob, r1.session, second.envelope).unwrap()
    assert r2.keys is r1.keys
    check_key(r2.session.ratchet.receiving == second.session.ratchet.sending)
    reply = seal(r2.session, b"reply")
    reply2 = seal(reply.session, b"again")
    b1 = Packet.model_validate_json(reply.envelope.payload)
    b2 = Packet.model_validate_json(reply2.envelope.payload)
    assert b1.header.setup is None
    assert b1.header.dh == b2.header.dh != bundle.signed_pre_key.public_key
    r3 = open_envelope(a, alice, second.session, reply.envelope).unwrap()
    check_key(r3.session.ratchet.receiving == reply.session.ratchet.sending)
    r4 = open_envelope(a, alice, r3.session, reply2.envelope).unwrap()
    again = seal(r4.session, b"back")
    a3 = Packet.model_validate_json(again.envelope.payload)
    assert a3.header.dh != a2.header.dh
    assert a3.header.number == 0 and a3.header.previous == 2
    assert a3.header.setup is None
    r5 = open_envelope(r2.keys, bob, reply2.session, again.envelope).unwrap()
    assert r5.plaintext == b"back"
    check_key(r5.session.ratchet.receiving == again.session.ratchet.sending)
    assert open_envelope(r5.keys, bob, r5.session, first.envelope).is_err


def test_reject_bad_prekey_or_signature_before_session() -> None:
    a, b = device(), device()
    alice = a.address("alice", uuid4())
    valid = claim(b)
    for changes in ({"signature": bytes(64)}, {"public_key": bytes(32)}):
        bad = valid.signed_pre_key.model_copy(update=changes)
        assert initiate(a, alice, valid.model_copy(update={"signed_pre_key": bad})).is_err
    for field in ("signing_key", "identity_key"):
        assert initiate(a, alice, valid.model_copy(update={field: bytes(32)})).is_err


def test_wrong_peer_modified_packet_and_counter_gap_release_nothing() -> None:
    a, b, eve = device(), device(), device()
    bundle = claim(b)
    alice, bob = a.address("alice", uuid4()), b.address("bob", bundle.device_id)
    session = initiate(a, alice, bundle).unwrap()
    message = seal(session, b"secret")
    envelope = message.envelope
    packet = Packet.model_validate_json(envelope.payload)
    assert packet.header.setup is not None
    assert open_envelope(eve, eve.address("bob", bundle.device_id), None, envelope).is_err
    assert open_envelope(b, bob, None, seal(message.session, b"gap").envelope).is_err
    for change in (
        {"message_id": uuid4()},
        {"sender_id": "eve"},
        {"recipient_id": "eve"},
        {"recipient_device_id": uuid4()},
        {"payload": b"bad"},
        {"payload": b" " + envelope.payload},
    ):
        assert open_envelope(b, bob, None, envelope.model_copy(update=change)).is_err
    for field in ("tag", "ciphertext"):
        data = getattr(packet, field)
        altered = packet.model_copy(update={field: bytes([data[0] ^ 1]) + data[1:]})
        bad = envelope.model_copy(update={"payload": altered.model_dump_json().encode()})
        assert open_envelope(b, bob, None, bad).is_err
    for header_change in (
        {"session_id": uuid4()},
        {"dh": bytes(32)},
        {"previous": 1},
        {"sender_device_id": uuid4()},
        {"setup": packet.header.setup.model_copy(update={"one_time_id": 999})},
        {"setup": packet.header.setup.model_copy(update={"signed_id": 999})},
        {"setup": packet.header.setup.model_copy(update={"identity": bundle.identity_key})},
    ):
        header = packet.header.model_copy(update=header_change)
        altered = packet.model_copy(update={"header": header})
        bad = envelope.model_copy(update={"payload": altered.model_dump_json().encode()})
        assert open_envelope(b, bob, None, bad).is_err
    assert len(b.one_time) == 3
    assert open_envelope(b, bob, None, envelope).unwrap().plaintext == b"secret"


def test_packet_rejects_wrong_version_and_invalid_field_sizes() -> None:
    import json
    from base64 import b64encode

    from nso_protocol.encrypted.packet import parse_packet

    a, b = device(), device()
    session = initiate(a, a.address("alice", uuid4()), claim(b)).unwrap()
    wire = seal(session, b"one").envelope.payload
    packet = json.loads(wire)
    for changed in (
        {**packet, "header": {**packet["header"], "version": 2}},
        {**packet, "header": {**packet["header"], "dh": "YQ=="}},
        {**packet, "ciphertext": b64encode(bytes(17)).decode("ascii")},
        {**packet, "tag": "YQ=="},
    ):
        encoded = json.dumps(changed, separators=(",", ":")).encode()
        assert parse_packet(encoded).is_err


def test_independent_root_and_message_expansion() -> None:
    """Check ordering and domain labels independently of the two session roles."""
    from hashlib import sha256
    from hmac import digest

    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
    from nso_protocol.encrypted.primitives import advance

    a, b = device(), device()
    bundle = claim(b)
    sender = initiate(a, a.address("alice", uuid4()), bundle).unwrap()
    setup = sender.outbound_setup
    assert setup is not None
    public = X25519PublicKey.from_public_bytes
    ephemeral = public(setup.ephemeral)
    material = b"\xff" * 32 + b.signed.exchange(public(setup.identity))
    material += b.identity.exchange(ephemeral) + b.signed.exchange(ephemeral)
    material += b.one_time[0][1].exchange(ephemeral)

    def expand(salt: bytes, data: bytes, info: bytes, count: int) -> bytes:
        key = digest(salt, data, sha256)
        result = block = b""
        for counter in range(1, count + 1):
            block = digest(key, block + info + bytes([counter]), sha256)
            result += block
        return result

    secret = expand(bytes(32), material, b"nso/v1/x3dh", 1)
    seed = b.signed.exchange(sender.ratchet.local.public_key())
    root_chain = expand(secret, seed, b"nso/v1/root", 2)
    chain = root_chain[32:]
    check_key(sender.ratchet.root == root_chain[:32])
    check_key(sender.ratchet.sending == chain)
    following, keys = advance(chain)
    check_key(following == digest(chain, b"\x02", sha256))
    expected = expand(bytes(32), digest(chain, b"\x01", sha256), b"nso/v1/message", 3)
    check_key(keys.encryption + keys.authentication + keys.iv == expected[:80])


def test_bad_authenticated_padding_is_a_typed_failure() -> None:
    from hashlib import sha256
    from hmac import digest

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from nso_protocol.encrypted.primitives import advance
    from nso_protocol.encryption import EncryptionError

    _, keys = advance(bytes(32))
    enc = Cipher(algorithms.AES256(keys.encryption), modes.CBC(keys.iv)).encryptor()
    invalid = enc.update(bytes(16)) + enc.finalize()
    tag = digest(keys.authentication, invalid, sha256)
    assert keys.decrypt(invalid, b"", tag).unwrap_err() is EncryptionError.AUTHENTICATION_FAILED


def test_rejection_of_simultaneous_initiation_and_wrong_session() -> None:
    a, b = device(), device()
    bundle = claim(b)
    alice, bob = a.address("alice", uuid4()), b.address("bob", bundle.device_id)
    outgoing = initiate(a, alice, bundle).unwrap()
    crossed = initiate(
        b, bob, claim(a).model_copy(update={"user_id": "alice", "device_id": alice.device_id})
    ).unwrap()
    first = seal(outgoing, b"hello")
    assert open_envelope(b, bob, crossed, first.envelope).is_err
    accepted = open_envelope(b, bob, None, first.envelope).unwrap()
    reply = seal(accepted.session, b"received")
    unrelated = initiate(a, alice, bundle).unwrap()
    assert open_envelope(a, alice, unrelated, reply.envelope).is_err
    assert open_envelope(a, alice, first.session, reply.envelope).is_ok


def test_protocol_does_not_catch_unexpected_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:

    def unexpected(public: bytes) -> None:
        raise RuntimeError("unexpected")

    a, b = device(), device()
    monkeypatch.setattr(Ed25519PublicKey, "from_public_bytes", unexpected)
    with pytest.raises(RuntimeError, match="unexpected"):
        initiate(a, a.address("alice", uuid4()), claim(b))


def test_unverified_new_ratchet_key_cannot_replace_a_working_session() -> None:
    a, b = device(), device()
    bundle = claim(b)
    alice, bob = a.address("alice", uuid4()), b.address("bob", bundle.device_id)
    first = seal(initiate(a, alice, bundle).unwrap(), b"a")
    accepted = open_envelope(b, bob, None, first.envelope).unwrap()
    response = seal(accepted.session, b"b")
    packet = Packet.model_validate_json(response.envelope.payload)
    for change in ({"dh": bundle.identity_key}, {"sender_device_id": uuid4()}, {"previous": 2}):
        header = packet.header.model_copy(update=change)
        wrong = packet.model_copy(update={"header": header}).model_dump_json().encode()
        forged = response.envelope.model_copy(update={"payload": wrong})
        assert open_envelope(a, alice, first.session, forged).is_err
    assert first.session.ratchet.receiving is None
    assert open_envelope(a, alice, first.session, response.envelope).unwrap().plaintext == b"b"
