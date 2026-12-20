# Secure Communication Suite (`secure_comm_suite`)

**Course:** CSE461 — Cryptography and Security (Fall 2026)  
**Institution:** Ain Shams University, Faculty of Engineering, Computer and Systems Engineering Department  
**Supervisors:** Prof. Ayman Bahaa Eldin & Dr. Islam Tharwat Abdel Halim  
**Team:** Team CipherGuard — Ahmed Mostafa Gomaa (`23P0375`), Nagy Ahmed Nagy (`23P0365`), Abderahman Mohamed Mahmoud Salah Eldin (`23P0370`), Abdelrahman Mohamed Bahig (`23P0390`)

---

## Overview

The **Secure Communication Suite** is a modular Python 3.11+ cryptographic application protecting data in transit and at rest across six tightly integrated modules plus an isolated educational cipher reference:

1. **Module 1 — Block Cipher (`src/secure_comm_suite/block_cipher.py`)**: Production **AES-256-GCM** (NIST SP 800-38D) message and streaming file encryption with fresh 96-bit CSPRNG nonces, atomic verified file decryption, and thread-safe `EncryptionWorker` / `DecryptionWorker` queue workers repairing the course skeleton's single-cipher reuse bug (supporting both `GCM` and `EAX`).
   - **Educational AES-128 (`src/secure_comm_suite/aes_educational.py`)**: Isolated from-scratch FIPS 197 AES-128 (`KeyExpansion`, `SubBytes`, `ShiftRows`, `MixColumns`, `AddRoundKey`, algebraic GF(2⁸) S-Box), explicitly marked **EDUCATIONAL ONLY** and verified against FIPS 197 & PyCryptodome.
2. **Module 2 — Public Key (`src/secure_comm_suite/public_key.py`)**: **RSA-3072** (`e = 65537`) with **OAEP-SHA256** key encapsulation, **PSS-SHA256** digital signatures, and ephemeral **ECDH P-256** key agreement.
3. **Module 3 — Hashing & Integrity (`src/secure_comm_suite/hashing.py`)**: **SHA-256** (FIPS 180-4) and **HMAC-SHA256** (RFC 2104) for byte payloads and streamed files with mandatory constant-time `hmac.compare_digest` verification.
4. **Module 4 — Key Management (`src/secure_comm_suite/key_management.py`)**: `scrypt`-encrypted on-disk `KeyStore` (`N=16384, r=8, p=1`, AES-256-GCM with metadata bound as AAD), RSA-OAEP+PSS session key wrapping, `PublicKeyRegistry` with SHA-256 fingerprints and 12-digit (~40-bit) safety numbers to defeat key substitution, key expiry/rotation, and best-effort `bytearray` memory zeroization (`secure_zero`).
5. **Module 5 — Authentication (`src/secure_comm_suite/authentication.py`)**: Per-user salted `scrypt` `UserDatabase` (zero plaintext passwords, dummy hash anti-enumeration), progressive exponential backoff + 5-attempt lockout, and zero-password **RSA-3072-PSS challenge-response** bound to the channel `session_id`.
6. **Module 6 — Internet Services & At-Rest Vault (`src/secure_comm_suite/internet_services.py`)**: Authenticated **ECDHE-RSA `SecureChannel`** (`HKDF-SHA256` directional keys, mutual `Finished`, monotonic sequence numbers defeating replay and reordering), multi-client `SecureChatServer` / `SecureChatClient` supporting concurrent chat and binary-chunk RSA-PSS-signed SHA-256-verified file transfer, and `EncryptedFileVault` with HMAC-authenticated manifests, key rotation, and secure file erasure (`remove_file`).

---

## Repository Structure

```text
├── src/secure_comm_suite/
│   ├── __init__.py
│   ├── __main__.py
│   ├── exceptions.py
│   ├── block_cipher.py
│   ├── aes_educational.py
│   ├── public_key.py
│   ├── hashing.py
│   ├── key_management.py
│   ├── authentication.py
│   ├── internet_services.py
│   └── cli.py
├── tests/
│   ├── conftest.py
│   ├── test_aes_educational.py
│   ├── test_block_cipher.py
│   ├── test_public_key.py
│   ├── test_hashing.py
│   ├── test_key_management.py
│   ├── test_authentication.py
│   ├── test_internet_services.py
│   └── test_vault_and_cli.py
├── docs/
│   ├── PROJECT_PLAN_AND_TASKS.md
│   ├── SRS_AND_DESIGN.md
│   ├── LIVE_DEMO_SCRIPT.md
│   ├── test_case_catalog.json
│   ├── test_summary.json
│   ├── benchmark_results.json
│   ├── latex/
│   └── diagrams/
├── examples/
│   ├── demo_walkthrough.py
│   └── benchmark.py
├── scripts/
├── pyproject.toml
└── requirements.txt
```

---

## Installation

```bash
python -m pip install -r requirements.txt
python -m pip install --no-build-isolation --no-deps -e .
```

---

## Running Tests & Benchmarks

```bash
# Run full automated test suite with statement coverage
python -m pytest -v --cov=secure_comm_suite --cov-report=term-missing

# Run the full 6-module end-to-end live walkthrough demo
python examples/demo_walkthrough.py

# Run reproducible performance benchmarks (writes docs/benchmark_results.json)
python examples/benchmark.py
```

---

## CLI Usage Examples

```bash
# Educational FIPS-197 AES-128 round trace
python -m secure_comm_suite cipher aes-edu-demo

# Generate RSA-3072 keys and inspect SHA-256 fingerprint
python -m secure_comm_suite pkey keygen --priv-out alice.pem --pub-out alice.pub.pem
python -m secure_comm_suite keystore fingerprint --pub alice.pub.pem

# Manage EncryptedFileVault (data at rest)
python -m secure_comm_suite vault init --dir ./my_vault
python -m secure_comm_suite vault add --dir ./my_vault --file ./secret.pdf
python -m secure_comm_suite vault extract --dir ./my_vault --name secret.pdf --out ./restored.pdf

# Start SecureChatServer & connect clients
python -m secure_comm_suite server --host 127.0.0.1 --port 9443 --server-priv srv.pem --server-pub srv.pub.pem --db users.json --storage ./rx
python -m secure_comm_suite chat --host 127.0.0.1 --port 9443 --user alice --priv alice.pem --server-pub srv.pub.pem
python -m secure_comm_suite transfer --host 127.0.0.1 --port 9443 --user alice --priv alice.pem --server-pub srv.pub.pem --file ./report.pdf
```
