"""Execute the full pytest suite and generate verified test catalog and coverage JSONs.

Runs ``pytest -v --cov=secure_comm_suite`` with JUnit XML and JSON coverage
outputs, validates every collected nodeid against the structured test-case
metadata, and writes:
- ``docs/test_case_catalog.json`` (all 39 test cases with live PASS/FAIL status)
- ``docs/test_summary.json`` (authoritative pass count, duration, and coverage)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
CATALOG_PATH = DOCS_DIR / "test_case_catalog.json"
SUMMARY_PATH = DOCS_DIR / "test_summary.json"

# Ordered architecturally: Module 1 -> Edu AES -> Module 2 -> Module 3 -> Module 4 -> Module 5 -> Module 6 & CLI
TEST_METADATA: list[dict[str, object]] = [
    # --- Module 1: block_cipher.py (8 tests) ---
    {
        "nodeid": "tests/test_block_cipher.py::test_nist_sp_800_38d_aes256_gcm_kat",
        "module": "block_cipher.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Verify AES-256-GCM encryption and decrypt_message against NIST SP 800-38D Test Case 14.",
        "expected": "Ciphertext and 16-byte tag match NIST KAT exactly; decryption recovers original 16-byte zero block.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_message_round_trip_and_serialization",
        "module": "block_cipher.py",
        "category": "Functional",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Verify AES-256-GCM message encryption with AAD, binary packet serialization, and round-trip decryption.",
        "expected": "12-byte nonce and 16-byte tag produced; EncryptedPacket round-trips identically and recovers plaintext.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_fresh_nonce_every_encryption",
        "module": "block_cipher.py",
        "category": "Security / Negative",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Ensure repeated encrypt_message calls on identical plaintext generate unique CSPRNG nonces.",
        "expected": "100 consecutive encryptions yield 100 distinct 96-bit nonces with zero reuse.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_single_bit_tamper_rejected_everywhere",
        "module": "block_cipher.py",
        "category": "Security / Negative",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Verify 1-bit modifications to ciphertext, GCM tag, nonce, AAD, or key are rejected.",
        "expected": "Every tampered decryption invocation raises DecryptionError without leaking plaintext.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_streaming_file_encrypt_decrypt_and_tamper_cleanup",
        "module": "block_cipher.py",
        "category": "Functional & Security",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Verify 150 KB multi-chunk file encryption/decryption with AAD and atomic cleanup upon file tampering.",
        "expected": "Restored file matches source byte-for-byte; 1-bit tamper raises DecryptionError and deletes staging output.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_encryption_and_decryption_workers_multi_message_and_tamper[GCM]",
        "module": "block_cipher.py",
        "category": "Concurrency & Security",
        "requirements": ["FR-02"],
        "user_story": "US-1",
        "objective": "Verify repaired EncryptionWorker/DecryptionWorker in AES-256-GCM mode across 60+100 queued items.",
        "expected": "All 60 items decrypt accurately, tampered packet yields WorkerResult(ok=False), and 100 worker nonces are unique.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_encryption_and_decryption_workers_multi_message_and_tamper[EAX]",
        "module": "block_cipher.py",
        "category": "Concurrency & Security",
        "requirements": ["FR-02"],
        "user_story": "US-1",
        "objective": "Verify skeleton-compatible AES-256-EAX mode in EncryptionWorker/DecryptionWorker across 60+100 queued items.",
        "expected": "All 60 items decrypt accurately, tampered packet increments rejected_count, and 100 EAX nonces are unique.",
    },
    {
        "nodeid": "tests/test_block_cipher.py::test_validation_errors_on_bad_inputs",
        "module": "block_cipher.py",
        "category": "Input Validation",
        "requirements": ["FR-01"],
        "user_story": "US-1",
        "objective": "Ensure invalid AES key sizes and malformed nonce lengths are rejected before cipher calls.",
        "expected": "Invalid key/nonce lengths raise ValidationError deterministically.",
    },
    # --- Educational Reference: aes_educational.py (6 tests) ---
    {
        "nodeid": "tests/test_aes_educational.py::test_educational_marker_flag",
        "module": "aes_educational.py",
        "category": "Functional",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Confirm explicit isolation flag IS_EDUCATIONAL_ONLY is enabled on the reference AES-128 module.",
        "expected": "IS_EDUCATIONAL_ONLY evaluates strictly to True.",
    },
    {
        "nodeid": "tests/test_aes_educational.py::test_fips_197_appendix_a1_key_expansion",
        "module": "aes_educational.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Verify from-scratch AES-128 KeyExpansion against FIPS 197 Appendix A.1 round-key schedule.",
        "expected": "Produces 11 16-byte round keys matching FIPS 197 Appendix A.1 at rounds 0, 1, and 10.",
    },
    {
        "nodeid": "tests/test_aes_educational.py::test_fips_197_appendix_b_encrypt_decrypt_and_trace",
        "module": "aes_educational.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Verify full educational AES-128 cipher, inverse cipher, and round-by-round trace against FIPS 197 Appendix B.",
        "expected": "Ciphertext equals 3925841d02dc09fbdc118597196a0b32, inverse recovers plaintext, and trace captures all stages.",
    },
    {
        "nodeid": "tests/test_aes_educational.py::test_fips_197_appendix_c1_vector",
        "module": "aes_educational.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Verify educational AES-128 encryption and decryption against FIPS 197 Appendix C.1 vector.",
        "expected": "Ciphertext equals 69c4e0d86a7b0430d8cdb78070b4c55a and inverse decryption recovers exact plaintext.",
    },
    {
        "nodeid": "tests/test_aes_educational.py::test_crosscheck_against_pycryptodome_50_random_blocks",
        "module": "aes_educational.py",
        "category": "Differential Test",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Cross-check educational AES-128 against PyCryptodome C implementation across 50 random key/block pairs.",
        "expected": "All 50 random ciphertexts match PyCryptodome exactly and decrypt back to original blocks.",
    },
    {
        "nodeid": "tests/test_aes_educational.py::test_educational_aes_input_validation",
        "module": "aes_educational.py",
        "category": "Input Validation",
        "requirements": ["FR-03"],
        "user_story": "US-1",
        "objective": "Verify educational AES-128 rejects keys or blocks whose lengths differ from 16 bytes.",
        "expected": "Short keys or blocks raise ValidationError on both encrypt and decrypt entry points.",
    },
    # --- Module 2: public_key.py (5 tests) ---
    {
        "nodeid": "tests/test_public_key.py::test_rsa_keypair_is_3072_bits",
        "module": "public_key.py",
        "category": "Functional & Security",
        "requirements": ["FR-04"],
        "user_story": "US-2",
        "objective": "Verify RSA keypairs enforce a minimum 3072-bit modulus and extract matching public PEMs.",
        "expected": "Generated key is 3072 bits; public PEM extraction matches; 2048-bit key generation raises ValidationError.",
    },
    {
        "nodeid": "tests/test_public_key.py::test_rsa_oaep_session_key_wrap_unwrap_and_tamper",
        "module": "public_key.py",
        "category": "Functional & Security",
        "requirements": ["FR-04"],
        "user_story": "US-2",
        "objective": "Verify RSA-3072 OAEP-SHA256 key wrapping with domain labels and rejection of wrong keys, labels, or bit flips.",
        "expected": "Produces 384-byte ciphertext decrypting cleanly; wrong key, label mismatch, or 1-bit flip raises DecryptionError.",
    },
    {
        "nodeid": "tests/test_public_key.py::test_rsa_pss_probabilistic_signing_and_tamper",
        "module": "public_key.py",
        "category": "Functional & Security",
        "requirements": ["FR-04"],
        "user_story": "US-2",
        "objective": "Verify RSA-3072 PSS-SHA256 probabilistic salting and rejection of wrong keys or 1-bit message/signature tampering.",
        "expected": "Repeated signatures differ yet both verify; wrong key or 1-bit tamper returns False / raises SignatureVerificationError.",
    },
    {
        "nodeid": "tests/test_public_key.py::test_ephemeral_ecdh_p256_agreement",
        "module": "public_key.py",
        "category": "Functional & Security",
        "requirements": ["FR-04"],
        "user_story": "US-2",
        "objective": "Verify ephemeral NIST P-256 ECDH key agreement derives identical 32-byte shared secrets on both peers.",
        "expected": "Client and server secrets match identically (32 B); passing private key as peer public key raises ValidationError.",
    },
    {
        "nodeid": "tests/test_public_key.py::test_public_key_validation_edge_cases",
        "module": "public_key.py",
        "category": "Input Validation",
        "requirements": ["FR-04"],
        "user_story": "US-2",
        "objective": "Verify validation guards on empty/oversized OAEP payloads, wrong key types, and malformed PEM blobs.",
        "expected": "All invalid payloads, public-for-private substitutions, and malformed PEM inputs raise ValidationError.",
    },
    # --- Module 3: hashing.py (5 tests) ---
    {
        "nodeid": "tests/test_hashing.py::test_fips_180_4_sha256_known_answer_vectors",
        "module": "hashing.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-05"],
        "user_story": "US-3",
        "objective": "Verify SHA-256 digest computation against official NIST FIPS 180-4 empty, single-block, and multi-block vectors.",
        "expected": "Hex digests match all three FIPS 180-4 CAVP reference vectors bit-for-bit.",
    },
    {
        "nodeid": "tests/test_hashing.py::test_rfc_4231_hmac_sha256_known_answer_vectors",
        "module": "hashing.py",
        "category": "Known-Answer Test",
        "requirements": ["FR-05"],
        "user_story": "US-3",
        "objective": "Verify HMAC-SHA256 computation and verification against IETF RFC 4231 Test Cases 1 and 2.",
        "expected": "Computed MACs match RFC 4231 hex vectors exactly and verify True in both hex and bytes forms.",
    },
    {
        "nodeid": "tests/test_hashing.py::test_file_sha256_and_hmac_tamper_detection",
        "module": "hashing.py",
        "category": "Functional & Security",
        "requirements": ["FR-05"],
        "user_story": "US-3",
        "objective": "Verify streaming multi-chunk file SHA-256 and HMAC-SHA256 computation and 1-bit tamper detection.",
        "expected": "File digests match in-memory hashes; 1-bit file mutation causes False return and IntegrityError in strict mode.",
    },
    {
        "nodeid": "tests/test_hashing.py::test_constant_time_compare_digest_is_invoked",
        "module": "hashing.py",
        "category": "Security / Negative",
        "requirements": ["FR-05"],
        "user_story": "US-3",
        "objective": "Prove via monkeypatch spy that SHA-256 and HMAC-SHA256 verifiers delegate to hmac.compare_digest.",
        "expected": "Both verification calls invoke hmac.compare_digest exactly once; empty HMAC key raises ValidationError.",
    },
    {
        "nodeid": "tests/test_hashing.py::test_hashing_validation_and_malformed_inputs",
        "module": "hashing.py",
        "category": "Input Validation",
        "requirements": ["FR-05"],
        "user_story": "US-3",
        "objective": "Verify defensive handling of invalid hex strings, truncated digests, missing files, and invalid types.",
        "expected": "Malformed hex/length returns False safely; missing files, zero chunk size, empty key, or bad types raise ValidationError.",
    },
    # --- Module 4: key_management.py (5 tests) ---
    {
        "nodeid": "tests/test_key_management.py::test_keystore_lifecycle_wrong_password_and_metadata_tamper",
        "module": "key_management.py",
        "category": "Functional & Security",
        "requirements": ["FR-06"],
        "user_story": "US-4",
        "objective": "Verify scrypt KeyStore initialization, disk confidentiality, wrong-password rejection, and metadata AAD tamper detection.",
        "expected": "No plaintext private key on disk; reload decrypts cleanly; wrong password or altered expires_at raises KeyStoreError.",
    },
    {
        "nodeid": "tests/test_key_management.py::test_session_key_wrap_unwrap_and_signature_validation",
        "module": "key_management.py",
        "category": "Functional & Security",
        "requirements": ["FR-07"],
        "user_story": "US-2",
        "objective": "Verify RSA-OAEP session key wrapping with sender RSA-PSS signature serialization and wrong-sender rejection.",
        "expected": "Valid envelope unwraps exact 32-byte key and zeroes buffer; mismatched sender public key raises SignatureVerificationError.",
    },
    {
        "nodeid": "tests/test_key_management.py::test_public_key_registry_blocks_key_substitution",
        "module": "key_management.py",
        "category": "Security / Negative",
        "requirements": ["FR-08"],
        "user_story": "US-4",
        "objective": "Verify PublicKeyRegistry pins SHA-256 fingerprints, derives 3-group safety numbers, and blocks silent MITM key swaps.",
        "expected": "Legitimate key verifies across persistence reload; registering Mallory's key for Alice raises KeySubstitutionError.",
    },
    {
        "nodeid": "tests/test_key_management.py::test_key_rotation_and_expiry_lifecycle",
        "module": "key_management.py",
        "category": "Functional & Security",
        "requirements": ["FR-09"],
        "user_story": "US-4",
        "objective": "Verify symmetric/RSA key rotation, revocation blocking, archival decryption opt-in, and TTL expiration enforcement.",
        "expected": "Rotated key blocked by default but decrypts archival ciphertext when allowed; revoked or expired keys raise KeyExpiredError.",
    },
    {
        "nodeid": "tests/test_key_management.py::test_ephemeral_key_buffer_zeroes_on_exit",
        "module": "key_management.py",
        "category": "Security / Negative",
        "requirements": ["FR-09"],
        "user_story": "US-4",
        "objective": "Verify ephemeral_key_buffer wipes mutable bytearray secrets on exit and rejects immutable bytes objects.",
        "expected": "Buffer contains all zero bytes after context exit; calling secure_zero on immutable bytes raises ValidationError.",
    },
    # --- Module 5: authentication.py (3 tests) ---
    {
        "nodeid": "tests/test_authentication.py::test_registration_no_plaintext_password_and_login",
        "module": "authentication.py",
        "category": "Functional & Security",
        "requirements": ["FR-10"],
        "user_story": "US-5",
        "objective": "Verify salted scrypt registration writes zero plaintext passwords, authenticates valid users, and rejects duplicates/unknowns.",
        "expected": "Plaintext absent from users.json; valid login succeeds; duplicate registration raises ValidationError; unknown user fails.",
    },
    {
        "nodeid": "tests/test_authentication.py::test_exponential_backoff_lockout_and_recovery",
        "module": "authentication.py",
        "category": "Security / Negative",
        "requirements": ["FR-11"],
        "user_story": "US-5",
        "objective": "Verify exponential backoff schedule (0.5s to 8s), 5-failure temporary lockout, and automatic post-expiry recovery.",
        "expected": "Sleeps follow [0.5, 1, 2, 4, 8]s; 5th failure raises AccountLockedError blocking even valid password until expiry.",
    },
    {
        "nodeid": "tests/test_authentication.py::test_challenge_response_replay_expiry_and_binding_protection",
        "module": "authentication.py",
        "category": "Security / Negative",
        "requirements": ["FR-12"],
        "user_story": "US-5",
        "objective": "Verify zero-password RSA-PSS challenge-response blocks replay, cross-session forwarding, expiry, and rogue keys.",
        "expected": "First valid signature succeeds; replay, wrong channel_binding, expired challenge, or Mallory signature raises AuthenticationFailedError.",
    },
    # --- Module 6: internet_services.py (5 tests) ---
    {
        "nodeid": "tests/test_internet_services.py::test_secure_channel_handshake_key_isolation_and_mitm_rejection",
        "module": "internet_services.py",
        "category": "Integration & Security",
        "requirements": ["FR-13"],
        "user_story": "US-6",
        "objective": "Verify ECDHE-RSA handshake derives matching session_id, isolates directional keys, and rejects rogue server keys.",
        "expected": "send_key != recv_key and encrypted JSON succeeds; MITM server presenting Mallory's key raises HandshakeError.",
    },
    {
        "nodeid": "tests/test_internet_services.py::test_secure_channel_replay_reordering_and_bit_tamper_rejected",
        "module": "internet_services.py",
        "category": "Security / Negative",
        "requirements": ["FR-14"],
        "user_story": "US-6",
        "objective": "Simulate an active Dolev-Yao wire attacker replaying frame 0, skipping frame 1, and flipping bits in frame 1.",
        "expected": "Replay and reorder raise ReplayOrReorderError; bit flip raises DecryptionError without advancing _recv_seq; genuine frame 1 still succeeds.",
    },
    {
        "nodeid": "tests/test_internet_services.py::test_full_end_to_end_two_clients_chat_and_file_transfer",
        "module": "internet_services.py",
        "category": "Integration / E2E",
        "requirements": ["FR-13", "FR-15", "FR-16"],
        "user_story": "US-6",
        "objective": "Execute full Alice-and-Bob TCP lifecycle across KeyStore, UserDB, challenge-response, direct/broadcast chat, and 90 KB file transfer.",
        "expected": "Both clients authenticate, exchange direct/broadcast messages, server returns verified=True SHA-256 ACK, and no plaintext password on disk.",
    },
    {
        "nodeid": "tests/test_internet_services.py::test_concurrent_12_clients_chat_and_upload_stress",
        "module": "internet_services.py",
        "category": "Concurrency / Stress",
        "requirements": ["FR-13", "FR-15"],
        "user_story": "US-6",
        "objective": "Connect 12 authenticated TCP clients simultaneously via threading.Barrier and broadcast concurrent messages.",
        "expected": "Zero connection errors across 12 threads; client_00 receives all 12 distinct broadcast payloads intact.",
    },
    {
        "nodeid": "tests/test_internet_services.py::test_chat_callback_and_signed_file_transfer_rejections",
        "module": "internet_services.py",
        "category": "Security / Negative",
        "requirements": ["FR-15", "FR-16"],
        "user_story": "US-6",
        "objective": "Verify live on_chat_message callback, path-traversal filename blocking (../evil.txt), and forged RSA-PSS file manifest rejection.",
        "expected": "Live callback fires on message; traversal filename and Mallory-signed manifest both raise ProtocolError.",
    },
    # --- Module 6 Vault & CLI: internet_services.py / cli.py (2 tests) ---
    {
        "nodeid": "tests/test_vault_and_cli.py::test_encrypted_file_vault_lifecycle_tamper_and_rotation",
        "module": "internet_services.py",
        "category": "Functional & Security",
        "requirements": ["FR-17"],
        "user_story": "US-6",
        "objective": "Verify EncryptedFileVault init, confidential blob storage, extraction, wrong-password denial, key rotation, and HMAC manifest tamper detection.",
        "expected": "Plaintext absent from .vault blob; extraction and rotated extraction match SHA-256; wrong password raises KeyStoreError; tampered manifest raises IntegrityError.",
    },
    {
        "nodeid": "tests/test_vault_and_cli.py::test_cli_subcommands_end_to_end",
        "module": "cli.py",
        "category": "Integration / E2E",
        "requirements": ["FR-18"],
        "user_story": "US-6",
        "objective": "Exercise all CLI subcommands (cipher, pkey, hash, keystore, registry, auth, vault), error exit codes, and __main__ entrypoint.",
        "expected": "All valid subcommands return exit code 0 with verified output; mismatch returns 1; security error returns 2.",
    },
]


def _classname_to_nodeid(classname: str, name: str) -> str:
    # pytest junit classname looks like "tests.test_block_cipher" -> "tests/test_block_cipher.py"
    rel = classname.replace(".", "/") + ".py"
    return f"{rel}::{name}"


def main() -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        junit_path = tmp_dir / "junit.xml"
        cov_json_path = tmp_dir / "coverage.json"

        cmd = [
            sys.executable,
            "-m",
            "pytest",
            "-v",
            f"--junitxml={junit_path}",
            "--cov=secure_comm_suite",
            f"--cov-report=json:{cov_json_path}",
        ]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        print(res.stdout)
        if res.stderr:
            print(res.stderr, file=sys.stderr)
        if res.returncode != 0:
            raise RuntimeError(f"pytest failed with exit code {res.returncode}")

        # Parse JUnit XML for per-test status and duration
        tree = ET.parse(junit_path)
        root_el = tree.getroot()
        suite_el = root_el.find("testsuite") if root_el.tag == "testsuites" else root_el
        assert suite_el is not None

        executed: dict[str, dict[str, object]] = {}
        passed = 0
        failed = 0
        for tc in suite_el.findall("testcase"):
            nodeid = _classname_to_nodeid(tc.attrib["classname"], tc.attrib["name"])
            dur = round(float(tc.attrib.get("time", "0.0")), 4)
            is_fail = tc.find("failure") is not None or tc.find("error") is not None
            is_skip = tc.find("skipped") is not None
            if is_fail:
                status = "FAILED"
                failed += 1
            elif is_skip:
                status = "SKIPPED"
            else:
                status = "PASSED"
                passed += 1
            executed[nodeid] = {"status": status, "duration_s": dur}

        meta_nodeids = [str(m["nodeid"]) for m in TEST_METADATA]
        if set(meta_nodeids) != set(executed.keys()):
            missing = set(executed.keys()) - set(meta_nodeids)
            extra = set(meta_nodeids) - set(executed.keys())
            raise RuntimeError(f"Catalog mismatch! missing={missing}, extra={extra}")

        catalog: list[dict[str, object]] = []
        for idx, meta in enumerate(TEST_METADATA, start=1):
            nid = str(meta["nodeid"])
            run_info = executed[nid]
            entry = {
                "tc_id": f"TC-{idx:02d}",
                "nodeid": nid,
                "test_name": nid.split("::", 1)[1],
                "module": meta["module"],
                "category": meta["category"],
                "requirements": meta["requirements"],
                "user_story": meta["user_story"],
                "objective": meta["objective"],
                "expected": meta["expected"],
                "status": run_info["status"],
                "duration_s": run_info["duration_s"],
            }
            catalog.append(entry)

        CATALOG_PATH.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")

        # Parse coverage JSON and update test_summary.json
        cov = json.loads(cov_json_path.read_text(encoding="utf-8"))
        total_dur = round(float(suite_el.attrib.get("time", "0.0")), 2)
        files_summary: dict[str, dict[str, object]] = {}
        for fpath, fdata in sorted(cov["files"].items()):
            s = fdata["summary"]
            files_summary[fpath] = {
                "statements": s["num_statements"],
                "covered": s["covered_lines"],
                "missing": s["missing_lines"],
                "percent_covered": round(float(s["percent_covered"]), 1),
            }
        tot = cov["totals"]
        summary = {
            "pytest_passed": passed,
            "pytest_failed": failed,
            "pytest_warnings": 0,
            "pytest_duration_s": total_dur,
            "totals": {
                "statements": tot["num_statements"],
                "covered": tot["covered_lines"],
                "missing": tot["missing_lines"],
                "percent_covered": round(float(tot["percent_covered"]), 1),
            },
            "files": files_summary,
        }
        SUMMARY_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {len(catalog)} test cases -> {CATALOG_PATH}")
        print(f"Updated live coverage summary ({summary['totals']['percent_covered']}%) -> {SUMMARY_PATH}")


if __name__ == "__main__":
    main()
