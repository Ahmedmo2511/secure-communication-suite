"""Known-Answer Tests and PyCryptodome cross-checks for educational AES-128 (FIPS 197)."""

from __future__ import annotations

import os

import pytest
from Crypto.Cipher import AES

from secure_comm_suite.aes_educational import (
    IS_EDUCATIONAL_ONLY,
    aes128_decrypt_block,
    aes128_encrypt_block,
    aes128_encrypt_block_with_trace,
    key_expansion,
)
from secure_comm_suite.exceptions import ValidationError


def test_educational_marker_flag() -> None:
    assert IS_EDUCATIONAL_ONLY is True


def test_fips_197_appendix_a1_key_expansion() -> None:
    """Verify KeyExpansion against official FIPS 197 Appendix A.1 AES-128 vectors."""
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    round_keys = key_expansion(key)
    assert len(round_keys) == 11
    assert round_keys[0].hex() == "2b7e151628aed2a6abf7158809cf4f3c"
    assert round_keys[1].hex() == "a0fafe1788542cb123a339392a6c7605"
    assert round_keys[10].hex() == "d014f9a8c9ee2589e13f0cc8b6630ca6"


def test_fips_197_appendix_b_encrypt_decrypt_and_trace() -> None:
    """Verify full cipher and inverse cipher against FIPS 197 Appendix B."""
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    plaintext = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
    expected_ct = bytes.fromhex("3925841d02dc09fbdc118597196a0b32")

    ciphertext, trace = aes128_encrypt_block_with_trace(key, plaintext)
    assert ciphertext == expected_ct
    assert aes128_decrypt_block(key, ciphertext) == plaintext
    assert any(step.round_index == 1 and step.stage == "s_box" for step in trace)
    assert trace[-1].state_hex == expected_ct.hex()


def test_fips_197_appendix_c1_vector() -> None:
    """Verify against FIPS 197 Appendix C.1 AES-128 test vector."""
    key = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    plaintext = bytes.fromhex("00112233445566778899aabbccddeeff")
    expected_ct = bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a")

    assert aes128_encrypt_block(key, plaintext) == expected_ct
    assert aes128_decrypt_block(key, expected_ct) == plaintext


def test_crosscheck_against_pycryptodome_50_random_blocks() -> None:
    """Cross-check educational AES-128 against PyCryptodome (via single-block zero-IV CBC)."""
    for _ in range(50):
        key = os.urandom(16)
        block = os.urandom(16)
        # Single block encrypted under CBC with zero IV equals raw AES_k(block)
        # without ever touching banned MODE_ECB.
        ref_ct = AES.new(key, AES.MODE_CBC, iv=b"\x00" * 16).encrypt(block)
        edu_ct = aes128_encrypt_block(key, block)
        assert edu_ct == ref_ct
        assert aes128_decrypt_block(key, edu_ct) == block


def test_educational_aes_input_validation() -> None:
    with pytest.raises(ValidationError):
        aes128_encrypt_block(b"short", b"0" * 16)
    with pytest.raises(ValidationError):
        aes128_encrypt_block(b"0" * 16, b"short")
    with pytest.raises(ValidationError):
        aes128_decrypt_block(b"0" * 16, b"short")
