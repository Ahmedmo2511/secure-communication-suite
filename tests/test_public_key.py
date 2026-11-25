"""Tests for Module 2 (public_key.py): RSA-3072 OAEP/PSS and ephemeral ECDH P-256."""

from __future__ import annotations

import pytest
from Crypto.PublicKey import RSA

from secure_comm_suite.exceptions import (
    DecryptionError,
    SignatureVerificationError,
    ValidationError,
)
from secure_comm_suite.public_key import (
    RSAKeyPair,
    derive_ecdh_shared_secret,
    extract_public_key_pem,
    generate_ephemeral_ecdh_keypair,
    generate_rsa_keypair,
    rsa_oaep_decrypt,
    rsa_oaep_encrypt,
    rsa_pss_sign,
    rsa_pss_verify,
    rsa_pss_verify_strict,
)


def test_rsa_keypair_is_3072_bits(alice_rsa: RSAKeyPair) -> None:
    assert alice_rsa.key_bits == 3072
    pub = RSA.import_key(alice_rsa.public_key_pem)
    assert pub.size_in_bits() == 3072
    assert extract_public_key_pem(alice_rsa.private_key_pem) == alice_rsa.public_key_pem

    with pytest.raises(ValidationError):
        generate_rsa_keypair(2048)


def test_rsa_oaep_session_key_wrap_unwrap_and_tamper(
    alice_rsa: RSAKeyPair,
    bob_rsa: RSAKeyPair,
) -> None:
    session_key = b"\x42" * 32
    label = b"session-wrap-v1"
    wrapped = rsa_oaep_encrypt(bob_rsa.public_key_pem, session_key, label=label)
    assert len(wrapped) == 384  # 3072 bits / 8
    assert rsa_oaep_decrypt(bob_rsa.private_key_pem, wrapped, label=label) == session_key

    # Wrong private key rejected
    with pytest.raises(DecryptionError):
        rsa_oaep_decrypt(alice_rsa.private_key_pem, wrapped, label=label)

    # Wrong label rejected
    with pytest.raises(DecryptionError):
        rsa_oaep_decrypt(bob_rsa.private_key_pem, wrapped, label=b"wrong-label")

    # 1-bit flip in ciphertext rejected
    tampered = bytearray(wrapped)
    tampered[10] ^= 0x01
    with pytest.raises(DecryptionError):
        rsa_oaep_decrypt(bob_rsa.private_key_pem, bytes(tampered), label=label)


def test_rsa_pss_probabilistic_signing_and_tamper(
    alice_rsa: RSAKeyPair,
    bob_rsa: RSAKeyPair,
) -> None:
    msg = b"Signed handshake transcript for CSE461"
    sig1 = rsa_pss_sign(alice_rsa.private_key_pem, msg)
    sig2 = rsa_pss_sign(alice_rsa.private_key_pem, msg)

    # PSS uses random salt so two signatures over the same message differ while both verify
    assert sig1 != sig2
    assert rsa_pss_verify(alice_rsa.public_key_pem, msg, sig1) is True
    assert rsa_pss_verify(alice_rsa.public_key_pem, msg, sig2) is True

    # Wrong public key fails
    assert rsa_pss_verify(bob_rsa.public_key_pem, msg, sig1) is False

    # 1-bit flip in message fails
    tampered_msg = bytearray(msg)
    tampered_msg[0] ^= 0x01
    assert rsa_pss_verify(alice_rsa.public_key_pem, bytes(tampered_msg), sig1) is False

    # 1-bit flip in signature fails
    tampered_sig = bytearray(sig1)
    tampered_sig[50] ^= 0x01
    assert rsa_pss_verify(alice_rsa.public_key_pem, msg, bytes(tampered_sig)) is False

    with pytest.raises(SignatureVerificationError):
        rsa_pss_verify_strict(alice_rsa.public_key_pem, msg, bytes(tampered_sig))


def test_ephemeral_ecdh_p256_agreement() -> None:
    c_priv, c_pub = generate_ephemeral_ecdh_keypair()
    s_priv, s_pub = generate_ephemeral_ecdh_keypair()

    z_client = derive_ecdh_shared_secret(c_priv, s_pub)
    z_server = derive_ecdh_shared_secret(s_priv, c_pub)
    assert len(z_client) == 32
    assert z_client == z_server

    # Supplying private key where peer public key is expected fails safely
    with pytest.raises(ValidationError):
        derive_ecdh_shared_secret(c_priv, s_priv)


def test_public_key_validation_edge_cases(alice_rsa: RSAKeyPair) -> None:
    with pytest.raises(ValidationError):
        rsa_oaep_encrypt(alice_rsa.public_key_pem, b"")
    with pytest.raises(ValidationError):
        rsa_oaep_encrypt(alice_rsa.public_key_pem, b"X" * 400)
    with pytest.raises(ValidationError):
        rsa_oaep_decrypt(alice_rsa.public_key_pem, b"ciphertext")
    with pytest.raises(ValidationError):
        rsa_pss_sign(alice_rsa.public_key_pem, b"msg")
    with pytest.raises(ValidationError):
        rsa_pss_verify(b"not-a-valid-pem", b"msg", b"sig")
