"""Public Key Cryptosystem Module (RSA-3072 OAEP/PSS + Ephemeral ECDH P-256).

Provides asymmetric cryptographic operations aligned with RFC 8017 and NIST
SP 800-57 recommendations:
- **RSA-3072** (128-bit equivalent security level, public exponent ``e = 65537``)
- **RSA-OAEP with SHA-256** for confidential encapsulation of symmetric session keys
- **RSA-PSS with SHA-256** (32-byte salt) for probabilistic digital signatures
- **Ephemeral ECDH on NIST P-256** to provide forward secrecy in Module 6's
  authenticated ``SecureChannel`` handshake
"""

from __future__ import annotations

from dataclasses import dataclass

from Crypto.Cipher import PKCS1_OAEP
from Crypto.Hash import SHA256
from Crypto.Protocol.DH import key_agreement
from Crypto.PublicKey import ECC, RSA
from Crypto.Signature import pss

from secure_comm_suite.exceptions import (
    DecryptionError,
    SignatureVerificationError,
    ValidationError,
)

MIN_RSA_BITS: int = 3072
RSA_EXPONENT: int = 65537
PSS_SALT_BYTES: int = 32
ECDH_CURVE: str = "P-256"


@dataclass(frozen=True, slots=True)
class RSAKeyPair:
    """Serialized PEM pair holding an RSA-3072 private and public key."""

    private_key_pem: bytes
    public_key_pem: bytes
    key_bits: int


def _load_rsa_key(pem_data: bytes, *, require_private: bool = False) -> RSA.RsaKey:
    """Import and validate an RSA PEM key with strict minimum modulus size."""
    if not isinstance(pem_data, (bytes, bytearray)):
        raise ValidationError("RSA PEM key must be bytes or bytearray")
    try:
        key = RSA.import_key(bytes(pem_data))
    except (ValueError, IndexError, TypeError) as exc:
        raise ValidationError("Invalid RSA key format") from exc

    if key.size_in_bits() < MIN_RSA_BITS:
        raise ValidationError(
            f"RSA key size {key.size_in_bits()} bits is below required {MIN_RSA_BITS} bits"
        )
    if require_private and not key.has_private():
        raise ValidationError("Private RSA key is required for this operation")
    return key


def generate_rsa_keypair(bits: int = MIN_RSA_BITS) -> RSAKeyPair:
    """Generate an RSA keypair enforcing at least 3072-bit modulus strength.

    Args:
        bits: RSA modulus bit-length. Must be ``>= 3072`` (defaults to ``3072``).

    Returns:
        An :class:`RSAKeyPair` containing PKCS#8 private PEM and SubjectPublicKeyInfo
        public PEM bytes.
    """
    if bits < MIN_RSA_BITS:
        raise ValidationError(f"RSA key size must be at least {MIN_RSA_BITS} bits")
    key = RSA.generate(bits, e=RSA_EXPONENT)
    private_pem = key.export_key(format="PEM", pkcs=8)
    public_pem = key.public_key().export_key(format="PEM")
    return RSAKeyPair(
        private_key_pem=private_pem,
        public_key_pem=public_pem,
        key_bits=key.size_in_bits(),
    )


def extract_public_key_pem(private_key_pem: bytes) -> bytes:
    """Derive the public key PEM from a validated RSA-3072 private key PEM."""
    priv = _load_rsa_key(private_key_pem, require_private=True)
    return priv.public_key().export_key(format="PEM")


def rsa_oaep_encrypt(
    public_key_pem: bytes,
    plaintext: bytes,
    label: bytes = b"",
) -> bytes:
    """Encrypt short data (e.g., an AES session key) using RSA-3072 OAEP-SHA256.

    Args:
        public_key_pem: Recipient's RSA-3072 public key in PEM format.
        plaintext: Bytes to encrypt (bounded by OAEP payload capacity).
        label: Optional domain separation label bound to the OAEP hash.

    Returns:
        384-byte ciphertext for a 3072-bit key.
    """
    if not isinstance(plaintext, (bytes, bytearray)) or not plaintext:
        raise ValidationError("RSA-OAEP plaintext must be non-empty bytes")
    if not isinstance(label, (bytes, bytearray)):
        raise ValidationError("RSA-OAEP label must be bytes")
    pub_key = _load_rsa_key(public_key_pem, require_private=False)
    cipher = PKCS1_OAEP.new(pub_key, hashAlgo=SHA256, label=bytes(label))
    try:
        return cipher.encrypt(bytes(plaintext))
    except ValueError as exc:
        raise ValidationError("Plaintext exceeds RSA-OAEP maximum payload length") from exc


def rsa_oaep_decrypt(
    private_key_pem: bytes,
    ciphertext: bytes,
    label: bytes = b"",
) -> bytes:
    """Decrypt ciphertext produced by :func:`rsa_oaep_encrypt`.

    Raises:
        DecryptionError: If decryption or OAEP integrity validation fails.
    """
    if not isinstance(ciphertext, (bytes, bytearray)) or not ciphertext:
        raise ValidationError("RSA-OAEP ciphertext must be non-empty bytes")
    if not isinstance(label, (bytes, bytearray)):
        raise ValidationError("RSA-OAEP label must be bytes")
    priv_key = _load_rsa_key(private_key_pem, require_private=True)
    cipher = PKCS1_OAEP.new(priv_key, hashAlgo=SHA256, label=bytes(label))
    try:
        return cipher.decrypt(bytes(ciphertext))
    except (ValueError, TypeError) as exc:
        raise DecryptionError("RSA-OAEP decryption failed") from exc


def rsa_pss_sign(private_key_pem: bytes, message: bytes) -> bytes:
    """Sign a message using RSA-3072 PSS with SHA-256 and a 32-byte salt."""
    if not isinstance(message, (bytes, bytearray)):
        raise ValidationError("Message to sign must be bytes or bytearray")
    priv_key = _load_rsa_key(private_key_pem, require_private=True)
    digest = SHA256.new(bytes(message))
    signer = pss.new(priv_key, salt_bytes=PSS_SALT_BYTES)
    return signer.sign(digest)


def rsa_pss_verify(
    public_key_pem: bytes,
    message: bytes,
    signature: bytes,
) -> bool:
    """Verify an RSA-3072 PSS-SHA256 signature.

    Returns ``True`` if authentic, or ``False`` if invalid or malformed.
    """
    if not isinstance(message, (bytes, bytearray)) or not isinstance(signature, (bytes, bytearray)):
        raise ValidationError("Message and signature must be bytes or bytearray")
    pub_key = _load_rsa_key(public_key_pem, require_private=False)
    digest = SHA256.new(bytes(message))
    verifier = pss.new(pub_key, salt_bytes=PSS_SALT_BYTES)
    try:
        verifier.verify(digest, bytes(signature))
        return True
    except (ValueError, TypeError):
        return False


def rsa_pss_verify_strict(
    public_key_pem: bytes,
    message: bytes,
    signature: bytes,
) -> None:
    """Verify an RSA-PSS signature and raise :class:`SignatureVerificationError` on failure."""
    if not rsa_pss_verify(public_key_pem, message, signature):
        raise SignatureVerificationError("RSA-PSS signature verification failed")


def generate_ephemeral_ecdh_keypair() -> tuple[bytes, bytes]:
    """Generate an ephemeral NIST P-256 ECC keypair encoded in DER format.

    Returns:
        Tuple ``(private_key_der, public_key_der)``.
    """
    key = ECC.generate(curve=ECDH_CURVE)
    priv_der = key.export_key(format="DER")
    pub_der = key.public_key().export_key(format="DER")
    return priv_der, pub_der


def derive_ecdh_shared_secret(private_key_der: bytes, peer_public_key_der: bytes) -> bytes:
    """Compute a raw 32-byte ECDH shared secret ``Z`` on NIST P-256.

    Args:
        private_key_der: Local ephemeral ECC private key (DER).
        peer_public_key_der: Remote ephemeral ECC public key (DER).

    Returns:
        32-byte shared secret input keying material for HKDF.
    """
    if not isinstance(private_key_der, (bytes, bytearray)) or not isinstance(
        peer_public_key_der, (bytes, bytearray)
    ):
        raise ValidationError("ECDH keys must be DER bytes")
    try:
        priv = ECC.import_key(bytes(private_key_der))
        peer_pub = ECC.import_key(bytes(peer_public_key_der))
        if priv.curve != f"NIST {ECDH_CURVE}" or peer_pub.curve != f"NIST {ECDH_CURVE}":
            raise ValidationError("ECDH curve mismatch; expected NIST P-256")
        if peer_pub.has_private():
            raise ValidationError("Peer ephemeral key must not be a private key")
        return key_agreement(static_priv=priv, static_pub=peer_pub, kdf=lambda x: x)
    except ValidationError:
        raise
    except (ValueError, TypeError, KeyError) as exc:
        raise ValidationError("Failed to derive ECDH shared secret") from exc
