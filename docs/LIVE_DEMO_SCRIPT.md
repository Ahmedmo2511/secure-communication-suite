# Live Classroom Demonstration Script (All 4 Phases)
## CSE461: Secure Communication Suite — Team CipherGuard

This script provides exact commands and presenter cues for live demonstration during project defense.

---

### Part A — Instant Full-Suite Automated Demo (~3 Seconds)
Run the automated 6-module showcase covering AES-256-GCM, worker queues, FIPS-197 AES-128, RSA-3072 OAEP/PSS, HMAC-SHA256, `scrypt` KeyStore, key rotation, MITM substitution blocking, live TCP `SecureChatServer` between Alice and Bob, SHA-256-verified file transfer, and `EncryptedFileVault`:
```bash
python examples/demo_walkthrough.py
```

---

### Part B — Interactive Multi-Terminal Classroom Demo (Chat, File Transfer & Tamper Rejection)

#### Step 1: Provision Demo Keys, User Database & Server Storage (Terminal 1)
```bash
mkdir demo_env
python -m secure_comm_suite pkey keygen --priv-out demo_env/srv.pem --pub-out demo_env/srv.pub.pem
python -m secure_comm_suite pkey keygen --priv-out demo_env/alice.pem --pub-out demo_env/alice.pub.pem
python -m secure_comm_suite pkey keygen --priv-out demo_env/bob.pem --pub-out demo_env/bob.pub.pem

python -m secure_comm_suite keystore fingerprint --pub demo_env/srv.pub.pem
python -m secure_comm_suite auth register --db demo_env/users.json --user alice --pub demo_env/alice.pub.pem
python -m secure_comm_suite auth register --db demo_env/users.json --user bob --pub demo_env/bob.pub.pem
```

#### Step 2: Launch `SecureChatServer` (Terminal 1)
```bash
python -m secure_comm_suite server --host 127.0.0.1 --port 9443 --server-id asu-srv --server-priv demo_env/srv.pem --server-pub demo_env/srv.pub.pem --db demo_env/users.json --storage demo_env/server_rx
```
*Presenter Cue:* Point out that `demo_env/users.json` stores only 16-byte random salts and `scrypt` digests — zero plaintext passwords.

#### Step 3: Connect Alice & Bob via Zero-Password Challenge-Response (Terminals 2 & 3)
Terminal 2 (Alice):
```bash
python -m secure_comm_suite chat --host 127.0.0.1 --port 9443 --user alice --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem
```
Terminal 3 (Bob):
```bash
python -m secure_comm_suite chat --host 127.0.0.1 --port 9443 --user bob --priv demo_env/bob.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem
```
Inside Alice's chat prompt, run `/users`, send `@bob Hello from CSE461!`, and send a broadcast message.

#### Step 4: Verified Secure File Transfer (Terminal 4)
```bash
python -m secure_comm_suite transfer --host 127.0.0.1 --port 9443 --user alice --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem --file README.md
```
*Presenter Cue:* Show the returned JSON ACK containing `"verified": true` and the SHA-256 digest matching `demo_env/server_rx/alice_README.md`.

#### Step 5: Data-at-Rest EncryptedFileVault & Educational AES-128 Trace
```bash
python -m secure_comm_suite vault init --dir demo_env/vault
python -m secure_comm_suite vault add --dir demo_env/vault --file README.md --name README.md
python -m secure_comm_suite vault list --dir demo_env/vault
python -m secure_comm_suite vault rotate-key --dir demo_env/vault --new-id vault-k2
python -m secure_comm_suite vault extract --dir demo_env/vault --name README.md --out demo_env/restored_README.md
python -m secure_comm_suite vault remove --dir demo_env/vault --name README.md

python -m secure_comm_suite cipher aes-edu-demo
```

#### Step 6: Verification & Cleanup
```bash
python -m pytest -v
```
*(Delete `demo_env/` after class demo so temporary keys are never kept or committed.)*
