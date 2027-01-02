"""Client-only PKCS#8 identity material."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from nso_protocol.encrypted.identity import generate_identity


def test_generated_key_files_are_distinct_and_algorithm_specific() -> None:
    public_keys = set()
    for _ in range(2):
        identity = generate_identity()
        assert "PRIVATE KEY" not in repr(identity)
        agreement = load_pem_private_key(identity.agreement, password=None)
        signing = load_pem_private_key(identity.signing, password=None)
        assert isinstance(agreement, X25519PrivateKey)
        assert isinstance(signing, Ed25519PrivateKey)
        public_keys.add(agreement.public_key().public_bytes_raw())
        public_keys.add(signing.public_key().public_bytes_raw())
    assert len(public_keys) == 4
