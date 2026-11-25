"""Tests for Module 3 (hashing.py): FIPS 180-4, RFC 4231, files, and constant-time checks."""

from __future__ import annotations

import hmac
from pathlib import Path

import pytest

from secure_comm_suite import hashing
from secure_comm_suite.exceptions import IntegrityError, ValidationError


def test_fips_180_4_sha256_known_answer_vectors() -> None:
    """Official NIST FIPS 180-4 / CAVP SHA-256 test vectors."""
    assert (
        hashing.sha256_hex(b"")
        == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )
    assert (
        hashing.sha256_hex(b"abc")
        == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert (
        hashing.sha256_hex(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq")
        == "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
    )


def test_rfc_4231_hmac_sha256_known_answer_vectors() -> None:
    """Official RFC 4231 Test Case 1 and Test Case 2 for HMAC-SHA256."""
    key1 = bytes.fromhex("0b" * 20)
    data1 = b"Hi There"
    expected1 = "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"
    assert hashing.hmac_sha256_hex(key1, data1) == expected1
    assert hashing.verify_hmac_sha256(key1, data1, expected1) is True

    key2 = b"Jefe"
    data2 = b"what do ya want for nothing?"
    expected2 = "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"
    assert hashing.hmac_sha256_hex(key2, data2) == expected2
    assert hashing.verify_hmac_sha256(key2, data2, bytes.fromhex(expected2)) is True


def test_file_sha256_and_hmac_tamper_detection(tmp_path: Path) -> None:
    sample = tmp_path / "data.bin"
    payload = b"CSE461-integrity-block-" * 5000
    sample.write_bytes(payload)

    digest_hex = hashing.sha256_file(sample)
    assert digest_hex == hashing.sha256_hex(payload)
    assert hashing.verify_file_sha256(sample, digest_hex) is True

    mac = hashing.hmac_sha256_file(b"secret-mac-key", sample)
    assert mac == hashing.hmac_sha256(b"secret-mac-key", payload)
    assert hashing.verify_file_hmac_sha256(b"secret-mac-key", sample, mac) is True

    # Flip 1 bit in file
    mutated = bytearray(payload)
    mutated[1234] ^= 0x01
    sample.write_bytes(bytes(mutated))
    assert hashing.verify_file_sha256(sample, digest_hex) is False
    assert hashing.verify_file_hmac_sha256(b"secret-mac-key", sample, mac) is False
    with pytest.raises(IntegrityError):
        hashing.verify_file_sha256_strict(sample, digest_hex)


def test_constant_time_compare_digest_is_invoked(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[bytes, bytes]] = []
    real_compare = hmac.compare_digest

    def spy_compare(a: bytes, b: bytes) -> bool:
        calls.append((a, b))
        return real_compare(a, b)

    monkeypatch.setattr(hashing.hmac, "compare_digest", spy_compare)

    digest = hashing.sha256_digest(b"hello")
    mac = hashing.hmac_sha256(b"k", b"hello")
    assert hashing.verify_sha256(b"hello", digest) is True
    assert hashing.verify_hmac_sha256(b"k", b"hello", mac) is True
    assert len(calls) == 2

    with pytest.raises(ValidationError):
        hashing.hmac_sha256(b"", b"data")


def test_hashing_validation_and_malformed_inputs(tmp_path: Path) -> None:
    assert hashing.verify_sha256(b"abc", "not-valid-hex!") is False
    assert hashing.verify_sha256(b"abc", "deadbeef") is False
    assert hashing.verify_hmac_sha256(b"key", b"abc", "not-hex!") is False
    assert hashing.verify_hmac_sha256(b"key", b"abc", b"short") is False

    sample = tmp_path / "f.bin"
    sample.write_bytes(b"hello")
    assert hashing.verify_file_sha256(sample, "zz") is False
    assert hashing.verify_file_sha256(sample, "00" * 10) is False
    assert hashing.verify_file_hmac_sha256(b"k", sample, "zz") is False
    assert hashing.verify_file_hmac_sha256(b"k", sample, b"short") is False

    with pytest.raises(ValidationError):
        hashing.sha256_file(tmp_path / "missing.bin")
    with pytest.raises(ValidationError):
        hashing.sha256_file_bytes(sample, chunk_size=0)
    with pytest.raises(ValidationError):
        hashing.hmac_sha256_file(b"", sample)
    with pytest.raises(ValidationError):
        hashing.hmac_sha256_file(b"k", tmp_path / "missing.bin")
    with pytest.raises(ValidationError):
        hashing.verify_sha256(b"abc", 123)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        hashing.verify_hmac_sha256(b"k", b"abc", 123)  # type: ignore[arg-type]
