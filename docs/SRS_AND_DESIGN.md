# Software Requirements Specification (SRS) & System Design
## CSE461: Cryptography and Security — Secure Communication Suite

**Version:** 1.1  
**Date:** Fall 2026 (Due December 18, 2026)  
**Team:** Team CipherGuard (`23P0375`, `23P0365`, `23P0370`, `23P0390`)

---

## 1. System Overview & Architectural Layers

The **Secure Communication Suite (`secure_comm_suite`)** is structured into four cleanly separated architectural layers plus an isolated educational reference module:

1. **Layer 1 — Cryptographic Primitives (`block_cipher.py`, `public_key.py`, `hashing.py`):** Provides authenticated symmetric encryption (AES-256-GCM / EAX + thread-safe queue workers), asymmetric encryption and signatures (RSA-3072 OAEP-SHA256 & PSS-SHA256 + ECDH P-256 ephemeral agreement), and SHA-256 / HMAC-SHA256 integrity verification with constant-time comparison.
2. **Layer 2 — Key Lifecycle & Identity (`key_management.py`, `authentication.py`):** Manages CSPRNG key generation, `scrypt`-encrypted keystore persistence, RSA-wrapped session key distribution, fingerprint verification via `PublicKeyRegistry`, rotation/expiry, best-effort memory wiping, salted `scrypt` password storage, progressive lockout, and replay-protected RSA-PSS challenge-response.
3. **Layer 3 — Network & At-Rest Security Services (`internet_services.py`):** Integrates Layers 1–2 into an authenticated ECDHE-RSA `SecureChannel` with directional `HKDF-SHA256` keys and sequence-numbered anti-replay/reordering AES-256-GCM records, powering a multi-client chat & file transfer server and an `EncryptedFileVault` for data at rest.
4. **Layer 4 — Presentation & Tooling (`cli.py`, `examples/`):** Unified CLI (`python -m secure_comm_suite`) and runnable demonstration/benchmark harnesses.
5. **Isolated Educational Reference (`aes_educational.py`):** Pure-Python from-scratch FIPS-197 AES-128 (`KeyExpansion`, `SubBytes`, `ShiftRows`, `MixColumns`, `AddRoundKey`), explicitly labeled **EDUCATIONAL ONLY** and never imported by production code.

---

## 2. Software Requirements Specification (SRS)

### 2.1 Functional Requirements

| ID | Requirement Description | Module |
| :---: | :--- | :--- |
| **FR-01** | Encrypt and decrypt messages and files using **AES-256-GCM** with a unique 96-bit CSPRNG nonce per operation and 128-bit tag verification. | `block_cipher.py` |
| **FR-02** | Repair and extend the course skeleton `EncryptionWorker` and implement `DecryptionWorker` as thread-safe queue workers creating a fresh cipher/nonce per message. | `block_cipher.py` |
| **FR-03** | Provide an educational from-scratch **AES-128** cipher implementing `KeyExpansion`, `SubBytes`, `ShiftRows`, `MixColumns`, and `AddRoundKey`, validated against FIPS-197 vectors. | `aes_educational.py` |
| **FR-04** | Generate **3072-bit RSA** keypairs (`e=65537`) and perform **OAEP-SHA256** key encapsulation and **PSS-SHA256** signing/verification. | `public_key.py` |
| **FR-05** | Compute and verify **SHA-256** digests and **HMAC-SHA256** tags for byte payloads and streamed files using constant-time `hmac.compare_digest`. | `hashing.py` |
| **FR-06** | Store symmetric and RSA private keys in an on-disk `KeyStore` encrypted with AES-256-GCM under a `scrypt`-derived master key with metadata bound as AAD. | `key_management.py` |
| **FR-07** | Wrap/unwrap fresh symmetric session keys under recipient RSA-3072-OAEP public keys with optional sender RSA-3072-PSS signatures. | `key_management.py` |
| **FR-08** | Maintain a `PublicKeyRegistry` computing SHA-256 fingerprints and rejecting silent key substitution attempts. | `key_management.py` |
| **FR-09** | Enforce key TTL expiration, atomic key rotation (retaining rotated decryption access while blocking retired keys for new encryption), and best-effort `bytearray` memory zeroization. | `key_management.py` |
| **FR-10** | Register and authenticate users with per-user 16B random salts and `scrypt`, storing zero plaintext passwords on disk. | `authentication.py` |
| **FR-11** | Enforce exponential backoff delays and temporary account lockout after repeated failed authentication attempts. | `authentication.py` |
| **FR-12** | Authenticate remote clients over network sockets via RSA-3072-PSS signatures over single-use server nonces bound to the channel `session_id` (zero passwords on wire). | `authentication.py` |
| **FR-13** | Establish an authenticated `SecureChannel` via RSA-PSS-signed ECDHE (P-256) and `HKDF-SHA256`, protecting every record with AES-256-GCM bound to a strictly monotonic sequence number. | `internet_services.py` |
| **FR-14** | Reject any replayed, dropped, reordered, or bit-tampered channel record immediately. | `internet_services.py` |
| **FR-15** | Run a multi-client TCP secure chat server supporting simultaneous clients, broadcast messages, direct `@user` messages, and online user queries. | `internet_services.py` |
| **FR-16** | Support chunked binary file transfer over `SecureChannel` with RSA-PSS manifest signing, path-traversal sanitization, and end-to-end SHA-256 integrity verification. | `internet_services.py` |
| **FR-17** | Protect data at rest through an `EncryptedFileVault` storing AES-256-GCM encrypted files, an HMAC-authenticated manifest, vault key rotation, and zero-overwrite removal. | `internet_services.py` |
| **FR-18** | Expose all six modules, vault management, key registry, server, client, and educational demo through a unified CLI (`scs` / `python -m secure_comm_suite`). | `cli.py` |

### 2.2 Non-Functional Requirements

| ID | Category | Requirement |
| :---: | :--- | :--- |
| **NFR-01** | Security Hygiene | Never use ECB mode, never hard-code keys/passwords, never log secret key material or plaintext passwords, validate all inputs and sizes. |
| **NFR-02** | Error Safety | Raise domain exceptions (`DecryptionError`, `AuthenticationFailedError`, etc.) without exposing internal key bytes or oracle specifics. |
| **NFR-03** | Concurrency | Thread-safe access to queues, shared user database, challenge table, channel read/write locks, and multi-client socket handlers. |
| **NFR-04** | Compatibility | Target Python 3.11+ using `PyCryptodome` (`Crypto.*` namespace) and Python standard library (`hashlib`, `hmac`, `secrets`, `socket`). |
| **NFR-05** | Maintainability | Full PEP 484 type annotations, Google-style docstrings, modular package structure, and clear Git phase history. |
| **NFR-06** | Verification | Automated `pytest` suite covering KATs, round-trips, bit-flip tampering, replay/reordering, lockout, concurrency, and E2E flows with coverage reporting. |

---

## 3. Threat Model (Dolev-Yao & STRIDE)

We evaluate the system under a **Dolev-Yao active network adversary** capable of eavesdropping, intercepting, modifying, delaying, replaying, reordering, or injecting arbitrary TCP frames between clients and server, combined with a **local filesystem attacker** who obtains read access to stored user databases, encrypted keystores, or encrypted vault archives without knowing the user's master password or private keys.

| STRIDE Threat | Concrete Attack Vector | Implemented Countermeasure |
| :--- | :--- | :--- |
| **Spoofing** | Rogue server impersonation (MITM) or spoofed client login | Server signs ECDHE key exchange with RSA-3072-PSS verified against `PublicKeyRegistry` fingerprint; client signs `session_id`-bound server nonce via RSA-PSS. |
| **Tampering** | Bit flips in ciphertext, GCM tag, nonce, headers, files, or keystore metadata | AES-256-GCM 128-bit tags covering AAD (`seq_no`, `record_type`, `session_id`, keystore metadata); SHA-256 + HMAC-SHA256 manifest verification. |
| **Repudiation** | Denying origin of session key wrapping, handshake parameters, or file uploads | RSA-3072-PSS digital signatures over wrapped key envelopes, handshake transcripts (`ServerHello`), and `FILE_TRANSFER_INIT` manifests. |
| **Information Disclosure** | Passive sniffing, password database dump, or vault file theft | Ephemeral P-256 ECDHE forward secrecy + AES-256-GCM; per-user salted `scrypt` hashes; `scrypt`-wrapped `KeyStore` and AES-256-GCM `EncryptedFileVault`. |
| **Denial of Service** | Brute-force password guessing, oversized socket frame OOM | Exponential backoff + 5-attempt account lockout; strict `MAX_FRAME_SIZE` (16 MiB) framing check; password length cap (1024 B). |
| **Elevation / Replay** | Replaying captured login signatures or TCP channel packets, or reordering frames | Single-use consumed challenges bound to `session_id`; strict monotonic `_recv_seq == wire_seq` enforcement on `SecureChannel`. |

---

## 4. User Story Traceability Matrix

| # | Official User Story | Implementing Modules & Symbols | Verifying Automated Tests |
| :---: | :--- | :--- | :--- |
| **US-1** | *As a user, I want to encrypt my messages using a block cipher so that they can be securely transmitted.* | `block_cipher.py` (`encrypt_message`, `decrypt_message`, `encrypt_file`, `decrypt_file`, `EncryptionWorker`, `DecryptionWorker`); `aes_educational.py` | `tests/test_block_cipher.py`, `tests/test_aes_educational.py` |
| **US-2** | *As a user, I want to use public key cryptosystems to securely share keys with my communication partner.* | `public_key.py` (`generate_rsa_keypair`, `rsa_oaep_encrypt`, `rsa_oaep_decrypt`, `rsa_pss_sign`, `rsa_pss_verify`, ECDH P-256); `key_management.py` (`wrap_session_key`, `unwrap_session_key`) | `tests/test_public_key.py`, `tests/test_key_management.py` |
| **US-3** | *As a user, I want to verify the integrity of my received messages using hashing functions.* | `hashing.py` (`sha256_digest`, `sha256_file`, `verify_sha256`, `hmac_sha256`, `verify_hmac_sha256` with `hmac.compare_digest`) | `tests/test_hashing.py`, `tests/test_internet_services.py` |
| **US-4** | *As a user, I want to manage my cryptographic keys securely.* | `key_management.py` (`KeyStore`, `derive_key_scrypt`, `PublicKeyRegistry`, `rotate_symmetric_key`, `rotate_rsa_key`, `secure_zero`) | `tests/test_key_management.py` |
| **US-5** | *As a user, I want to authenticate myself to the system to ensure secure access.* | `authentication.py` (`UserDatabase`, `AuthenticationManager`, `register_user`, `authenticate_password`, `issue_challenge`, `sign_challenge`, `verify_challenge_response`) | `tests/test_authentication.py` |
| **US-6** | *As a user, I want to secure my internet services using the provided cryptographic modules.* | `internet_services.py` (`SecureChannel`, `SecureChatServer`, `SecureChatClient`, `EncryptedFileVault`); `cli.py` | `tests/test_internet_services.py`, `tests/test_vault_and_cli.py` |
