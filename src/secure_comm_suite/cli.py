"""Command Line Interface (CLI) for the Secure Communication Suite.

Exposes all six cryptographic and security modules plus the encrypted vault
and live network services under ``python -m secure_comm_suite`` (or ``scs``):
- ``cipher``: AES-256-GCM encryption/decryption and educational AES-128 trace
- ``pkey``: RSA-3072 keygen, PSS sign/verify, OAEP wrap/unwrap
- ``hash``: SHA-256 and HMAC-SHA256 digest & verification
- ``keystore``: scrypt-protected KeyStore management and key rotation
- ``auth``: User registration, password login, and challenge-response checks
- ``vault``: Data-at-rest EncryptedFileVault operations
- ``server`` / ``chat`` / ``transfer``: Live TCP SecureChatServer & client tools
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import asdict
import getpass
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from secure_comm_suite import aes_educational, block_cipher, hashing, public_key
from secure_comm_suite.authentication import (
    AuthenticationManager,
    UserDatabase,
    sign_challenge,
)
from secure_comm_suite.exceptions import CryptoSuiteError
from secure_comm_suite.internet_services import (
    EncryptedFileVault,
    SecureChatClient,
    SecureChatServer,
)
from secure_comm_suite.key_management import (
    KeyStore,
    PublicKeyRegistry,
    WrappedSessionKey,
    compute_public_key_fingerprint,
    compute_safety_numbers,
    secure_zero,
    unwrap_session_key,
    wrap_session_key,
)


def _prompt_secret(explicit: str | None, prompt: str) -> str:
    if explicit is not None:
        return explicit
    return getpass.getpass(prompt)


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI parser for all six suite modules."""
    parser = argparse.ArgumentParser(
        prog="scs",
        description="CSE461 Secure Communication Suite CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # 1. Block Cipher
    p_cipher = sub.add_parser("cipher", help="Module 1: AES-256-GCM & educational AES-128")
    sub_cipher = p_cipher.add_subparsers(dest="action", required=True)

    c_enc = sub_cipher.add_parser("encrypt-msg", help="Encrypt UTF-8 message with AES-256-GCM")
    c_enc.add_argument("--key-hex", required=True, help="32-byte (64-hex) AES-256 key")
    c_enc.add_argument("--message", required=True, help="Plaintext UTF-8 message")
    c_enc.add_argument("--aad", default="", help="Optional AAD string")

    c_dec = sub_cipher.add_parser("decrypt-msg", help="Decrypt AES-256-GCM JSON packet")
    c_dec.add_argument("--key-hex", required=True)
    c_dec.add_argument("--nonce-b64", required=True)
    c_dec.add_argument("--ciphertext-b64", required=True)
    c_dec.add_argument("--tag-b64", required=True)
    c_dec.add_argument("--aad", default="")

    c_ef = sub_cipher.add_parser("encrypt-file", help="Encrypt a file with AES-256-GCM")
    c_ef.add_argument("--key-hex", required=True)
    c_ef.add_argument("--input", required=True)
    c_ef.add_argument("--output", required=True)
    c_ef.add_argument("--aad", default="")

    c_df = sub_cipher.add_parser("decrypt-file", help="Decrypt a file with AES-256-GCM")
    c_df.add_argument("--key-hex", required=True)
    c_df.add_argument("--input", required=True)
    c_df.add_argument("--output", required=True)
    c_df.add_argument("--aad", default="")

    c_edu = sub_cipher.add_parser(
        "aes-edu-demo", help="Run educational FIPS-197 Appendix B AES-128 trace"
    )
    c_edu.add_argument(
        "--key-hex", default="2b7e151628aed2a6abf7158809cf4f3c"
    )
    c_edu.add_argument(
        "--block-hex", default="3243f6a8885a308d313198a2e0370734"
    )

    # 2. Public Key
    p_pkey = sub.add_parser("pkey", help="Module 2: RSA-3072 OAEP & PSS")
    sub_pkey = p_pkey.add_subparsers(dest="action", required=True)

    pk_gen = sub_pkey.add_parser("keygen", help="Generate RSA-3072 keypair")
    pk_gen.add_argument("--priv-out", required=True)
    pk_gen.add_argument("--pub-out", required=True)
    pk_gen.add_argument("--bits", type=int, default=3072)

    pk_sign = sub_pkey.add_parser("sign", help="Sign file with RSA-PSS-SHA256")
    pk_sign.add_argument("--priv", required=True)
    pk_sign.add_argument("--file", required=True)
    pk_sign.add_argument("--sig-out", required=True)

    pk_ver = sub_pkey.add_parser("verify", help="Verify RSA-PSS-SHA256 signature")
    pk_ver.add_argument("--pub", required=True)
    pk_ver.add_argument("--file", required=True)
    pk_ver.add_argument("--sig", required=True)

    pk_wrap = sub_pkey.add_parser("wrap-key", help="Wrap 32-byte key hex with RSA-OAEP")
    pk_wrap.add_argument("--recipient-pub", required=True)
    pk_wrap.add_argument("--key-hex", required=True)
    pk_wrap.add_argument("--out", required=True)

    pk_unwrap = sub_pkey.add_parser("unwrap-key", help="Unwrap RSA-OAEP session key envelope")
    pk_unwrap.add_argument("--priv", required=True)
    pk_unwrap.add_argument("--envelope", required=True)

    # 3. Hashing
    p_hash = sub.add_parser("hash", help="Module 3: SHA-256 & HMAC-SHA256")
    sub_hash = p_hash.add_subparsers(dest="action", required=True)

    h_sha = sub_hash.add_parser("sha256", help="Compute SHA-256 hex digest of a file")
    h_sha.add_argument("--file", required=True)

    h_vsha = sub_hash.add_parser("verify-sha256", help="Verify SHA-256 digest of a file")
    h_vsha.add_argument("--file", required=True)
    h_vsha.add_argument("--expected", required=True)

    h_mac = sub_hash.add_parser("hmac", help="Compute HMAC-SHA256 of a file")
    h_mac.add_argument("--key-hex", required=True)
    h_mac.add_argument("--file", required=True)

    h_vmac = sub_hash.add_parser("verify-hmac", help="Verify HMAC-SHA256 of a file")
    h_vmac.add_argument("--key-hex", required=True)
    h_vmac.add_argument("--file", required=True)
    h_vmac.add_argument("--expected", required=True)

    # 4. KeyStore
    p_ks = sub.add_parser("keystore", help="Module 4: scrypt KeyStore & lifecycle")
    sub_ks = p_ks.add_subparsers(dest="action", required=True)

    ks_init = sub_ks.add_parser("init", help="Initialize encrypted keystore")
    ks_init.add_argument("--path", required=True)
    ks_init.add_argument("--password")

    ks_gsym = sub_ks.add_parser("gen-sym", help="Create AES-256 key in keystore")
    ks_gsym.add_argument("--path", required=True)
    ks_gsym.add_argument("--key-id", required=True)
    ks_gsym.add_argument("--password")

    ks_grsa = sub_ks.add_parser("gen-rsa", help="Create RSA-3072 keypair in keystore")
    ks_grsa.add_argument("--path", required=True)
    ks_grsa.add_argument("--key-id", required=True)
    ks_grsa.add_argument("--password")

    ks_list = sub_ks.add_parser("list", help="List key metadata in keystore")
    ks_list.add_argument("--path", required=True)

    ks_rot = sub_ks.add_parser("rotate", help="Rotate symmetric or RSA key")
    ks_rot.add_argument("--path", required=True)
    ks_rot.add_argument("--old-id", required=True)
    ks_rot.add_argument("--new-id", required=True)
    ks_rot.add_argument("--password")

    ks_fp = sub_ks.add_parser("fingerprint", help="Show public key SHA-256 fingerprint")
    ks_fp.add_argument("--pub", required=True)

    ks_rev = sub_ks.add_parser("revoke", help="Revoke a key inside the keystore")
    ks_rev.add_argument("--path", required=True)
    ks_rev.add_argument("--key-id", required=True)
    ks_rev.add_argument("--password")

    ks_radd = sub_ks.add_parser("registry-add", help="Pin identity public key in PublicKeyRegistry")
    ks_radd.add_argument("--registry", required=True)
    ks_radd.add_argument("--identity", required=True)
    ks_radd.add_argument("--pub", required=True)
    ks_radd.add_argument("--allow-rotation", action="store_true")

    ks_rlist = sub_ks.add_parser("registry-list", help="List pinned identities and fingerprints")
    ks_rlist.add_argument("--registry", required=True)

    ks_rver = sub_ks.add_parser("registry-verify", help="Verify public key against pinned fingerprint")
    ks_rver.add_argument("--registry", required=True)
    ks_rver.add_argument("--identity", required=True)
    ks_rver.add_argument("--pub", required=True)

    # 5. Auth
    p_auth = sub.add_parser("auth", help="Module 5: User registration & login")
    sub_auth = p_auth.add_subparsers(dest="action", required=True)

    a_reg = sub_auth.add_parser("register", help="Register user in scrypt database")
    a_reg.add_argument("--db", required=True)
    a_reg.add_argument("--user", required=True)
    a_reg.add_argument("--pub", required=True)
    a_reg.add_argument("--password")

    a_log = sub_auth.add_parser("login", help="Verify username + password locally")
    a_log.add_argument("--db", required=True)
    a_log.add_argument("--user", required=True)
    a_log.add_argument("--password")

    a_cr = sub_auth.add_parser("challenge-demo", help="Verify RSA-PSS challenge-response")
    a_cr.add_argument("--db", required=True)
    a_cr.add_argument("--user", required=True)
    a_cr.add_argument("--priv", required=True)

    # 6. Vault
    p_vault = sub.add_parser("vault", help="Module 6: EncryptedFileVault at-rest storage")
    sub_vault = p_vault.add_subparsers(dest="action", required=True)

    v_init = sub_vault.add_parser("init", help="Initialize encrypted file vault")
    v_init.add_argument("--dir", required=True)
    v_init.add_argument("--password")

    v_add = sub_vault.add_parser("add", help="Encrypt and add file to vault")
    v_add.add_argument("--dir", required=True)
    v_add.add_argument("--file", required=True)
    v_add.add_argument("--name")
    v_add.add_argument("--password")

    v_ext = sub_vault.add_parser("extract", help="Verify and decrypt file from vault")
    v_ext.add_argument("--dir", required=True)
    v_ext.add_argument("--name", required=True)
    v_ext.add_argument("--out", required=True)
    v_ext.add_argument("--password")

    v_list = sub_vault.add_parser("list", help="List files inside vault")
    v_list.add_argument("--dir", required=True)
    v_list.add_argument("--password")

    v_rot = sub_vault.add_parser("rotate-key", help="Rotate active vault key and re-encrypt blobs")
    v_rot.add_argument("--dir", required=True)
    v_rot.add_argument("--new-id", required=True)
    v_rot.add_argument("--password")

    v_rm = sub_vault.add_parser("remove", help="Securely erase and remove a vault entry")
    v_rm.add_argument("--dir", required=True)
    v_rm.add_argument("--name", required=True)
    v_rm.add_argument("--password")

    # 6b. Live Server / Chat / File Transfer
    p_srv = sub.add_parser("server", help="Start SecureChatServer over TCP")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=9443)
    p_srv.add_argument("--server-id", default="scs-server")
    p_srv.add_argument("--server-priv", required=True)
    p_srv.add_argument("--server-pub", required=True)
    p_srv.add_argument("--db", required=True)
    p_srv.add_argument("--storage", required=True)

    p_chat = sub.add_parser("chat", help="Interactive secure chat client")
    p_chat.add_argument("--host", default="127.0.0.1")
    p_chat.add_argument("--port", type=int, default=9443)
    p_chat.add_argument("--user", required=True)
    p_chat.add_argument("--priv", required=True)
    p_chat.add_argument("--server-id", default="scs-server")
    p_chat.add_argument("--server-pub", required=True)

    p_tx = sub.add_parser("transfer", help="Send a verified file over SecureChannel")
    p_tx.add_argument("--host", default="127.0.0.1")
    p_tx.add_argument("--port", type=int, default=9443)
    p_tx.add_argument("--user", required=True)
    p_tx.add_argument("--priv", required=True)
    p_tx.add_argument("--server-id", default="scs-server")
    p_tx.add_argument("--server-pub", required=True)
    p_tx.add_argument("--file", required=True)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning POSIX exit status code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        if args.command == "cipher":
            if args.action == "encrypt-msg":
                pkt = block_cipher.encrypt_message(
                    bytes.fromhex(args.key_hex),
                    args.message.encode("utf-8"),
                    aad=args.aad.encode("utf-8"),
                )
                print(
                    json.dumps(
                        {
                            "nonce_b64": base64.b64encode(pkt.nonce).decode("ascii"),
                            "ciphertext_b64": base64.b64encode(pkt.ciphertext).decode("ascii"),
                            "tag_b64": base64.b64encode(pkt.tag).decode("ascii"),
                        },
                        indent=2,
                    )
                )
                return 0
            if args.action == "decrypt-msg":
                pt = block_cipher.decrypt_message(
                    bytes.fromhex(args.key_hex),
                    base64.b64decode(args.nonce_b64),
                    base64.b64decode(args.ciphertext_b64),
                    base64.b64decode(args.tag_b64),
                    aad=args.aad.encode("utf-8"),
                )
                print(pt.decode("utf-8"))
                return 0
            if args.action == "encrypt-file":
                pkt = block_cipher.encrypt_file(
                    bytes.fromhex(args.key_hex),
                    args.input,
                    args.output,
                    aad=args.aad.encode("utf-8"),
                )
                print(f"Encrypted -> {args.output} (tag={pkt.tag.hex()})")
                return 0
            if args.action == "decrypt-file":
                out = block_cipher.decrypt_file(
                    bytes.fromhex(args.key_hex),
                    args.input,
                    args.output,
                    expected_aad=args.aad.encode("utf-8"),
                )
                print(f"Decrypted & verified -> {out}")
                return 0
            if args.action == "aes-edu-demo":
                key = bytes.fromhex(args.key_hex)
                blk = bytes.fromhex(args.block_hex)
                ct, trace = aes_educational.aes128_encrypt_block_with_trace(key, blk)
                rec = aes_educational.aes128_decrypt_block(key, ct)
                print("WARNING: EDUCATIONAL AES-128 ONLY (NOT FOR PRODUCTION)")
                print(f"Plaintext : {blk.hex()}")
                print(f"Ciphertext: {ct.hex()}")
                print(f"Decrypted : {rec.hex()}")
                print(f"Trace steps recorded: {len(trace)}")
                return 0

        if args.command == "pkey":
            if args.action == "keygen":
                pair = public_key.generate_rsa_keypair(args.bits)
                Path(args.priv_out).write_bytes(pair.private_key_pem)
                Path(args.pub_out).write_bytes(pair.public_key_pem)
                print(
                    f"Generated RSA-{pair.key_bits} pair; "
                    f"fingerprint={compute_public_key_fingerprint(pair.public_key_pem)}"
                )
                return 0
            if args.action == "sign":
                sig = public_key.rsa_pss_sign(
                    Path(args.priv).read_bytes(), Path(args.file).read_bytes()
                )
                Path(args.sig_out).write_bytes(sig)
                print(f"Signed -> {args.sig_out}")
                return 0
            if args.action == "verify":
                ok = public_key.rsa_pss_verify(
                    Path(args.pub).read_bytes(),
                    Path(args.file).read_bytes(),
                    Path(args.sig).read_bytes(),
                )
                print("VALID" if ok else "INVALID")
                return 0 if ok else 1
            if args.action == "wrap-key":
                env = wrap_session_key(
                    bytes.fromhex(args.key_hex), Path(args.recipient_pub).read_bytes()
                )
                Path(args.out).write_text(json.dumps(env.to_dict(), indent=2), encoding="utf-8")
                print(f"Wrapped session key -> {args.out}")
                return 0
            if args.action == "unwrap-key":
                env = WrappedSessionKey.from_dict(
                    json.loads(Path(args.envelope).read_text(encoding="utf-8"))
                )
                buf = unwrap_session_key(env, Path(args.priv).read_bytes())
                try:
                    print(f"Unwrapped key ({len(buf)} bytes): {bytes(buf).hex()}")
                finally:
                    secure_zero(buf)
                return 0

        if args.command == "hash":
            if args.action == "sha256":
                print(hashing.sha256_file(args.file))
                return 0
            if args.action == "verify-sha256":
                ok = hashing.verify_file_sha256(args.file, args.expected)
                print("MATCH" if ok else "MISMATCH")
                return 0 if ok else 1
            if args.action == "hmac":
                print(hashing.hmac_sha256_file(bytes.fromhex(args.key_hex), args.file).hex())
                return 0
            if args.action == "verify-hmac":
                ok = hashing.verify_file_hmac_sha256(
                    bytes.fromhex(args.key_hex), args.file, args.expected
                )
                print("MATCH" if ok else "MISMATCH")
                return 0 if ok else 1

        if args.command == "keystore":
            if args.action == "fingerprint":
                pub = Path(args.pub).read_bytes()
                print(f"Fingerprint   : {compute_public_key_fingerprint(pub)}")
                print(f"Safety Numbers: {compute_safety_numbers(pub)}")
                return 0
            if args.action == "registry-add":
                reg = PublicKeyRegistry(args.registry)
                fp = reg.register_public_key(
                    args.identity,
                    Path(args.pub).read_bytes(),
                    allow_rotation=args.allow_rotation,
                )
                print(f"Pinned '{args.identity}' -> {fp}")
                return 0
            if args.action == "registry-list":
                reg = PublicKeyRegistry(args.registry)
                print(json.dumps(reg.list_identities(), indent=2))
                return 0
            if args.action == "registry-verify":
                reg = PublicKeyRegistry(args.registry)
                ok = reg.verify_public_key(args.identity, Path(args.pub).read_bytes())
                print("VERIFIED" if ok else "MISMATCH")
                return 0 if ok else 1
            ks = KeyStore(args.path)
            if args.action == "list":
                print(json.dumps([asdict(m) for m in ks.list_keys()], indent=2))
                return 0
            pw = _prompt_secret(args.password, "Keystore master password: ")
            if args.action == "init":
                ks.initialize(pw)
                print(f"Initialized keystore at {args.path}")
                return 0
            if args.action == "gen-sym":
                meta = ks.create_symmetric_key(args.key_id, pw)
                print(f"Created symmetric key '{meta.key_id}'")
                return 0
            if args.action == "gen-rsa":
                meta = ks.create_rsa_keypair(args.key_id, pw)
                print(f"Created RSA-3072 key '{meta.key_id}' ({meta.fingerprint})")
                return 0
            if args.action == "rotate":
                old_meta = ks.get_metadata(args.old_id)
                if old_meta.key_type == "symmetric":
                    new_meta = ks.rotate_symmetric_key(args.old_id, args.new_id, pw)
                else:
                    new_meta = ks.rotate_rsa_key(args.old_id, args.new_id, pw)
                print(f"Rotated '{args.old_id}' -> '{new_meta.key_id}'")
                return 0
            if args.action == "revoke":
                ks.revoke_key(args.key_id, pw)
                print(f"Revoked key '{args.key_id}'")
                return 0

        if args.command == "auth":
            db = UserDatabase(args.db)
            auth = AuthenticationManager(db)
            if args.action == "register":
                pw = _prompt_secret(args.password, "Account password: ")
                prof = db.register_user(args.user, pw, Path(args.pub).read_bytes())
                print(f"Registered '{prof.username}' ({prof.public_key_fingerprint})")
                return 0
            if args.action == "login":
                pw = _prompt_secret(args.password, "Account password: ")
                prof = auth.authenticate_password(args.user, pw)
                print(f"Authenticated '{prof.username}'")
                return 0
            if args.action == "challenge-demo":
                ch = auth.issue_challenge(args.user, channel_binding=b"cli-demo")
                sig = sign_challenge(
                    Path(args.priv).read_bytes(), ch, channel_binding=b"cli-demo"
                )
                prof = auth.verify_challenge_response(
                    ch.challenge_id, args.user, sig, channel_binding=b"cli-demo"
                )
                print(f"Challenge-response verified '{prof.username}' (no password sent)")
                return 0

        if args.command == "vault":
            vault = EncryptedFileVault(args.dir)
            pw = _prompt_secret(args.password, "Vault master password: ")
            if args.action == "init":
                vault.initialize(pw)
                print(f"Initialized EncryptedFileVault at {args.dir}")
                return 0
            if args.action == "add":
                entry = vault.add_file(args.file, pw, entry_name=args.name)
                print(f"Sealed '{entry.entry_name}' (sha256={entry.original_sha256})")
                return 0
            if args.action == "extract":
                out = vault.extract_file(args.name, args.out, pw)
                print(f"Extracted & verified '{args.name}' -> {out}")
                return 0
            if args.action == "list":
                entries = [asdict(e) for e in vault.list_files(pw)]
                print(json.dumps(entries, indent=2))
                return 0
            if args.action == "rotate-key":
                new_id = vault.rotate_vault_key(args.new_id, pw)
                print(f"Rotated vault key to '{new_id}' and re-encrypted all entries")
                return 0
            if args.action == "remove":
                vault.remove_file(args.name, pw)
                print(f"Securely erased and removed '{args.name}' from vault")
                return 0

        if args.command == "server":
            db = UserDatabase(args.db)
            auth = AuthenticationManager(db)
            srv = SecureChatServer(
                args.host,
                args.port,
                server_id=args.server_id,
                server_rsa_private_pem=Path(args.server_priv).read_bytes(),
                server_rsa_public_pem=Path(args.server_pub).read_bytes(),
                auth_manager=auth,
                storage_dir=args.storage,
            )
            host, port = srv.start()
            print(f"SecureChatServer listening on {host}:{port} (Ctrl+C to stop)")
            try:
                while True:
                    import time

                    time.sleep(0.5)
            except KeyboardInterrupt:
                srv.stop()
                print("\nServer stopped cleanly.")
            return 0

        if args.command == "transfer":
            client = SecureChatClient(
                args.user,
                Path(args.priv).read_bytes(),
                expected_server_id=args.server_id,
                trusted_server_pub_pem=Path(args.server_pub).read_bytes(),
            )
            client.connect(args.host, args.port)
            try:
                ack = client.send_file(args.file)
                print(json.dumps(ack, indent=2))
            finally:
                client.close()
            return 0

        if args.command == "chat":
            client = SecureChatClient(
                args.user,
                Path(args.priv).read_bytes(),
                expected_server_id=args.server_id,
                trusted_server_pub_pem=Path(args.server_pub).read_bytes(),
                on_chat_message=lambda msg: print(
                    f"\n[{msg.get('from')} -> {msg.get('to')}] {msg.get('text')}",
                    flush=True,
                ),
            )
            client.connect(args.host, args.port)
            print(
                f"Connected as '{args.user}'. Type message, '@user msg', '/users', or '/quit'."
            )
            try:
                while line := sys.stdin.readline():
                    text = line.rstrip("\r\n")
                    if text == "/quit":
                        break
                    if text == "/users":
                        print("Online:", ", ".join(client.request_user_list()))
                    elif text.startswith("@") and " " in text:
                        target, body = text[1:].split(" ", 1)
                        client.send_direct(target, body)
                    elif text:
                        client.send_broadcast(text)
            finally:
                client.close()
            return 0

    except CryptoSuiteError as exc:
        print(f"Security error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
