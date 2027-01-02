"""Synthetic protocol fixtures for local integration tests."""

from dataclasses import FrozenInstanceError

import pytest
from nso_contracts.requests import RegisterDevice
from nso_protocol.encryption import MessageEncryption
from nso_protocol.keys import KeyBundleGenerator
from nso_protocol.plain import PlainEncryption, PlainKeyBundleGenerator


@pytest.mark.parametrize("payload", [b"", bytes(range(256)), "Hello 🐍".encode()])
def test_plain_preserves_bytes_without_authenticating_context(payload: bytes) -> None:
    encryption: MessageEncryption = PlainEncryption()
    for context in (b"alice", b"bob"):
        assert encryption.encrypt(payload, context=context).unwrap() == payload
        assert encryption.decrypt(payload, context=context).unwrap() == payload


@pytest.mark.parametrize("size", [1, 3, 1000])
def test_public_bundle_can_be_registered_by_the_caller(size: int) -> None:
    generator: KeyBundleGenerator = PlainKeyBundleGenerator(batch_size=size)
    bundle = generator.generate().unwrap()
    assert set(bundle.model_dump()) == {
        "identity_key",
        "signing_key",
        "signed_pre_key",
        "one_time_pre_keys",
    }
    assert len(bundle.identity_key) == len(bundle.signing_key) == 32
    assert bundle.signed_pre_key.key_id == 1
    assert len(bundle.signed_pre_key.public_key) == 32
    assert len(bundle.signed_pre_key.signature) == 64
    assert isinstance(bundle.one_time_pre_keys, tuple)
    assert [key.key_id for key in bundle.one_time_pre_keys] == list(range(2, size + 2))
    assert all(len(key.public_key) == 32 for key in bundle.one_time_pre_keys)

    request = RegisterDevice(user_id="alice", **bundle.model_dump())
    assert RegisterDevice.model_validate_json(request.model_dump_json()) == request


def test_generation_refreshes_all_material_and_restarts_ids() -> None:
    generator = PlainKeyBundleGenerator(batch_size=3)
    first = generator.generate().unwrap()
    second = generator.generate().unwrap()
    material = [
        value
        for bundle in (first, second)
        for value in (
            bundle.identity_key,
            bundle.signing_key,
            bundle.signed_pre_key.public_key,
            *(key.public_key for key in bundle.one_time_pre_keys),
        )
    ]
    assert len(set(material)) == len(material)
    assert first.signed_pre_key.signature != second.signed_pre_key.signature
    assert [key.key_id for key in second.one_time_pre_keys] == [2, 3, 4]


@pytest.mark.parametrize("size", [0, -1, True, False, 1.5, "2", None])
def test_rejects_invalid_batch_size_at_construction(size: int) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        PlainKeyBundleGenerator(batch_size=size)


def test_generator_configuration_is_frozen() -> None:
    generator = PlainKeyBundleGenerator(batch_size=1)
    with pytest.raises(FrozenInstanceError):
        generator.batch_size = 2  # type: ignore[misc]
