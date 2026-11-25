"""Tests for EncryptedFileVault (data at rest) and unified CLI subcommands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from secure_comm_suite.block_cipher import generate_aes_key
from secure_comm_suite.cli import main as cli_main
from secure_comm_suite.exceptions import IntegrityError, KeyStoreError
from secure_comm_suite.hashing import sha256_file
from secure_comm_suite.internet_services import EncryptedFileVault


def test_encrypted_file_vault_lifecycle_tamper_and_rotation(tmp_path: Path) -> None:
    vault_dir = tmp_path / "vault"
    vault = EncryptedFileVault(vault_dir)
    vault.initialize("VaultMaster!2026")

    secret_doc = tmp_path / "contract.txt"
    secret_doc.write_text("Top-secret project milestones & budget.\n", encoding="utf-8")

    entry = vault.add_file(secret_doc, "VaultMaster!2026")
    assert entry.entry_name == "contract.txt"
    blob_path = vault_dir / "blobs" / entry.blob_name
    assert "Top-secret" not in blob_path.read_text(errors="ignore")

    listed = vault.list_files("VaultMaster!2026")
    assert len(listed) == 1

    # Extract and verify integrity
    out_doc = tmp_path / "extracted_contract.txt"
    vault.extract_file("contract.txt", out_doc, "VaultMaster!2026")
    assert out_doc.read_text(encoding="utf-8") == secret_doc.read_text(encoding="utf-8")

    # Wrong password rejected
    with pytest.raises(KeyStoreError):
        vault.extract_file("contract.txt", tmp_path / "bad.txt", "WrongPass!")

    # Rotate vault key and verify re-encrypted extraction succeeds
    vault.rotate_vault_key("vault-rot-2", "VaultMaster!2026")
    out_rot = tmp_path / "extracted_after_rot.txt"
    vault.extract_file("contract.txt", out_rot, "VaultMaster!2026")
    assert sha256_file(out_rot) == sha256_file(secret_doc)

    # Tamper with vault manifest and prove HMAC catches it
    manifest_raw = json.loads((vault_dir / "vault_manifest.json").read_text(encoding="utf-8"))
    manifest_raw["manifest"]["entries"]["contract.txt"]["original_size"] = 999999
    (vault_dir / "vault_manifest.json").write_text(json.dumps(manifest_raw), encoding="utf-8")
    with pytest.raises(IntegrityError):
        vault.list_files("VaultMaster!2026")


def test_cli_subcommands_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    key_hex = generate_aes_key().hex()

    # 1. cipher encrypt-msg / decrypt-msg / aes-edu-demo
    assert cli_main(["cipher", "encrypt-msg", "--key-hex", key_hex, "--message", "Hello CLI"]) == 0
    pkt_json = json.loads(capsys.readouterr().out)
    assert (
        cli_main(
            [
                "cipher",
                "decrypt-msg",
                "--key-hex",
                key_hex,
                "--nonce-b64",
                pkt_json["nonce_b64"],
                "--ciphertext-b64",
                pkt_json["ciphertext_b64"],
                "--tag-b64",
                pkt_json["tag_b64"],
            ]
        )
        == 0
    )
    assert capsys.readouterr().out.strip() == "Hello CLI"

    assert cli_main(["cipher", "aes-edu-demo"]) == 0
    assert "3925841d02dc09fbdc118597196a0b32" in capsys.readouterr().out

    # 2. pkey keygen + sign + verify + wrap-key + unwrap-key
    priv = tmp_path / "cli_priv.pem"
    pub = tmp_path / "cli_pub.pem"
    sample = tmp_path / "note.txt"
    sample.write_text("integrity note", encoding="utf-8")
    sig = tmp_path / "note.sig"
    env = tmp_path / "wrap.json"

    assert cli_main(["pkey", "keygen", "--priv-out", str(priv), "--pub-out", str(pub)]) == 0
    assert cli_main(["pkey", "sign", "--priv", str(priv), "--file", str(sample), "--sig-out", str(sig)]) == 0
    assert cli_main(["pkey", "verify", "--pub", str(pub), "--file", str(sample), "--sig", str(sig)]) == 0
    assert "VALID" in capsys.readouterr().out
    assert cli_main(["pkey", "wrap-key", "--recipient-pub", str(pub), "--key-hex", key_hex, "--out", str(env)]) == 0
    assert cli_main(["pkey", "unwrap-key", "--priv", str(priv), "--envelope", str(env)]) == 0
    assert key_hex in capsys.readouterr().out

    # 3. hash sha256 + hmac
    assert cli_main(["hash", "sha256", "--file", str(sample)]) == 0
    digest_hex = capsys.readouterr().out.strip()
    assert cli_main(["hash", "verify-sha256", "--file", str(sample), "--expected", digest_hex]) == 0
    assert "MATCH" in capsys.readouterr().out
    assert cli_main(["hash", "hmac", "--key-hex", key_hex, "--file", str(sample)]) == 0
    mac_hex = capsys.readouterr().out.strip()
    assert cli_main(["hash", "verify-hmac", "--key-hex", key_hex, "--file", str(sample), "--expected", mac_hex]) == 0
    assert "MATCH" in capsys.readouterr().out

    # 4. keystore + auth + vault CLI
    ks_path = tmp_path / "cli.ks.json"
    assert cli_main(["keystore", "init", "--path", str(ks_path), "--password", "CliMaster#1"]) == 0
    assert cli_main(["keystore", "gen-sym", "--path", str(ks_path), "--key-id", "sym1", "--password", "CliMaster#1"]) == 0
    assert cli_main(["keystore", "rotate", "--path", str(ks_path), "--old-id", "sym1", "--new-id", "sym2", "--password", "CliMaster#1"]) == 0
    assert cli_main(["keystore", "list", "--path", str(ks_path)]) == 0

    db_path = tmp_path / "cli_users.json"
    assert cli_main(["auth", "register", "--db", str(db_path), "--user", "cliuser", "--pub", str(pub), "--password", "CliUserPass#1"]) == 0
    assert cli_main(["auth", "login", "--db", str(db_path), "--user", "cliuser", "--password", "CliUserPass#1"]) == 0
    assert cli_main(["auth", "challenge-demo", "--db", str(db_path), "--user", "cliuser", "--priv", str(priv)]) == 0

    v_dir = tmp_path / "cli_vault"
    v_out = tmp_path / "out.txt"
    assert cli_main(["vault", "init", "--dir", str(v_dir), "--password", "VaultPass#1"]) == 0
    assert cli_main(["vault", "add", "--dir", str(v_dir), "--file", str(sample), "--password", "VaultPass#1"]) == 0
    assert cli_main(["vault", "list", "--dir", str(v_dir), "--password", "VaultPass#1"]) == 0
    assert cli_main(["vault", "rotate-key", "--dir", str(v_dir), "--new-id", "vault-k2", "--password", "VaultPass#1"]) == 0
    assert cli_main(["vault", "extract", "--dir", str(v_dir), "--name", "note.txt", "--out", str(v_out), "--password", "VaultPass#1"]) == 0
    assert v_out.read_text(encoding="utf-8") == "integrity note"

    # 5. cipher encrypt-file / decrypt-file + keystore gen-rsa / fingerprint
    enc_f = tmp_path / "note.enc"
    dec_f = tmp_path / "note.dec"
    assert cli_main(["cipher", "encrypt-file", "--key-hex", key_hex, "--input", str(sample), "--output", str(enc_f)]) == 0
    assert cli_main(["cipher", "decrypt-file", "--key-hex", key_hex, "--input", str(enc_f), "--output", str(dec_f)]) == 0
    assert dec_f.read_text(encoding="utf-8") == "integrity note"
    assert cli_main(["keystore", "gen-rsa", "--path", str(ks_path), "--key-id", "rsa1", "--password", "CliMaster#1"]) == 0
    assert cli_main(["keystore", "fingerprint", "--pub", str(pub)]) == 0
    assert "SHA256:" in capsys.readouterr().out

    # 6. verify Security error handling returns exit code 2 cleanly
    assert cli_main(["cipher", "decrypt-file", "--key-hex", key_hex, "--input", str(sample), "--output", str(dec_f)]) == 2

    # 7. vault remove + keystore revoke + PublicKeyRegistry CLI
    assert cli_main(["vault", "remove", "--dir", str(v_dir), "--name", "note.txt", "--password", "VaultPass#1"]) == 0
    assert vault_check_empty(v_dir, "VaultPass#1") == []

    assert cli_main(["keystore", "revoke", "--path", str(ks_path), "--key-id", "rsa1", "--password", "CliMaster#1"]) == 0

    reg_path = tmp_path / "cli_registry.json"
    other_priv = tmp_path / "other_priv.pem"
    other_pub = tmp_path / "other_pub.pem"
    assert cli_main(["pkey", "keygen", "--priv-out", str(other_priv), "--pub-out", str(other_pub)]) == 0
    assert cli_main(["keystore", "registry-add", "--registry", str(reg_path), "--identity", "alice", "--pub", str(pub)]) == 0
    assert cli_main(["keystore", "registry-list", "--registry", str(reg_path)]) == 0
    assert "alice" in capsys.readouterr().out
    assert cli_main(["keystore", "registry-verify", "--registry", str(reg_path), "--identity", "alice", "--pub", str(pub)]) == 0
    assert "VERIFIED" in capsys.readouterr().out
    assert cli_main(["keystore", "registry-verify", "--registry", str(reg_path), "--identity", "alice", "--pub", str(other_pub)]) == 1
    assert "MISMATCH" in capsys.readouterr().out

    # 8. __main__ entrypoint check
    import runpy, sys

    old_argv = sys.argv
    sys.argv = ["secure_comm_suite", "cipher", "aes-edu-demo"]
    try:
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_module("secure_comm_suite", run_name="__main__")
        assert exc_info.value.code == 0
    finally:
        sys.argv = old_argv


def vault_check_empty(v_dir: Path, password: str) -> list:
    return EncryptedFileVault(v_dir).list_files(password)
