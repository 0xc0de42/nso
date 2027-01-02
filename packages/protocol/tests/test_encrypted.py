"""Check public registration, authenticated setup and message primitives."""

from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from nso_contracts.responses import BundleResponse
from nso_protocol.encrypted import agreement
from nso_protocol.encrypted.device import DeviceKeys, create_device
from nso_protocol.encrypted.identity import IdentityFiles, generate_identity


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
def test_setup(exhausted: bool) -> None:
    a, b = device(), device()
    bundle = claim(b, exhausted=exhausted)
    setup, secret = agreement.start(a, bundle).unwrap()
    check_key(agreement.accept(b, setup).unwrap() == secret)
    assert agreement.accept(b, setup.model_copy(update={"one_time_id": 999})).is_err


def test_reject_bad_prekey_or_signature_before_session() -> None:
    a, b = device(), device()
    valid = claim(b)
    for changes in ({"signature": bytes(64)}, {"public_key": bytes(32)}):
        bad = valid.signed_pre_key.model_copy(update=changes)
        assert agreement.start(a, valid.model_copy(update={"signed_pre_key": bad})).is_err
    for field in ("signing_key", "identity_key"):
        assert agreement.start(a, valid.model_copy(update={field: bytes(32)})).is_err


def test_independent_setup_key_derivation() -> None:
    """Check ordering and domain labels independently of the two session roles."""
    from hashlib import sha256
    from hmac import digest

    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

    a, b = device(), device()
    bundle = claim(b)
    setup, shared = agreement.start(a, bundle).unwrap()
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
    check_key(shared == secret)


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


def test_protocol_does_not_catch_unexpected_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:

    def unexpected(public: bytes) -> None:
        raise RuntimeError("unexpected")

    a, b = device(), device()
    monkeypatch.setattr(Ed25519PublicKey, "from_public_bytes", unexpected)
    with pytest.raises(RuntimeError, match="unexpected"):
        agreement.start(a, claim(b))
