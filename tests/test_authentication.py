"""Tests for Module 5 (authentication.py): salted scrypt, lockout, and challenge-response."""

from __future__ import annotations

from pathlib import Path

import pytest

from secure_comm_suite.authentication import (
    AuthChallenge,
    AuthenticationManager,
    UserDatabase,
    sign_challenge,
)
from secure_comm_suite.exceptions import (
    AccountLockedError,
    AuthenticationFailedError,
    ValidationError,
)
from secure_comm_suite.public_key import RSAKeyPair


def test_registration_no_plaintext_password_and_login(
    tmp_path: Path,
    alice_rsa: RSAKeyPair,
) -> None:
    db_path = tmp_path / "users.json"
    db = UserDatabase(db_path)
    secret_pw = "CorrectHorse!2026"
    profile = db.register_user("alice", secret_pw, alice_rsa.public_key_pem)
    assert profile.username == "alice"

    # Plaintext password must NEVER appear on disk
    disk_text = db_path.read_text(encoding="utf-8")
    assert secret_pw not in disk_text

    auth = AuthenticationManager(db, sleep_fn=lambda _: None)
    logged_in = auth.authenticate_password("alice", secret_pw)
    assert logged_in.last_login_at is not None

    with pytest.raises(ValidationError):
        db.register_user("alice", secret_pw, alice_rsa.public_key_pem)
    with pytest.raises(AuthenticationFailedError):
        auth.authenticate_password("nonexistent_user", secret_pw)


def test_exponential_backoff_lockout_and_recovery(
    tmp_path: Path,
    alice_rsa: RSAKeyPair,
) -> None:
    now_box = [1000.0]
    sleeps: list[float] = []
    db = UserDatabase(tmp_path / "users.json")
    db.register_user("alice", "AliceStrongPass!9", alice_rsa.public_key_pem)

    auth = AuthenticationManager(
        db,
        max_failed_attempts=5,
        lockout_seconds=120.0,
        base_backoff_seconds=0.5,
        max_backoff_seconds=8.0,
        sleep_fn=sleeps.append,
        clock_fn=lambda: now_box[0],
    )

    for _ in range(4):
        with pytest.raises(AuthenticationFailedError):
            auth.authenticate_password("alice", "WrongPass!")

    # 5th failure locks account
    with pytest.raises(AccountLockedError):
        auth.authenticate_password("alice", "WrongPass!")
    assert sleeps == [0.5, 1.0, 2.0, 4.0, 8.0]

    # Even valid password is blocked during lockout window
    now_box[0] += 30.0
    with pytest.raises(AccountLockedError):
        auth.authenticate_password("alice", "AliceStrongPass!9")

    # Once lockout expires, valid password succeeds and resets counters
    now_box[0] += 100.0
    profile = auth.authenticate_password("alice", "AliceStrongPass!9")
    assert profile.failed_attempts == 0
    assert profile.locked_until is None


def test_challenge_response_replay_expiry_and_binding_protection(
    tmp_path: Path,
    alice_rsa: RSAKeyPair,
    mallory_rsa: RSAKeyPair,
) -> None:
    now_box = [2000.0]
    db = UserDatabase(tmp_path / "users.json")
    db.register_user("alice", "AliceStrongPass!9", alice_rsa.public_key_pem)
    auth = AuthenticationManager(
        db,
        challenge_ttl_seconds=30.0,
        sleep_fn=lambda _: None,
        clock_fn=lambda: now_box[0],
    )

    binding = b"session-id-abc123"
    challenge = auth.issue_challenge("alice", channel_binding=binding)
    wire_ch = AuthChallenge.from_dict(challenge.to_dict(), channel_binding=binding)
    signature = sign_challenge(alice_rsa.private_key_pem, wire_ch)

    # Valid challenge-response authenticates with zero passwords sent
    prof = auth.verify_challenge_response(
        wire_ch.challenge_id,
        "alice",
        signature,
        channel_binding=binding,
    )
    assert prof.username == "alice"

    # Replaying the exact same signed response immediately fails
    with pytest.raises(AuthenticationFailedError):
        auth.verify_challenge_response(
            wire_ch.challenge_id,
            "alice",
            signature,
            channel_binding=binding,
        )

    # Channel-binding mismatch (MITM forwarding across sessions) fails
    ch2 = auth.issue_challenge("alice", channel_binding=b"session-real")
    sig2 = sign_challenge(alice_rsa.private_key_pem, ch2, channel_binding=b"session-real")
    with pytest.raises(AuthenticationFailedError):
        auth.verify_challenge_response(
            ch2.challenge_id,
            "alice",
            sig2,
            channel_binding=b"session-attacker",
        )

    # Expired challenge fails
    ch3 = auth.issue_challenge("alice", channel_binding=binding)
    sig3 = sign_challenge(alice_rsa.private_key_pem, ch3)
    now_box[0] += 40.0
    with pytest.raises(AuthenticationFailedError):
        auth.verify_challenge_response(ch3.challenge_id, "alice", sig3, channel_binding=binding)

    # Signature by rogue private key fails
    ch4 = auth.issue_challenge("alice", channel_binding=binding)
    bad_sig = sign_challenge(mallory_rsa.private_key_pem, ch4)
    with pytest.raises(AuthenticationFailedError):
        auth.verify_challenge_response(ch4.challenge_id, "alice", bad_sig, channel_binding=binding)
