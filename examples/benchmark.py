"""Reproducible Cryptographic & Network Benchmark Suite for CSE461.

Measures real wall-clock timings on the active host using ``time.perf_counter()``
and exports structured JSON results to ``docs/benchmark_results.json``:
- AES-256-GCM encryption & decryption throughput (MB/s) and latency (ms) across
  payloads from 64 B to 10 MB
- Thread-safe EncryptionWorker throughput (messages/sec)
- Educational pure-Python AES-128 vs. PyCryptodome C AES block speed
- RSA-3072 key generation, OAEP-SHA256 wrap/unwrap, PSS-SHA256 sign/verify
- scrypt (N=16384, r=8, p=1) KDF latency
- Full loopback SecureChannel ECDHE-RSA handshake + challenge-response latency
  and TCP encrypted file transfer throughput
"""

from __future__ import annotations

import json
import os
import platform
import queue
import socket
import statistics
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from Crypto.Cipher import AES

from secure_comm_suite import aes_educational, block_cipher, public_key
from secure_comm_suite.authentication import AuthenticationManager, UserDatabase
from secure_comm_suite.internet_services import SecureChannel, SecureChatClient, SecureChatServer
from secure_comm_suite.key_management import derive_key_scrypt


def _measure_aes_gcm(sizes: list[int]) -> list[dict[str, Any]]:
    key = block_cipher.generate_aes_key()
    results: list[dict[str, Any]] = []
    for size in sizes:
        payload = os.urandom(size)
        aad = b"bench-aad"
        iterations = 400 if size <= 16_384 else (80 if size <= 1_048_576 else 12)

        # Warm-up
        pkt = block_cipher.encrypt_message(key, payload, aad=aad)
        _ = block_cipher.decrypt_message(key, pkt.nonce, pkt.ciphertext, pkt.tag, aad=aad)

        enc_times: list[float] = []
        dec_times: list[float] = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            pkt = block_cipher.encrypt_message(key, payload, aad=aad)
            t1 = time.perf_counter()
            _ = block_cipher.decrypt_message(key, pkt.nonce, pkt.ciphertext, pkt.tag, aad=aad)
            t2 = time.perf_counter()
            enc_times.append(t1 - t0)
            dec_times.append(t2 - t1)

        mean_enc = statistics.mean(enc_times)
        mean_dec = statistics.mean(dec_times)
        mb = size / (1024 * 1024)
        results.append(
            {
                "size_bytes": size,
                "label": _format_size(size),
                "iterations": iterations,
                "encrypt_ms": round(mean_enc * 1000, 4),
                "decrypt_ms": round(mean_dec * 1000, 4),
                "encrypt_mb_s": round(mb / mean_enc, 2),
                "decrypt_mb_s": round(mb / mean_dec, 2),
            }
        )
    return results


def _format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n // 1024} KB"
    return f"{n // (1024 * 1024)} MB"


def _measure_worker_throughput() -> dict[str, Any]:
    count = 1000
    pt_q: queue.Queue[bytes | None] = queue.Queue()
    ct_q: queue.Queue[block_cipher.EncryptedPacket | None] = queue.Queue()
    worker = block_cipher.EncryptionWorker(pt_q, ct_q, mode="GCM")
    payload = b"X" * 1024
    for _ in range(count):
        pt_q.put(payload)
    pt_q.put(None)
    t0 = time.perf_counter()
    worker.start()
    worker.join(timeout=15)
    elapsed = time.perf_counter() - t0
    return {
        "messages": count,
        "payload_bytes": len(payload),
        "elapsed_s": round(elapsed, 4),
        "messages_per_sec": round(count / elapsed, 1),
    }


def _measure_edu_vs_library() -> dict[str, Any]:
    key = os.urandom(16)
    block = os.urandom(16)
    edu_iters = 200
    lib_iters = 5000

    t0 = time.perf_counter()
    for _ in range(edu_iters):
        aes_educational.aes128_encrypt_block(key, block)
    edu_us = ((time.perf_counter() - t0) / edu_iters) * 1e6

    t1 = time.perf_counter()
    for _ in range(lib_iters):
        c = AES.new(key, AES.MODE_CBC, iv=b"\x00" * 16)
        c.encrypt(block)
    lib_us = ((time.perf_counter() - t1) / lib_iters) * 1e6

    return {
        "educational_python_us_per_block": round(edu_us, 2),
        "pycryptodome_c_us_per_block": round(lib_us, 2),
        "speedup_factor": round(edu_us / max(lib_us, 1e-9), 1),
    }


def _measure_asymmetric_and_kdf() -> dict[str, Any]:
    kg_times: list[float] = []
    pair: public_key.RSAKeyPair | None = None
    for _ in range(3):
        t0 = time.perf_counter()
        pair = public_key.generate_rsa_keypair(3072)
        kg_times.append((time.perf_counter() - t0) * 1000)
    assert pair is not None

    session_key = block_cipher.generate_aes_key()
    msg = b"Handshake transcript payload for RSA-3072-PSS benchmark"

    oaep_enc_ms: list[float] = []
    oaep_dec_ms: list[float] = []
    pss_sign_ms: list[float] = []
    pss_ver_ms: list[float] = []
    for _ in range(25):
        t0 = time.perf_counter()
        ct = public_key.rsa_oaep_encrypt(pair.public_key_pem, session_key)
        t1 = time.perf_counter()
        _ = public_key.rsa_oaep_decrypt(pair.private_key_pem, ct)
        t2 = time.perf_counter()
        sig = public_key.rsa_pss_sign(pair.private_key_pem, msg)
        t3 = time.perf_counter()
        assert public_key.rsa_pss_verify(pair.public_key_pem, msg, sig)
        t4 = time.perf_counter()
        oaep_enc_ms.append((t1 - t0) * 1000)
        oaep_dec_ms.append((t2 - t1) * 1000)
        pss_sign_ms.append((t3 - t2) * 1000)
        pss_ver_ms.append((t4 - t3) * 1000)

    scrypt_ms: list[float] = []
    salt = os.urandom(16)
    for _ in range(10):
        t0 = time.perf_counter()
        _ = derive_key_scrypt("BenchmarkPassword#2026", salt)
        scrypt_ms.append((time.perf_counter() - t0) * 1000)

    return {
        "rsa3072_keygen_ms_mean": round(statistics.mean(kg_times), 2),
        "rsa3072_oaep_encrypt_ms_mean": round(statistics.mean(oaep_enc_ms), 3),
        "rsa3072_oaep_decrypt_ms_mean": round(statistics.mean(oaep_dec_ms), 3),
        "rsa3072_pss_sign_ms_mean": round(statistics.mean(pss_sign_ms), 3),
        "rsa3072_pss_verify_ms_mean": round(statistics.mean(pss_ver_ms), 3),
        "scrypt_16384_ms_mean": round(statistics.mean(scrypt_ms), 2),
    }


def _measure_network_handshake_and_transfer() -> dict[str, Any]:
    server_kp = public_key.generate_rsa_keypair(3072)
    alice_kp = public_key.generate_rsa_keypair(3072)

    handshake_ms: list[float] = []
    for _ in range(20):
        s_sock, c_sock = socket.socketpair()
        err: list[Exception] = []

        def srv() -> None:
            try:
                ch = SecureChannel.server_handshake(
                    s_sock,
                    server_id="bench-srv",
                    server_rsa_private_pem=server_kp.private_key_pem,
                    server_rsa_public_pem=server_kp.public_key_pem,
                )
                ch.close()
            except Exception as exc:
                err.append(exc)

        t = threading.Thread(target=srv)
        t.start()
        t0 = time.perf_counter()
        c_ch = SecureChannel.client_handshake(
            c_sock,
            expected_server_id="bench-srv",
            trusted_server_pub_pem=server_kp.public_key_pem,
        )
        t1 = time.perf_counter()
        c_ch.close()
        t.join(timeout=5)
        assert not err
        handshake_ms.append((t1 - t0) * 1000)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        user_db = UserDatabase(tmp_dir / "users.json")
        user_db.register_user("alice", "BenchPassword!26", alice_kp.public_key_pem)
        auth = AuthenticationManager(user_db, sleep_fn=lambda _: None)
        srv = SecureChatServer(
            "127.0.0.1",
            0,
            server_id="bench-srv",
            server_rsa_private_pem=server_kp.private_key_pem,
            server_rsa_public_pem=server_kp.public_key_pem,
            auth_manager=auth,
            storage_dir=tmp_dir / "rx",
        )
        host, port = srv.start()
        try:
            client = SecureChatClient(
                "alice",
                alice_kp.private_key_pem,
                expected_server_id="bench-srv",
                trusted_server_pub_pem=server_kp.public_key_pem,
            )
            t_auth0 = time.perf_counter()
            client.connect(host, port)
            full_connect_auth_ms = (time.perf_counter() - t_auth0) * 1000

            test_file = tmp_dir / "1mb_payload.bin"
            test_file.write_bytes(os.urandom(1_048_576))
            t_tx0 = time.perf_counter()
            client.send_file(test_file)
            tx_elapsed = time.perf_counter() - t_tx0
            client.close()
        finally:
            srv.stop()

    return {
        "ecdhe_rsa_handshake_ms_mean": round(statistics.mean(handshake_ms), 2),
        "ecdhe_rsa_handshake_ms_p95": round(sorted(handshake_ms)[int(0.95 * len(handshake_ms)) - 1], 2),
        "full_handshake_plus_challenge_auth_ms": round(full_connect_auth_ms, 2),
        "tcp_1mb_file_transfer_ms": round(tx_elapsed * 1000, 2),
        "tcp_1mb_file_transfer_mb_s": round(1.0 / tx_elapsed, 2),
    }


def main() -> None:
    print("Running CSE461 Secure Communication Suite Benchmarks...")
    out: dict[str, Any] = {
        "environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
        },
        "aes_gcm_throughput": _measure_aes_gcm(
            [64, 1024, 16_384, 65_536, 1_048_576, 10_485_760]
        ),
        "encryption_worker": _measure_worker_throughput(),
        "educational_vs_library_aes": _measure_edu_vs_library(),
        "asymmetric_and_kdf": _measure_asymmetric_and_kdf(),
        "network_channel": _measure_network_handshake_and_transfer(),
    }

    dest = Path(__file__).resolve().parent.parent / "docs" / "benchmark_results.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"Saved real benchmark results to {dest}")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
