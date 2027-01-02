"""X3DH for one registered device. The two roles list their agreements in wire order."""

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from nso_contracts.responses import BundleResponse
from option import Err, Ok, Result

from nso_protocol.encrypted.device import SIGNED_ID, DeviceKeys
from nso_protocol.encrypted.packet import Setup
from nso_protocol.encrypted.primitives import derive, exchange, verify_prekey
from nso_protocol.encryption import EncryptionError


def _shared_secret(pairs: list[tuple[X25519PrivateKey, bytes]]) -> Result[bytes, EncryptionError]:
    material = b"\xff" * 32
    for private, public in pairs:
        shared = exchange(private, public)
        if shared.is_err:
            return Err(shared.unwrap_err())
        material += shared.unwrap()
    return Ok(derive(material, bytes(32), b"x3dh", 32))


def start(keys: DeviceKeys, bundle: BundleResponse) -> Result[tuple[Setup, bytes], EncryptionError]:
    verified = verify_prekey(bundle)
    if verified.is_err:
        return Err(verified.unwrap_err())
    ephemeral = X25519PrivateKey.generate()
    signed = bundle.signed_pre_key
    pairs = [
        (keys.identity, signed.public_key),
        (ephemeral, bundle.identity_key),
        (ephemeral, signed.public_key),
    ]
    one_time = bundle.one_time_pre_key
    if one_time is not None:
        if one_time.key_id == signed.key_id:
            return Err(EncryptionError.INVALID_STATE)
        pairs.append((ephemeral, one_time.public_key))
    secret = _shared_secret(pairs)
    if secret.is_err:
        return Err(secret.unwrap_err())
    setup = Setup(
        identity=keys.identity.public_key().public_bytes_raw(),
        signing=keys.signing.public_key().public_bytes_raw(),
        ephemeral=ephemeral.public_key().public_bytes_raw(),
        signed_id=signed.key_id,
        one_time_id=one_time.key_id if one_time else None,
    )
    return Ok((setup, secret.unwrap()))


def accept(keys: DeviceKeys, setup: Setup) -> Result[bytes, EncryptionError]:
    if setup.signed_id != SIGNED_ID:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    pairs = [
        (keys.signed, setup.identity),
        (keys.identity, setup.ephemeral),
        (keys.signed, setup.ephemeral),
    ]
    if setup.one_time_id is not None:
        private = dict(keys.one_time).get(setup.one_time_id)
        if private is None:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        pairs.append((private, setup.ephemeral))
    return _shared_secret(pairs)
