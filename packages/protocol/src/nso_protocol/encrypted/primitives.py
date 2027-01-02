"""Primitive operations. Validate external inputs at the operation that consumes them."""

from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, hmac, padding
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from nso_contracts.responses import BundleResponse
from option import Err, Ok, Result

from nso_protocol.encryption import EncryptionError


def verify_prekey(bundle: BundleResponse) -> Result[None, EncryptionError]:
    signing = Ed25519PublicKey.from_public_bytes(bundle.signing_key)
    signed = bundle.signed_pre_key
    try:
        signing.verify(signed.signature, signed.public_key)
    except InvalidSignature:
        return Err(EncryptionError.AUTHENTICATION_FAILED)
    return Ok(None)


def exchange(private: X25519PrivateKey, public: bytes) -> Result[bytes, EncryptionError]:
    # Contract fields have fixed lengths. The backend can still reject a null shared key.
    remote = X25519PublicKey.from_public_bytes(public)
    try:
        return Ok(private.exchange(remote))
    except ValueError:
        return Err(EncryptionError.AUTHENTICATION_FAILED)


def derive(material: bytes, salt: bytes, purpose: bytes, length: int) -> bytes:
    return HKDF(
        algorithm=hashes.SHA256(), length=length, salt=salt, info=b"nso/v1/" + purpose
    ).derive(material)


def _mac(key: bytes, data: bytes) -> hmac.HMAC:
    digest = hmac.HMAC(key, hashes.SHA256())
    digest.update(data)
    return digest


@dataclass(frozen=True, slots=True, repr=False)
class MessageKeys:
    encryption: bytes
    authentication: bytes
    iv: bytes

    def _cipher(self) -> Cipher[modes.CBC]:
        return Cipher(algorithms.AES256(self.encryption), modes.CBC(self.iv))

    def encrypt(self, plaintext: bytes, context: bytes) -> tuple[bytes, bytes]:
        pad = padding.PKCS7(128).padder()
        padded = pad.update(plaintext) + pad.finalize()
        enc = self._cipher().encryptor()
        ciphertext = enc.update(padded) + enc.finalize()
        return ciphertext, _mac(self.authentication, context + ciphertext).finalize()

    def decrypt(
        self, ciphertext: bytes, context: bytes, tag: bytes
    ) -> Result[bytes, EncryptionError]:
        digest = _mac(self.authentication, context + ciphertext)
        try:
            digest.verify(tag)
        except InvalidSignature:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        dec = self._cipher().decryptor()
        padded = dec.update(ciphertext) + dec.finalize()
        unpad = padding.PKCS7(128).unpadder()
        prefix = unpad.update(padded)
        try:
            suffix = unpad.finalize()
        except ValueError:
            return Err(EncryptionError.AUTHENTICATION_FAILED)
        return Ok(prefix + suffix)


def advance(chain: bytes) -> tuple[bytes, MessageKeys]:
    """Consume one chain position. The next chain key never enters the message KDF."""
    seed = _mac(chain, b"\x01").finalize()
    next_chain = _mac(chain, b"\x02").finalize()
    block = derive(seed, bytes(32), b"message", 80)
    return next_chain, MessageKeys(block[:32], block[32:64], block[64:])
