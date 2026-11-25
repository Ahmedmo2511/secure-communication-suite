"""Tests for Module 6 (internet_services.py): SecureChannel, replay/reordering, MITM, concurrency & E2E."""

from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path

import pytest

from secure_comm_suite.authentication import AuthenticationManager, UserDatabase
from secure_comm_suite.exceptions import (
    DecryptionError,
    HandshakeError,
    ReplayOrReorderError,
)
from secure_comm_suite.hashing import sha256_file
from secure_comm_suite.internet_services import (
    RECORD_APP_JSON,
    SecureChannel,
    SecureChatClient,
    SecureChatServer,
    recv_frame,
    send_frame,
)
from secure_comm_suite.key_management import KeyStore, PublicKeyRegistry
from secure_comm_suite.public_key import RSAKeyPair, generate_rsa_keypair


def _handshake_pair(
    server_rsa: RSAKeyPair,
) -> tuple[SecureChannel, SecureChannel]:
    """Establish an authentic loopback SecureChannel pair using socketpair()."""
    s_sock, c_sock = socket.socketpair()
    server_box: list[SecureChannel] = []
    errors: list[Exception] = []

    def run_srv() -> None:
        try:
            ch = SecureChannel.server_handshake(
                s_sock,
                server_id="test-server",
                server_rsa_private_pem=server_rsa.private_key_pem,
                server_rsa_public_pem=server_rsa.public_key_pem,
            )
            server_box.append(ch)
        except Exception as exc:
            errors.append(exc)

    t = threading.Thread(target=run_srv)
    t.start()
    client_ch = SecureChannel.client_handshake(
        c_sock,
        expected_server_id="test-server",
        trusted_server_pub_pem=server_rsa.public_key_pem,
    )
    t.join(timeout=5)
    assert not errors
    return client_ch, server_box[0]


def test_secure_channel_handshake_key_isolation_and_mitm_rejection(
    server_rsa: RSAKeyPair,
    mallory_rsa: RSAKeyPair,
) -> None:
    client_ch, server_ch = _handshake_pair(server_rsa)
    try:
        assert client_ch.session_id == server_ch.session_id
        # Directional traffic keys must be distinct (client_write != server_write)
        assert bytes(client_ch._send_key) != bytes(client_ch._recv_key)
        assert bytes(client_ch._send_key) == bytes(server_ch._recv_key)
        client_ch.send_json({"hello": "server"})
        assert server_ch.recv_json() == {"hello": "server"}
    finally:
        client_ch.close()
        server_ch.close()

    # Rogue server presenting Mallory's RSA key must be blocked immediately
    s_sock, c_sock = socket.socketpair()
    srv_errors: list[Exception] = []

    def rogue_srv() -> None:
        try:
            SecureChannel.server_handshake(
                s_sock,
                server_id="test-server",
                server_rsa_private_pem=mallory_rsa.private_key_pem,
                server_rsa_public_pem=mallory_rsa.public_key_pem,
            )
        except Exception as exc:
            srv_errors.append(exc)

    t = threading.Thread(target=rogue_srv)
    t.start()
    try:
        with pytest.raises(HandshakeError):
            SecureChannel.client_handshake(
                c_sock,
                expected_server_id="test-server",
                trusted_server_pub_pem=server_rsa.public_key_pem,
            )
    finally:
        c_sock.close()
        s_sock.close()
        t.join(timeout=2)
    assert srv_errors  # Server thread terminated cleanly after client aborted handshake


def test_secure_channel_replay_reordering_and_bit_tamper_rejected(
    server_rsa: RSAKeyPair,
) -> None:
    """Use an active wire proxy socketpair to test replay, reordering, drop, and bit flips."""
    client_ch, server_ch = _handshake_pair(server_rsa)
    # Capture raw wire records emitted by client_ch onto a pipe socketpair
    wire_tx, wire_rx = socket.socketpair()
    client_ch._sock = wire_tx
    server_ch._sock = wire_rx
    try:
        # Emit seq 0, seq 1, seq 2 from client_ch
        client_ch.send_record(RECORD_APP_JSON, b'{"seq":0}')
        client_ch.send_record(RECORD_APP_JSON, b'{"seq":1}')
        client_ch.send_record(RECORD_APP_JSON, b'{"seq":2}')

        frame0 = recv_frame(wire_rx)
        frame1 = recv_frame(wire_rx)
        frame2 = recv_frame(wire_rx)

        # Inject frames into a second socketpair bound to server_ch._sock for controlled attack tests
        atk_tx, atk_rx = socket.socketpair()
        server_ch._sock = atk_rx
        try:
            # 1) Legitimate seq 0 succeeds
            send_frame(atk_tx, frame0)
            assert server_ch.recv_record() == (RECORD_APP_JSON, b'{"seq":0}')

            # 2) Replay of frame0 when server expects seq=1 -> ReplayOrReorderError
            send_frame(atk_tx, frame0)
            with pytest.raises(ReplayOrReorderError):
                server_ch.recv_record()

            # 3) Reordering / dropped packet (frame2 sent before frame1) -> ReplayOrReorderError
            send_frame(atk_tx, frame2)
            with pytest.raises(ReplayOrReorderError):
                server_ch.recv_record()

            # 4) Bit-flip in ciphertext of frame1 (while seq == 1 matches) -> DecryptionError
            tampered_frame1 = bytearray(frame1)
            tampered_frame1[-1] ^= 0x01
            send_frame(atk_tx, bytes(tampered_frame1))
            with pytest.raises(DecryptionError):
                server_ch.recv_record()

            # 5) Authentic frame1 still works because _recv_seq was NOT incremented on rejection
            send_frame(atk_tx, frame1)
            assert server_ch.recv_record() == (RECORD_APP_JSON, b'{"seq":1}')
        finally:
            atk_tx.close()
            atk_rx.close()
    finally:
        wire_tx.close()
        wire_rx.close()
        client_ch.close()
        server_ch.close()


def test_full_end_to_end_two_clients_chat_and_file_transfer(
    tmp_path: Path,
    server_rsa: RSAKeyPair,
    alice_rsa: RSAKeyPair,
    bob_rsa: RSAKeyPair,
) -> None:
    """Full integration: KeyStore + UserDB + Challenge-Response + Chat + Verified File Transfer."""
    # Store Alice's & Bob's keys in scrypt-protected KeyStore and register users
    ks = KeyStore(tmp_path / "suite.keystore.json")
    ks.initialize("SuiteMaster#2026")
    ks.import_rsa_keypair("alice", alice_rsa, "SuiteMaster#2026")
    ks.import_rsa_keypair("bob", bob_rsa, "SuiteMaster#2026")

    registry = PublicKeyRegistry(tmp_path / "pki.json")
    registry.register_public_key("asu-chat-srv", server_rsa.public_key_pem)

    user_db = UserDatabase(tmp_path / "users.json", registry=registry)
    user_db.register_user("alice", "AlicePass#2026", alice_rsa.public_key_pem)
    user_db.register_user("bob", "BobPass#2026!!", bob_rsa.public_key_pem)
    auth_mgr = AuthenticationManager(user_db, sleep_fn=lambda _: None)

    server = SecureChatServer(
        "127.0.0.1",
        0,
        server_id="asu-chat-srv",
        server_rsa_private_pem=server_rsa.private_key_pem,
        server_rsa_public_pem=server_rsa.public_key_pem,
        auth_manager=auth_mgr,
        storage_dir=tmp_path / "server_rx",
    )
    host, port = server.start()

    alice_priv = bytes(ks.get_key_secret("alice", "SuiteMaster#2026"))
    bob_priv = bytes(ks.get_key_secret("bob", "SuiteMaster#2026"))

    alice_client = SecureChatClient(
        "alice",
        alice_priv,
        expected_server_id="asu-chat-srv",
        registry=registry,
    )
    bob_client = SecureChatClient(
        "bob",
        bob_priv,
        expected_server_id="asu-chat-srv",
        registry=registry,
    )
    try:
        alice_auth = alice_client.connect(host, port)
        bob_auth = bob_client.connect(host, port)
        assert alice_auth["username"] == "alice"
        assert bob_auth["username"] == "bob"
        assert sorted(alice_client.request_user_list()) == ["alice", "bob"]

        # Alice -> Bob direct encrypted message through server
        alice_client.send_direct("bob", "Hello Bob, meet at CSE lab!")
        bob_rx = bob_client.receive_chat_message(timeout=5)
        assert bob_rx["from"] == "alice"
        assert bob_rx["text"] == "Hello Bob, meet at CSE lab!"

        # Bob -> Broadcast reply back to Alice
        bob_client.send_broadcast("Copy that Alice, channel verified.")
        alice_rx = alice_client.receive_chat_message(timeout=5)
        bob_echo = bob_client.receive_chat_message(timeout=5)
        assert alice_rx["from"] == "bob"
        assert "channel verified" in alice_rx["text"]
        assert bob_echo["from"] == "bob"

        # Alice transfers multi-chunk binary file (> 64 KB) with SHA-256 verification
        sample_file = tmp_path / "telemetry_report.bin"
        sample_file.write_bytes(os.urandom(90_000))
        ack = alice_client.send_file(sample_file)
        assert ack["verified"] is True
        assert ack["sha256"] == sha256_file(sample_file)
        stored = tmp_path / "server_rx" / "alice_telemetry_report.bin"
        assert stored.is_file()
        assert sha256_file(stored) == ack["sha256"]

        # Confirm zero plaintext passwords ever stored on server
        assert "AlicePass#2026" not in (tmp_path / "users.json").read_text(encoding="utf-8")
    finally:
        alice_client.close()
        bob_client.close()
        server.stop()


def test_concurrent_12_clients_chat_and_upload_stress(
    tmp_path: Path,
    server_rsa: RSAKeyPair,
    alice_rsa: RSAKeyPair,
) -> None:
    """Connect 12 simultaneous authenticated clients exchanging messages concurrently."""
    user_db = UserDatabase(tmp_path / "users.json")
    # Reuse generated 3072-bit key for half and generate fresh ones quickly via shared fixture
    # Using alice_rsa clone or 3 generated pairs? To keep keygen realistic yet fast, generate 4
    # distinct pairs and register 12 users with distinct usernames (note: PublicKeyRegistry allows
    # distinct identities holding keys).
    keys: list[RSAKeyPair] = [alice_rsa] + [generate_rsa_keypair(3072) for _ in range(3)]
    creds: list[tuple[str, bytes]] = []
    for idx in range(12):
        uname = f"client_{idx:02d}"
        kp = keys[idx % len(keys)]
        user_db.register_user(uname, f"StrongPass#{idx:02d}!!", kp.public_key_pem)
        creds.append((uname, kp.private_key_pem))

    auth_mgr = AuthenticationManager(user_db, sleep_fn=lambda _: None)
    server = SecureChatServer(
        "127.0.0.1",
        0,
        server_id="stress-srv",
        server_rsa_private_pem=server_rsa.private_key_pem,
        server_rsa_public_pem=server_rsa.public_key_pem,
        auth_manager=auth_mgr,
        storage_dir=tmp_path / "rx",
    )
    host, port = server.start()

    clients: list[SecureChatClient] = []
    connect_errors: list[Exception] = []
    barrier = threading.Barrier(12)

    def worker(uname: str, priv_pem: bytes, idx: int) -> None:
        cl = SecureChatClient(
            uname,
            priv_pem,
            expected_server_id="stress-srv",
            trusted_server_pub_pem=server_rsa.public_key_pem,
        )
        try:
            cl.connect(host, port, timeout=15.0)
            clients.append(cl)
            barrier.wait(timeout=15.0)
            cl.send_broadcast(f"ping-from-{idx:02d}")
        except Exception as exc:
            connect_errors.append(exc)

    threads = [threading.Thread(target=worker, args=(u, p, i)) for i, (u, p) in enumerate(creds)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20.0)

    try:
        assert not connect_errors
        assert len(clients) == 12
        # Verify the first client receives all 12 distinct broadcast messages
        received_texts: set[str] = set()
        for _ in range(12):
            msg = clients[0].receive_chat_message(timeout=10.0)
            received_texts.add(str(msg["text"]))
        assert received_texts == {f"ping-from-{i:02d}" for i in range(12)}
    finally:
        for cl in clients:
            cl.close()
        server.stop()


def test_chat_callback_and_signed_file_transfer_rejections(
    tmp_path: Path,
    server_rsa: RSAKeyPair,
    alice_rsa: RSAKeyPair,
    mallory_rsa: RSAKeyPair,
) -> None:
    """Verify live on_chat_message callback, path-traversal block, and forged file signature block."""
    user_db = UserDatabase(tmp_path / "users.json")
    user_db.register_user("alice", "AlicePass#2026", alice_rsa.public_key_pem)
    auth_mgr = AuthenticationManager(user_db, sleep_fn=lambda _: None)

    server = SecureChatServer(
        "127.0.0.1",
        0,
        server_id="cb-srv",
        server_rsa_private_pem=server_rsa.private_key_pem,
        server_rsa_public_pem=server_rsa.public_key_pem,
        auth_manager=auth_mgr,
        storage_dir=tmp_path / "rx",
    )
    host, port = server.start()

    live_msgs: list[dict] = []
    client = SecureChatClient(
        "alice",
        alice_rsa.private_key_pem,
        expected_server_id="cb-srv",
        trusted_server_pub_pem=server_rsa.public_key_pem,
        on_chat_message=live_msgs.append,
    )
    try:
        client.connect(host, port)
        client.send_broadcast("live callback test")
        rx = client.receive_chat_message(timeout=5)
        assert rx["text"] == "live callback test"
        assert len(live_msgs) == 1 and live_msgs[0]["text"] == "live callback test"

        # 1) Path traversal filename rejected cleanly by server
        assert client.channel is not None
        client.channel.send_json(
            {
                "action": "FILE_TRANSFER_INIT",
                "transfer_id": "0011223344556677",
                "filename": "../evil.txt",
                "size": 5,
                "sha256": "0" * 64,
                "signature_b64": "AAAA",
            }
        )
        from secure_comm_suite.exceptions import ProtocolError

        with pytest.raises(ProtocolError, match="Unsafe path traversal"):
            client.wait_for_action("FILE_TRANSFER_READY", timeout=3)

        # 2) Forged sender RSA-PSS signature on FILE_TRANSFER_INIT rejected cleanly
        from secure_comm_suite.public_key import rsa_pss_sign

        client2 = SecureChatClient(
            "alice",
            alice_rsa.private_key_pem,
            expected_server_id="cb-srv",
            trusted_server_pub_pem=server_rsa.public_key_pem,
        )
        client2.connect(host, port)
        try:
            assert client2.channel is not None
            bad_sig = rsa_pss_sign(mallory_rsa.private_key_pem, b"forged")
            import base64

            client2.channel.send_json(
                {
                    "action": "FILE_TRANSFER_INIT",
                    "transfer_id": "aabbccddeeff0011",
                    "filename": "report.txt",
                    "size": 5,
                    "sha256": "0" * 64,
                    "signature_b64": base64.b64encode(bad_sig).decode("ascii"),
                }
            )
            with pytest.raises(ProtocolError, match="signature"):
                client2.wait_for_action("FILE_TRANSFER_READY", timeout=3)
        finally:
            client2.close()
    finally:
        client.close()
        server.stop()
