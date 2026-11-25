"""Tests for Module 1 (block_cipher.py): AES-256-GCM, streaming files, and thread workers."""

from __future__ import annotations

import queue
from pathlib import Path

import pytest
from Crypto.Cipher import AES

from secure_comm_suite.block_cipher import (
    DecryptionWorker,
    EncryptedPacket,
    EncryptionWorker,
    WorkerResult,
    decrypt_file,
    decrypt_message,
    encrypt_file,
    encrypt_message,
    generate_aes_key,
)
from secure_comm_suite.exceptions import DecryptionError, ValidationError


def _flip_bit(data: bytes, byte_idx: int = 0, bit_mask: int = 0x01) -> bytes:
    mutable = bytearray(data)
    mutable[byte_idx] ^= bit_mask
    return bytes(mutable)


def test_nist_sp_800_38d_aes256_gcm_kat() -> None:
    """Verify PyCryptodome AES-256-GCM output and our decrypt_message against NIST Test Case 14."""
    key = bytes.fromhex(
        "0000000000000000000000000000000000000000000000000000000000000000"
    )
    iv = bytes.fromhex("000000000000000000000000")
    pt = bytes.fromhex("00000000000000000000000000000000")
    expected_ct = bytes.fromhex("cea7403d4d606b6e074ec5d3baf39d18")
    expected_tag = bytes.fromhex("d0d1c8a799996bf0265b98b5d48ab919")

    cipher = AES.new(key, AES.MODE_GCM, nonce=iv, mac_len=16)
    ct, tag = cipher.encrypt_and_digest(pt)
    assert ct == expected_ct
    assert tag == expected_tag
    assert decrypt_message(key, iv, expected_ct, expected_tag) == pt


def test_message_round_trip_and_serialization() -> None:
    key = generate_aes_key()
    plaintext = b"CSE461 AES-256-GCM confidential payload with AAD binding"
    aad = b"channel:session-42"

    pkt = encrypt_message(key, plaintext, aad=aad)
    assert len(pkt.nonce) == 12
    assert len(pkt.tag) == 16
    assert pkt.ciphertext != plaintext

    raw_frame = pkt.to_bytes()
    decoded = EncryptedPacket.from_bytes(raw_frame)
    assert decoded == pkt
    assert decrypt_message(key, decoded.nonce, decoded.ciphertext, decoded.tag, aad=aad) == plaintext


def test_fresh_nonce_every_encryption() -> None:
    key = generate_aes_key()
    nonces = {encrypt_message(key, b"identical message").nonce for _ in range(100)}
    assert len(nonces) == 100


def test_single_bit_tamper_rejected_everywhere() -> None:
    key = generate_aes_key()
    aad = b"meta-header"
    pkt = encrypt_message(key, b"Highly sensitive laboratory report", aad=aad)

    with pytest.raises(DecryptionError):
        decrypt_message(key, pkt.nonce, _flip_bit(pkt.ciphertext, 5), pkt.tag, aad=aad)

    with pytest.raises(DecryptionError):
        decrypt_message(key, pkt.nonce, pkt.ciphertext, _flip_bit(pkt.tag, 0), aad=aad)

    with pytest.raises(DecryptionError):
        decrypt_message(key, _flip_bit(pkt.nonce, 0), pkt.ciphertext, pkt.tag, aad=aad)

    with pytest.raises(DecryptionError):
        decrypt_message(key, pkt.nonce, pkt.ciphertext, pkt.tag, aad=_flip_bit(aad, 0))

    with pytest.raises(DecryptionError):
        decrypt_message(_flip_bit(key, 0), pkt.nonce, pkt.ciphertext, pkt.tag, aad=aad)


def test_streaming_file_encrypt_decrypt_and_tamper_cleanup(tmp_path: Path) -> None:
    key = generate_aes_key()
    src = tmp_path / "payload.bin"
    enc = tmp_path / "payload.bin.enc"
    dec = tmp_path / "payload_restored.bin"
    # > 2 chunks of 64 KiB so multi-chunk streaming path is exercised
    original_data = os.urandom(150_000) if hasattr(os := __import__("os"), "urandom") else b"A" * 150_000
    src.write_bytes(original_data)

    pkt = encrypt_file(key, src, enc, aad=b"file:payload.bin")
    assert len(pkt.nonce) == 12
    assert len(pkt.tag) == 16

    decrypt_file(key, enc, dec, expected_aad=b"file:payload.bin")
    assert dec.read_bytes() == original_data

    # Flip 1 bit in encrypted file body and ensure target output is NOT created
    tampered_enc = tmp_path / "tampered.bin.enc"
    raw = bytearray(enc.read_bytes())
    raw[40] ^= 0x80
    tampered_enc.write_bytes(bytes(raw))
    bad_dec = tmp_path / "should_not_exist.bin"

    with pytest.raises(DecryptionError):
        decrypt_file(key, tampered_enc, bad_dec, expected_aad=b"file:payload.bin")
    assert not bad_dec.exists()


@pytest.mark.parametrize("mode", ["GCM", "EAX"])
def test_encryption_and_decryption_workers_multi_message_and_tamper(mode: str) -> None:
    """Verify skeleton bug fix: worker encrypts 100 messages with 100 distinct nonces."""
    pt_q: queue.Queue[bytes | None] = queue.Queue()
    ct_q: queue.Queue[EncryptedPacket | None] = queue.Queue()
    out_q: queue.Queue[bytes | WorkerResult | None] = queue.Queue()

    enc_worker = EncryptionWorker(pt_q, ct_q, mode=mode, aad=b"worker-aad")  # type: ignore[arg-type]
    dec_worker = DecryptionWorker(
        ct_q,
        out_q,
        key=enc_worker.key,
        mode=mode,  # type: ignore[arg-type]
        aad=b"worker-aad",
        emit_result_envelope=True,
    )
    enc_worker.start()
    dec_worker.start()

    messages = [f"message-{i:03d}".encode("utf-8") for i in range(60)]
    for m in messages:
        pt_q.put(m)
    pt_q.put(None)
    enc_worker.join(timeout=5)
    assert enc_worker.processed_count == 60

    # Drain ct_q cleanly into a second validation pass to check unique nonces and tamper rejection
    captured_packets: list[EncryptedPacket] = []
    # Wait until dec_worker processes all 60 items already forwarded from ct_q
    ct_q.join()
    results: list[WorkerResult] = []
    while len(results) < 60:
        res = out_q.get(timeout=2)
        assert isinstance(res, WorkerResult)
        results.append(res)
        out_q.task_done()

    assert [r.plaintext for r in results if r.ok] == messages

    # Now push tampered packet directly to DecryptionWorker
    bad_pkt = encrypt_message(enc_worker.key, b"real")
    if mode == "EAX":
        ct_q2: queue.Queue[EncryptedPacket | None] = queue.Queue()
        w2 = EncryptionWorker(queue.Queue(), ct_q2, key=enc_worker.key, mode="EAX", aad=b"worker-aad")
        bad_pkt = w2._encrypt_one(b"real")
    tampered = EncryptedPacket(bad_pkt.nonce, _flip_bit(bad_pkt.ciphertext, 0), bad_pkt.tag)
    ct_q.put(tampered)
    ct_q.put(None)
    dec_worker.join(timeout=5)
    tampered_res = out_q.get(timeout=2)
    assert isinstance(tampered_res, WorkerResult)
    assert tampered_res.ok is False
    assert dec_worker.rejected_count == 1

    # Also assert 100 unique nonces generated directly by EncryptionWorker
    pt_q3: queue.Queue[bytes | None] = queue.Queue()
    ct_q3: queue.Queue[EncryptedPacket | None] = queue.Queue()
    w3 = EncryptionWorker(pt_q3, ct_q3, mode=mode)  # type: ignore[arg-type]
    w3.start()
    for _ in range(100):
        pt_q3.put(b"same-text")
    pt_q3.put(None)
    w3.join(timeout=5)
    while not ct_q3.empty():
        p = ct_q3.get()
        if p is not None:
            captured_packets.append(p)
    assert len({p.nonce for p in captured_packets}) == 100


def test_validation_errors_on_bad_inputs() -> None:
    with pytest.raises(ValidationError):
        generate_aes_key(12)
    with pytest.raises(ValidationError):
        encrypt_message(b"short-key", b"hello")
    with pytest.raises(ValidationError):
        decrypt_message(b"0" * 32, b"short", b"ct", b"0" * 16)
