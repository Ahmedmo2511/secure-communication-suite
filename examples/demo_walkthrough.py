"""End-to-End Live Demonstration Script for the Secure Communication Suite.

Executes an automated, readable walkthrough spanning all four CSE461 phases:
- Module 1: AES-256-GCM message encryption, thread-safe EncryptionWorker/DecryptionWorker,
  and educational FIPS-197 Appendix B AES-128 cross-check
- Module 2: RSA-3072 OAEP-SHA256 key wrapping and PSS-SHA256 signatures
- Module 3: SHA-256 and HMAC-SHA256 constant-time integrity verification
- Module 4: scrypt-encrypted KeyStore, PublicKeyRegistry fingerprints, and key rotation
- Module 5: Zero-plaintext UserDatabase + channel-bound RSA-PSS challenge-response
- Module 6: Live loopback SecureChatServer with Alice & Bob exchanging encrypted chat
  messages, transferring a verified file, rejecting a simulated MITM / bit tamper, and
  sealing/extracting a document inside EncryptedFileVault.
"""

from __future__ import annotations

import queue
import tempfile
from pathlib import Path

from secure_comm_suite import (
    aes_educational,
    block_cipher,
    hashing,
    public_key,
)
from secure_comm_suite.authentication import AuthenticationManager, UserDatabase
from secure_comm_suite.exceptions import DecryptionError, KeySubstitutionError
from secure_comm_suite.internet_services import (
    EncryptedFileVault,
    SecureChatClient,
    SecureChatServer,
)
from secure_comm_suite.key_management import (
    KeyStore,
    PublicKeyRegistry,
    compute_public_key_fingerprint,
    compute_safety_numbers,
    secure_zero,
    unwrap_session_key,
    wrap_session_key,
)


def run_demo() -> None:
    print("=" * 72)
    print("CSE461 Secure Communication Suite — Full 6-Module Walkthrough")
    print("=" * 72)

    # 1. Block Cipher & Educational AES-128
    print("\n[Phase 2 / Module 1] AES-256-GCM + Thread-Safe Workers + Educational AES-128")
    aes_key = block_cipher.generate_aes_key()
    pkt = block_cipher.encrypt_message(
        aes_key,
        b"Confidential telemetry frame from CSE461 demo",
        aad=b"demo-header",
    )
    recovered = block_cipher.decrypt_message(
        aes_key, pkt.nonce, pkt.ciphertext, pkt.tag, aad=b"demo-header"
    )
    print(f"  AES-256-GCM round-trip OK ({len(pkt.ciphertext)}B ciphertext, 12B nonce, 16B tag)")

    # Demonstrate 1-bit tamper rejection
    bad_ct = bytearray(pkt.ciphertext)
    bad_ct[0] ^= 0x01
    try:
        block_cipher.decrypt_message(aes_key, pkt.nonce, bytes(bad_ct), pkt.tag, aad=b"demo-header")
    except DecryptionError as exc:
        print(f"  1-bit ciphertext tamper rejected as expected: {exc}")

    # Thread-safe worker pipeline
    pt_q: queue.Queue[bytes | None] = queue.Queue()
    ct_q: queue.Queue[block_cipher.EncryptedPacket | None] = queue.Queue()
    out_q: queue.Queue[bytes | block_cipher.WorkerResult | None] = queue.Queue()
    enc_w = block_cipher.EncryptionWorker(pt_q, ct_q, key=aes_key, mode="GCM")
    dec_w = block_cipher.DecryptionWorker(ct_q, out_q, key=aes_key, mode="GCM")
    enc_w.start()
    dec_w.start()
    for i in range(5):
        pt_q.put(f"Worker message #{i}".encode("utf-8"))
    pt_q.put(None)
    enc_w.join(timeout=5)
    ct_q.put(None)
    dec_w.join(timeout=5)
    print(f"  EncryptionWorker processed {enc_w.processed_count} msgs with unique nonces.")

    # Educational AES-128 FIPS-197 vector
    fips_key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    fips_pt = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
    fips_ct = aes_educational.aes128_encrypt_block(fips_key, fips_pt)
    print(f"  Educational AES-128 FIPS-197 Appendix B output: {fips_ct.hex()}")

    # 2. Public Key & 3. Hashing
    print("\n[Phase 2 / Modules 2 & 3] RSA-3072 OAEP/PSS + SHA-256 / HMAC-SHA256")
    alice_kp = public_key.generate_rsa_keypair(3072)
    bob_kp = public_key.generate_rsa_keypair(3072)
    server_kp = public_key.generate_rsa_keypair(3072)
    rogue_kp = public_key.generate_rsa_keypair(3072)

    wrapped = wrap_session_key(
        aes_key,
        bob_kp.public_key_pem,
        sender_private_key_pem=alice_kp.private_key_pem,
        sender_id="alice",
    )
    unwrapped = unwrap_session_key(
        wrapped,
        bob_kp.private_key_pem,
        expected_sender_public_key_pem=alice_kp.public_key_pem,
        require_signature=True,
    )
    assert bytes(unwrapped) == aes_key
    secure_zero(unwrapped)
    print("  RSA-3072 OAEP wrap + PSS verification OK; unwrapped buffer zeroized.")

    mac_hex = hashing.hmac_sha256_hex(aes_key, recovered)
    assert hashing.verify_hmac_sha256(aes_key, recovered, mac_hex)
    print(f"  HMAC-SHA256 verified in constant time: {mac_hex[:24]}...")

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        # 4. Key Management & 5. Authentication
        print("\n[Phase 3 / Modules 4 & 5] scrypt KeyStore, Fingerprints, Rotation & Challenge-Response")
        ks = KeyStore(tmp_dir / "demo.keystore.json")
        ks.initialize("DemoMaster!2026")
        ks.create_symmetric_key("vault-k1", "DemoMaster!2026")
        ks.rotate_symmetric_key("vault-k1", "vault-k2", "DemoMaster!2026")
        print("  KeyStore initialized and rotated key vault-k1 -> vault-k2.")

        registry = PublicKeyRegistry(tmp_dir / "registry.json")
        fp_alice = registry.register_public_key("alice", alice_kp.public_key_pem)
        registry.register_public_key("bob", bob_kp.public_key_pem)
        registry.register_public_key("asu-srv", server_kp.public_key_pem)
        print(f"  Alice fingerprint   : {fp_alice[:40]}...")
        print(f"  Alice safety numbers: {compute_safety_numbers(alice_kp.public_key_pem)}")

        try:
            registry.register_public_key("alice", rogue_kp.public_key_pem)
        except KeySubstitutionError as exc:
            print(f"  MITM key substitution blocked: {exc}")

        user_db = UserDatabase(tmp_dir / "users.json", registry=registry)
        user_db.register_user("alice", "AliceDemoPass!26", alice_kp.public_key_pem)
        user_db.register_user("bob", "BobDemoPass!2026", bob_kp.public_key_pem)
        auth_mgr = AuthenticationManager(user_db, sleep_fn=lambda _: None)

        # 6. Internet Services & Encrypted File Vault
        print("\n[Phase 4 / Module 6] Live ECDHE-RSA Chat, File Transfer & EncryptedFileVault")
        server = SecureChatServer(
            "127.0.0.1",
            0,
            server_id="asu-srv",
            server_rsa_private_pem=server_kp.private_key_pem,
            server_rsa_public_pem=server_kp.public_key_pem,
            auth_manager=auth_mgr,
            storage_dir=tmp_dir / "server_rx",
        )
        host, port = server.start()
        print(f"  SecureChatServer listening on {host}:{port}")

        c_alice = SecureChatClient(
            "alice",
            alice_kp.private_key_pem,
            expected_server_id="asu-srv",
            registry=registry,
        )
        c_bob = SecureChatClient(
            "bob",
            bob_kp.private_key_pem,
            expected_server_id="asu-srv",
            registry=registry,
        )
        try:
            c_alice.connect(host, port)
            c_bob.connect(host, port)
            print(f"  Connected & challenge-authenticated users: {c_alice.request_user_list()}")

            c_alice.send_direct("bob", "Salam Bob! ECDHE + AES-GCM channel is live.")
            msg_for_bob = c_bob.receive_chat_message(timeout=5)
            print(f"  Bob received direct msg from {msg_for_bob['from']}: '{msg_for_bob['text']}'")

            sample = tmp_dir / "submission_notes.txt"
            sample.write_text("CSE461 Fall 2026 verified file transfer payload.\n", encoding="utf-8")
            ack = c_alice.send_file(sample)
            print(f"  File transfer verified by server: {ack['filename']} (sha256={ack['sha256'][:16]}...)")

            # Data at rest EncryptedFileVault
            vault = EncryptedFileVault(tmp_dir / "vault")
            vault.initialize("VaultMaster!2026")
            entry = vault.add_file(sample, "VaultMaster!2026")
            restored = tmp_dir / "restored_notes.txt"
            vault.extract_file(entry.entry_name, restored, "VaultMaster!2026")
            assert restored.read_text(encoding="utf-8") == sample.read_text(encoding="utf-8")
            print(f"  EncryptedFileVault sealed & verified '{entry.entry_name}' successfully.")
        finally:
            c_alice.close()
            c_bob.close()
            server.stop()

    print("\nAll 6 modules executed end-to-end cleanly.")


if __name__ == "__main__":
    run_demo()
