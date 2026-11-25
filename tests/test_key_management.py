"""Tests for Module 4 (key_management.py): scrypt keystore, wrapping, registry, rotation & zeroing."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from secure_comm_suite.block_cipher import decrypt_message, encrypt_message, generate_aes_key
from secure_comm_suite.exceptions import (
    KeyExpiredError,
    KeyStoreError,
    KeySubstitutionError,
    SignatureVerificationError,
    ValidationError,
)
from secure_comm_suite.key_management import (
    KeyStore,
    PublicKeyRegistry,
    WrappedSessionKey,
    compute_public_key_fingerprint,
    compute_safety_numbers,
    ephemeral_key_buffer,
    secure_zero,
    unwrap_session_key,
    wrap_session_key,
)
from secure_comm_suite.public_key import RSAKeyPair


def test_keystore_lifecycle_wrong_password_and_metadata_tamper(
    tmp_path: Path,
    alice_rsa: RSAKeyPair,
) -> None:
    ks_path = tmp_path / "team.keystore.json"
    ks = KeyStore(ks_path)
    ks.initialize("MasterPass#2026")

    sym_meta = ks.create_symmetric_key("vault-sym-1", "MasterPass#2026")
    rsa_meta = ks.import_rsa_keypair("alice-id", alice_rsa, "MasterPass#2026")
    assert sym_meta.status == "active"
    assert rsa_meta.fingerprint == compute_public_key_fingerprint(alice_rsa.public_key_pem)

    # Secrets must NOT appear in plaintext on disk
    raw_disk = ks_path.read_text(encoding="utf-8")
    assert "BEGIN PRIVATE KEY" not in raw_disk

    # Reload from disk and unlock with valid password
    reloaded = KeyStore(ks_path)
    secret_buf = reloaded.get_key_secret("vault-sym-1", "MasterPass#2026")
    assert len(secret_buf) == 32
    secure_zero(secret_buf)
    assert secret_buf == bytearray(32)

    # Wrong master password rejected
    with pytest.raises(KeyStoreError):
        reloaded.get_key_secret("vault-sym-1", "WrongPassword123")

    # Tamper with metadata bound as GCM AAD (e.g., extend expires_at silently)
    data = json.loads(ks_path.read_text(encoding="utf-8"))
    data["keys"]["vault-sym-1"]["meta"]["expires_at"] += 999999.0
    ks_path.write_text(json.dumps(data), encoding="utf-8")
    tampered_ks = KeyStore(ks_path)
    with pytest.raises(KeyStoreError):
        tampered_ks.get_key_secret("vault-sym-1", "MasterPass#2026")


def test_session_key_wrap_unwrap_and_signature_validation(
    alice_rsa: RSAKeyPair,
    bob_rsa: RSAKeyPair,
    mallory_rsa: RSAKeyPair,
) -> None:
    session_key = generate_aes_key()
    envelope = wrap_session_key(
        session_key,
        bob_rsa.public_key_pem,
        sender_private_key_pem=alice_rsa.private_key_pem,
        sender_id="alice",
    )
    roundtrip_env = WrappedSessionKey.from_dict(envelope.to_dict())

    unwrapped = unwrap_session_key(
        roundtrip_env,
        bob_rsa.private_key_pem,
        expected_sender_public_key_pem=alice_rsa.public_key_pem,
        require_signature=True,
    )
    assert bytes(unwrapped) == session_key
    secure_zero(unwrapped)

    # Wrong sender key fails PSS verification
    with pytest.raises(SignatureVerificationError):
        unwrap_session_key(
            roundtrip_env,
            bob_rsa.private_key_pem,
            expected_sender_public_key_pem=mallory_rsa.public_key_pem,
            require_signature=True,
        )


def test_public_key_registry_blocks_key_substitution(
    tmp_path: Path,
    alice_rsa: RSAKeyPair,
    mallory_rsa: RSAKeyPair,
) -> None:
    reg_path = tmp_path / "pki_registry.json"
    registry = PublicKeyRegistry(reg_path)
    fp = registry.register_public_key("alice", alice_rsa.public_key_pem)
    safety = compute_safety_numbers(alice_rsa.public_key_pem)
    assert len(safety.split("-")) == 3
    assert registry.verify_fingerprint("alice", fp) is True
    assert registry.verify_public_key("alice", alice_rsa.public_key_pem) is True

    # Silent MITM substitution attempt with Mallory's key must be blocked
    with pytest.raises(KeySubstitutionError):
        registry.register_public_key("alice", mallory_rsa.public_key_pem)
    assert registry.verify_public_key("alice", mallory_rsa.public_key_pem) is False

    # Persists cleanly across instances
    reloaded = PublicKeyRegistry(reg_path)
    assert reloaded.get_fingerprint("alice") == fp


def test_key_rotation_and_expiry_lifecycle(tmp_path: Path) -> None:
    ks = KeyStore(tmp_path / "rot.keystore.json")
    ks.initialize("RotatePass#2026")
    ks.create_symmetric_key("k1", "RotatePass#2026", ttl_seconds=60)
    k1_secret = bytes(ks.get_key_secret("k1", "RotatePass#2026"))
    pkt = encrypt_message(k1_secret, b"historical secret")

    # Rotate k1 -> k2
    k2_meta = ks.rotate_symmetric_key("k1", "k2", "RotatePass#2026", ttl_seconds=1)
    assert k2_meta.rotated_from == "k1"
    assert ks.get_metadata("k1").status == "rotated"

    # Also test RSA key rotation & revocation lifecycle
    ks.create_rsa_keypair("rsa_v1", "RotatePass#2026")
    rsa_v2 = ks.rotate_rsa_key("rsa_v1", "rsa_v2", "RotatePass#2026")
    assert rsa_v2.rotated_from == "rsa_v1"
    ks.revoke_key("rsa_v1", "RotatePass#2026")
    with pytest.raises(KeyExpiredError):
        ks.get_key_secret("rsa_v1", "RotatePass#2026", allow_retired_for_decryption=True)

    # Retired key blocked for normal active use, allowed for archival decryption
    with pytest.raises(KeyExpiredError):
        ks.get_key_secret("k1", "RotatePass#2026")
    archival_k1 = ks.get_key_secret(
        "k1",
        "RotatePass#2026",
        allow_retired_for_decryption=True,
    )
    assert decrypt_message(bytes(archival_k1), pkt.nonce, pkt.ciphertext, pkt.tag) == b"historical secret"

    # Expired active key rejected when clock advances past expires_at
    with pytest.raises(KeyExpiredError):
        ks.get_key_secret("k2", "RotatePass#2026", now=time.time() + 100.0)


def test_ephemeral_key_buffer_zeroes_on_exit() -> None:
    with ephemeral_key_buffer(b"super-secret-32-bytes-key-value!") as buf:
        assert buf.startswith(b"super-secret")
        ref = buf
    assert ref == bytearray(len(ref))
    with pytest.raises(ValidationError):
        secure_zero(b"immutable")  # type: ignore[arg-type]
