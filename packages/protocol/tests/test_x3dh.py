import pytest

from nso_contracts.models import PreKeyBundle
from nso_protocol.crypto import ProtocolError
from nso_protocol.keys import DeviceKeys
from nso_protocol.x3dh import initiate, respond


def bundle_for(keys: DeviceKeys) -> PreKeyBundle:
    registration = keys.registration("bob")
    return PreKeyBundle(
        identity=registration.identity,
        signed_prekey=registration.signed_prekey,
        one_time_prekey=next(iter(registration.one_time_prekeys), None),
    )


@pytest.mark.parametrize("prekeys", [0, 1])
def test_x3dh_agreement_with_and_without_one_time_prekey(prekeys: int) -> None:
    alice = DeviceKeys.generate()
    bob = DeviceKeys.generate(prekeys)
    bundle = bundle_for(bob)
    shared, setup = initiate(alice, bundle)
    assert len(shared) == 32
    assert shared == respond(bob, setup)
    assert (setup.one_time_prekey_id is not None) == bool(prekeys)
    other_shared, other_setup = initiate(alice, bundle)
    assert shared != other_shared
    assert setup.ephemeral != other_setup.ephemeral


def test_reject_invalid_signed_prekey() -> None:
    alice = DeviceKeys.generate(0)
    bundle = bundle_for(DeviceKeys.generate(1))
    tampered = bundle.model_copy(
        update={"signed_prekey": bundle.signed_prekey.model_copy(update={"signature": "00" * 64})}
    )
    with pytest.raises(ProtocolError, match="invalid signed prekey signature"):
        initiate(alice, tampered)


def test_reject_unknown_one_time_prekey() -> None:
    alice = DeviceKeys.generate(0)
    bob = DeviceKeys.generate(1)
    _, setup = initiate(alice, bundle_for(bob))
    with pytest.raises(ProtocolError, match="unknown or already consumed"):
        respond(bob, setup.model_copy(update={"one_time_prekey_id": 2}))
