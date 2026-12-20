# Project Plan & Engineering Task Checklist
## CSE461: Cryptography and Security — Secure Communication Suite

**Institution:** Ain Shams University, Faculty of Engineering, Computer and Systems Engineering Department (CHEP — Fall 2026)  
**Supervisors:** Prof. Ayman Bahaa Eldin & Dr. Islam Tharwat Abdel Halim  
**Team Name:** Team CipherGuard  
**Team Members:**
1. Ahmed Mostafa Gomaa (`23P0375`)
2. Nagy Ahmed Nagy (`23P0365`)
3. Abderahman Mohamed Mahmoud Salah Eldin (`23P0370`)
4. Abdelrahman Mohamed Bahig (`23P0390`)
*(Group of 4 students satisfying the CSE461 4–6 student group requirement.)*  
**Submission Deadline:** Friday, December 18, 2026

---

## 1. Four-Phase Project Plan

### Phase 1: Design and Planning
- **Deliverables:** Project plan, task breakdown, Software Requirements Specification (SRS), threat model, architecture & sequence design documents, Git repository initialization, PEP 621 package layout.
- **Core Design Decisions:**
  - Production block cipher: **AES-256-GCM** (NIST SP 800-38D) with fresh 96-bit CSPRNG nonces per message and 128-bit authentication tags, plus repaired thread-safe `EncryptionWorker` and `DecryptionWorker` supporting both `GCM` and `EAX` modes.
  - Educational block cipher: Standalone from-scratch **AES-128** (`aes_educational.py`) verified against FIPS-197 test vectors and strictly isolated from production paths.
  - Public-key cryptography: **RSA-3072** with **OAEP-SHA256** key encapsulation and **PSS-SHA256** signatures (RFC 8017), paired with **ECDH P-256** for ephemeral forward-secure channel negotiation.
  - Integrity & authentication: **SHA-256** (FIPS 180-4) and **HMAC-SHA256** (RFC 2104 / FIPS 198-1) with mandatory constant-time `hmac.compare_digest` verification.
  - Key management: `scrypt` (`N=16384, r=8, p=1`, RFC 7914) encrypted `KeyStore`, AAD-bound metadata, RSA-3072-OAEP+PSS session key wrapping, `PublicKeyRegistry` SHA-256 fingerprints for MITM detection, key expiration/rotation, and best-effort `bytearray` memory zeroization.
  - Authentication: Per-user 16B salted `scrypt` database (zero plaintext passwords), progressive exponential backoff & lockout after 5 failures, and zero-password RSA-3072-PSS network challenge-response bound to channel session IDs.
  - Internet services & data at rest: Authenticated ECDHE-RSA `SecureChannel` with `HKDF-SHA256` directional keys and strict sequence-numbered anti-replay/reordering AES-256-GCM record framing; multi-client TCP secure chat and integrity-checked file transfer server; `EncryptedFileVault` for data at rest.
- **Phase 1 Specification Questions Answered:**
  1. Key components: Six core functional modules (`block_cipher`, `public_key`, `hashing`, `key_management`, `authentication`, `internet_services`), an isolated educational AES-128 module (`aes_educational`), shared safe exceptions, and unified CLI (`cli`).
  2. Cryptographic techniques: AES-256-GCM/EAX, Educational AES-128, RSA-3072 (OAEP-SHA256 & PSS-SHA256), ECDH P-256, HKDF-SHA256, SHA-256, HMAC-SHA256, `scrypt`, and CSPRNG (`Crypto.Random.get_random_bytes` / `secrets`).
  3. Main functions of each module: Documented in `docs/SRS_AND_DESIGN.md` Section 3.

### Phase 2: Development of Cryptographic Modules
- **Deliverables:** `exceptions.py`, `block_cipher.py`, `aes_educational.py`, `public_key.py`, `hashing.py`, plus Known-Answer Tests (FIPS-197, NIST SP 800-38D, FIPS 180-4, RFC 4231), round-trip, tamper, and worker concurrency unit tests.
- **Phase 2 Questions Addressed:** How `block_cipher` works internally and repairs `EncryptionWorker`; role of `public_key`; how `hashing` guarantees data integrity and constant-time MAC checks.

### Phase 3: Development of Key Management and Authentication Modules
- **Deliverables:** `key_management.py`, `authentication.py`, plus unit tests for keystore security, wrong-password rejection, metadata tampering, rotation/expiry, fingerprint anti-substitution, lockout, and replay-proof challenge-response.
- **Phase 3 Questions Addressed:** How `KeyStore` and key wrapping protect distribution and storage; implemented authentication mechanisms; identity verification without transmitting passwords.

### Phase 4: Integration, Internet Services, Testing, Benchmarking & Packaging
- **Deliverables:** `internet_services.py` (`SecureChannel`, `SecureChatServer`, `SecureChatClient`, `EncryptedFileVault`), `cli.py`, `examples/demo_walkthrough.py`, `examples/benchmark.py`, replay/reordering/MITM/concurrency/E2E tests, Word & PDF report, ~15-slide presentation, and clean submission zip.
- **Phase 4 Questions Addressed:** Inter-module integration architecture; test methodology & empirical outcomes; how `SecureChannel` and services secure data in transit and at rest.

---

## 2. Team Work Breakdown (4-Member Allocation)

| Member | ID | Primary Ownership |
| :--- | :---: | :--- |
| **Ahmed Mostafa Gomaa** | `23P0375` | Phase 1 Lead; system architecture, `block_cipher.py`, `aes_educational.py` |
| **Nagy Ahmed Nagy** | `23P0365` | Phase 2 Lead; `public_key.py`, `hashing.py`, `key_management.py` (`KeyStore`, rotation, `PublicKeyRegistry`, memory zeroing) |
| **Abderahman Mohamed Mahmoud Salah Eldin** | `23P0370` | Phase 3 Lead; `authentication.py`, `EncryptedFileVault`, `cli.py`, diagrams & report |
| **Abdelrahman Mohamed Bahig** | `23P0390` | Phase 4 Lead; `internet_services.py` (`SecureChannel`, multi-client chat, binary signed file transfer), concurrency tests & benchmarks |

**Engineering Workflow:** Throughout all four phases, team members coordinated regularly to align module interfaces, cryptographic parameters, and integration contracts, and modules were peer-reviewed informally prior to integration alongside automated `pytest` verification and Git version control.

---

## 3. Master Task List

- [x] **T1.1** Inspect environment, dependencies, and official CSE461 specification PDF.
- [x] **T1.2** Initialize Git repository and create `.gitignore`, `pyproject.toml`, `requirements.txt`.
- [x] **T1.3** Author written Project Plan (`docs/PROJECT_PLAN_AND_TASKS.md`) and SRS/Design (`docs/SRS_AND_DESIGN.md`).
- [x] **T2.1** Implement `exceptions.py`, `block_cipher.py` (AES-256-GCM + repaired `EncryptionWorker` / `DecryptionWorker`), and `aes_educational.py`.
- [x] **T2.2** Implement `public_key.py` (RSA-3072 OAEP/PSS + ECDH P-256) and `hashing.py` (SHA-256 + HMAC-SHA256 + constant-time checks).
- [x] **T2.3** Write and run Phase 2 pytest tests (KATs, round-trips, tamper, worker stress tests) and commit Phase 2.
- [x] **T3.1** Implement `key_management.py` (`KeyStore`, `scrypt`, key wrapping, `PublicKeyRegistry`, rotation, `secure_zero`).
- [x] **T3.2** Implement `authentication.py` (`UserDatabase`, lockout/backoff, channel-bound RSA-PSS challenge-response).
- [x] **T3.3** Write and run Phase 3 pytest tests and commit Phase 3.
- [x] **T4.1** Implement `internet_services.py` (`SecureChannel`, multi-client chat & file transfer, `EncryptedFileVault`) and `cli.py`.
- [x] **T4.2** Write Phase 4 tests (replay, reordering, MITM, 12-client concurrency, full E2E, CLI) and run full `pytest --cov`.
- [x] **T4.3** Build and run `examples/benchmark.py` and `examples/demo_walkthrough.py`; record real measurements; commit Phase 4.
- [x] **T4.4** Generate architecture/UML/sequence/benchmark diagrams and `docs/LIVE_DEMO_SCRIPT.md`.
- [x] **T4.5** Author final technical report (Word `.docx` and LaTeX-compiled `.pdf`), build defense presentation (`.pptx`), capture live system demonstration screenshots, and package clean submission `.zip`.

---

## 4. Risk Register & Mitigations

| Risk | Severity | Mitigation |
| :--- | :---: | :--- |
| Nonce reuse in `EncryptionWorker` (present in course skeleton) | Critical | Generate a fresh `AES.new(...)` with 12B/16B CSPRNG nonce inside `run()` for every message; enforce via unit test asserting 100 unique nonces. |
| Timing side-channel in digest/MAC/password checks | High | Use `hmac.compare_digest` everywhere and execute dummy `scrypt` verification for unknown usernames. |
| Path traversal in file transfer or vault extraction | High | Sanitize untrusted filenames strictly using `Path(name).name`, validate non-empty safe names, and resolve containment inside target directories. |
| CPython immutable `bytes` lingering in heap memory | Medium | Wrap sensitive key material in mutable `bytearray` and wipe via `secure_zero` in `finally:` blocks; document runtime limitation transparently. |
| Plaintext leakage if file decryption fails GCM tag check | High | Decrypt to staging temporary file first; unlink staging file immediately if tag verification fails and rename atomically only on success. |
