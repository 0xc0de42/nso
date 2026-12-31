"""Thin wrappers over standard cryptographic primitives."""

import hmac
from dataclasses import dataclass, field

from cryptography.hazmat.primitives import hashes, padding
from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
    X25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MAX_MESSAGE_BYTES = 4096


class ProtocolError(ValueError):
    """A rejected cryptographic operation or invalid protocol transition."""


def public_hex(key: X25519PrivateKey) -> str:
    return key.public_key().public_bytes_raw().hex()


def dh(private: X25519PrivateKey, peer: str) -> bytes:
    try:
        return private.exchange(X25519PublicKey.from_public_bytes(bytes.fromhex(peer)))
    except ValueError as exc:
        raise ProtocolError("invalid DH public key") from exc


def hkdf(material: bytes, *, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(material)


def master_key(material: bytes) -> bytes:
    return hkdf(b"\xff" * 32 + material, salt=bytes(32), info=b"nso/x3dh/v1", length=32)


def root_step(root: bytes, secret: bytes) -> tuple[bytes, bytes]:
    expanded = hkdf(secret, salt=root, info=b"nso/root/v1", length=64)
    return expanded[:32], expanded[32:]


@dataclass(frozen=True, slots=True)
class MessageKey:
    """One message's 80-byte key material, with disjoint subkeys."""

    encryption: bytes = field(repr=False)
    authentication: bytes = field(repr=False)
    iv: bytes = field(repr=False)


def chain_step(chain: bytes) -> tuple[bytes, MessageKey]:
    seed = hmac.digest(chain, b"\x01", "sha256")
    next_chain = hmac.digest(chain, b"\x02", "sha256")
    expanded = hkdf(seed, salt=bytes(32), info=b"nso/message/v1", length=80)
    return next_chain, MessageKey(expanded[:32], expanded[32:64], expanded[64:])


def _authenticated_data(aad: bytes, ciphertext: bytes) -> bytes:
    return len(aad).to_bytes(8, "big") + aad + ciphertext


def seal(key: MessageKey, plaintext: bytes, aad: bytes) -> tuple[str, str]:
    if len(plaintext) > MAX_MESSAGE_BYTES:
        raise ProtocolError("message exceeds 4096 UTF-8 bytes")
    padder = padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    cipher = Cipher(algorithms.AES(key.encryption), modes.CBC(key.iv)).encryptor()
    ciphertext = cipher.update(padded) + cipher.finalize()
    tag = hmac.digest(key.authentication, _authenticated_data(aad, ciphertext), "sha256")
    return ciphertext.hex(), tag.hex()


def unseal(key: MessageKey, ciphertext: str, tag: str, aad: bytes) -> bytes:
    encrypted = bytes.fromhex(ciphertext)
    expected = hmac.digest(key.authentication, _authenticated_data(aad, encrypted), "sha256")
    # Authenticate the full header and ciphertext before attempting CBC decryption.
    if not hmac.compare_digest(expected, bytes.fromhex(tag)):
        raise ProtocolError("message authentication failed")
    try:
        cipher = Cipher(algorithms.AES(key.encryption), modes.CBC(key.iv)).decryptor()
        padded = cipher.update(encrypted) + cipher.finalize()
        unpadder = padding.PKCS7(128).unpadder()
        return unpadder.update(padded) + unpadder.finalize()
    except ValueError as exc:
        raise ProtocolError("invalid authenticated ciphertext") from exc
