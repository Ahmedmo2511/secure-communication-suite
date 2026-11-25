"""Authentication Module: Per-User Salted scrypt, Lockout & RSA-PSS Challenge-Response.

Implements dual-layer entity authentication:
1. **Password-Based Registration & Local Login** using per-user 16-byte CSPRNG
   salts and ``scrypt`` (``N=16384, r=8, p=1``), constant-time verification
   via ``hmac.compare_digest``, dummy hashing on missing users to prevent timing
   enumeration, and zero plaintext password persistence.
2. **Brute-Force Protection** via progressive exponential backoff delays and
   temporary account lockout after ``max_failed_attempts`` failures.
3. **Zero-Password Network Challenge-Response** in which the server issues a
   single-use 32-byte CSPRNG nonce bound to the ``SecureChannel`` ``session_id``,
   and the client proves possession of its registered RSA-3072 private key via
   an RSA-PSS-SHA256 signature—so no password ever crosses the network.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from secure_comm_suite.exceptions import (
    AccountLockedError,
    AuthenticationFailedError,
    ValidationError,
)
from secure_comm_suite.key_management import (
    PublicKeyRegistry,
    compute_public_key_fingerprint,
    derive_key_scrypt,
    secure_zero,
)
from secure_comm_suite.public_key import rsa_pss_sign, rsa_pss_verify

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
MIN_PASSWORD_LENGTH: int = 10
DEFAULT_MAX_FAILED_ATTEMPTS: int = 5
DEFAULT_LOCKOUT_SECONDS: float = 300.0
DEFAULT_BASE_BACKOFF_SECONDS: float = 0.5
DEFAULT_MAX_BACKOFF_SECONDS: float = 8.0
DEFAULT_CHALLENGE_TTL_SECONDS: float = 60.0


@dataclass(frozen=True, slots=True)
class AuthChallenge:
    """Single-use server challenge bound to a user and network channel session."""

    challenge_id: str
    username: str
    server_nonce: bytes
    issued_at: float
    expires_at: float
    channel_binding: bytes = b""

    def to_dict(self) -> dict[str, Any]:
        """Serialize challenge for JSON transport."""
        return {
            "challenge_id": self.challenge_id,
            "username": self.username,
            "server_nonce_b64": base64.b64encode(self.server_nonce).decode("ascii"),
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], channel_binding: bytes = b"") -> AuthChallenge:
        """Reconstruct :class:`AuthChallenge` received over the network."""
        return cls(
            challenge_id=str(data["challenge_id"]),
            username=str(data["username"]),
            server_nonce=base64.b64decode(data["server_nonce_b64"]),
            issued_at=float(data["issued_at"]),
            expires_at=float(data["expires_at"]),
            channel_binding=channel_binding,
        )


@dataclass(frozen=True, slots=True)
class UserProfile:
    """Public summary of a registered user account (never contains secrets)."""

    username: str
    public_key_fingerprint: str
    failed_attempts: int
    locked_until: float | None
    created_at: float
    last_login_at: float | None


def _canonical_challenge_transcript(
    challenge: AuthChallenge,
    channel_binding: bytes,
) -> bytes:
    """Build domain-separated canonical bytes signed during challenge-response."""
    return (
        b"SCS-CR-AUTH-v1|"
        + challenge.challenge_id.encode("utf-8")
        + b"|"
        + challenge.username.encode("utf-8")
        + b"|"
        + challenge.server_nonce
        + b"|"
        + f"{challenge.issued_at:.6f}".encode("ascii")
        + b"|"
        + channel_binding
    )


def sign_challenge(
    private_key_pem: bytes,
    challenge: AuthChallenge,
    *,
    channel_binding: bytes | None = None,
) -> bytes:
    """Sign a server challenge using the client's RSA-3072 PSS-SHA256 private key."""
    binding = challenge.channel_binding if channel_binding is None else channel_binding
    transcript = _canonical_challenge_transcript(challenge, binding)
    return rsa_pss_sign(private_key_pem, transcript)


class UserDatabase:
    """Thread-safe JSON-backed user credential store storing zero plaintext passwords."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        registry: PublicKeyRegistry | None = None,
        scrypt_n: int = 16384,
        min_password_length: int = MIN_PASSWORD_LENGTH,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else None
        self.registry = registry or PublicKeyRegistry()
        self.scrypt_n = scrypt_n
        self.min_password_length = min_password_length
        self._lock = threading.RLock()
        self._users: dict[str, dict[str, Any]] = {}
        if self.db_path is not None and self.db_path.exists():
            self._load()

    def _load(self) -> None:
        assert self.db_path is not None
        parsed = json.loads(self.db_path.read_text(encoding="utf-8"))
        users = parsed.get("users", {})
        if not isinstance(users, dict):
            raise ValidationError("Invalid UserDatabase file format")
        self._users = users
        for uname, rec in self._users.items():
            pub_pem = str(rec["rsa_public_key_pem"]).encode("utf-8")
            if uname not in self.registry.list_identities():
                self.registry.register_public_key(uname, pub_pem)

    def _save(self) -> None:
        if self.db_path is None:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"version": 1, "users": self._users}, indent=2, sort_keys=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".scs_udb_", dir=str(self.db_path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, self.db_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def register_user(
        self,
        username: str,
        password: str,
        rsa_public_key_pem: bytes,
    ) -> UserProfile:
        """Register a new user with per-user salted scrypt and pinned RSA-3072 key."""
        if not isinstance(username, str) or not _USERNAME_RE.match(username):
            raise ValidationError("Username must match ^[a-zA-Z0-9_.-]{3,32}$")
        if not isinstance(password, str) or len(password) < self.min_password_length:
            raise ValidationError(
                f"Password must be at least {self.min_password_length} characters"
            )
        fp = compute_public_key_fingerprint(rsa_public_key_pem)

        salt = secrets.token_bytes(16)
        pw_hash = derive_key_scrypt(password, salt, n=self.scrypt_n)
        try:
            hash_b64 = base64.b64encode(bytes(pw_hash)).decode("ascii")
        finally:
            secure_zero(pw_hash)

        with self._lock:
            if username in self._users:
                raise ValidationError(f"User '{username}' already exists")
            self.registry.register_public_key(username, rsa_public_key_pem, allow_rotation=False)
            now = time.time()
            self._users[username] = {
                "username": username,
                "salt_b64": base64.b64encode(salt).decode("ascii"),
                "password_hash_b64": hash_b64,
                "scrypt": {"n": self.scrypt_n, "r": 8, "p": 1},
                "rsa_public_key_pem": bytes(rsa_public_key_pem).decode("utf-8"),
                "public_key_fingerprint": fp,
                "failed_attempts": 0,
                "locked_until": None,
                "created_at": now,
                "last_login_at": None,
            }
            self._save()
            return self.get_profile(username)

    def get_profile(self, username: str) -> UserProfile:
        """Return non-sensitive user account summary."""
        with self._lock:
            rec = self._users.get(username)
            if rec is None:
                raise AuthenticationFailedError("Unknown user")
            return UserProfile(
                username=str(rec["username"]),
                public_key_fingerprint=str(rec["public_key_fingerprint"]),
                failed_attempts=int(rec["failed_attempts"]),
                locked_until=rec["locked_until"],
                created_at=float(rec["created_at"]),
                last_login_at=rec["last_login_at"],
            )

    def get_public_key(self, username: str) -> bytes:
        """Return registered RSA-3072 public key PEM bytes for ``username``."""
        with self._lock:
            rec = self._users.get(username)
            if rec is None:
                raise AuthenticationFailedError("Unknown user")
            return str(rec["rsa_public_key_pem"]).encode("utf-8")


class AuthenticationManager:
    """Handles password verification, brute-force lockout, and RSA challenge-response."""

    def __init__(
        self,
        user_db: UserDatabase,
        *,
        max_failed_attempts: int = DEFAULT_MAX_FAILED_ATTEMPTS,
        lockout_seconds: float = DEFAULT_LOCKOUT_SECONDS,
        base_backoff_seconds: float = DEFAULT_BASE_BACKOFF_SECONDS,
        max_backoff_seconds: float = DEFAULT_MAX_BACKOFF_SECONDS,
        challenge_ttl_seconds: float = DEFAULT_CHALLENGE_TTL_SECONDS,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.time,
    ) -> None:
        self.user_db = user_db
        self.max_failed_attempts = max_failed_attempts
        self.lockout_seconds = lockout_seconds
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.challenge_ttl_seconds = challenge_ttl_seconds
        self._sleep = sleep_fn
        self._now = clock_fn
        self._lock = threading.RLock()
        self._pending_challenges: dict[str, AuthChallenge] = {}

    def _check_and_clear_expired_lockout(self, rec: dict[str, Any], now: float) -> None:
        locked_until = rec.get("locked_until")
        if locked_until is not None:
            if now < float(locked_until):
                remaining = max(0.0, float(locked_until) - now)
                raise AccountLockedError(
                    f"Account temporarily locked; retry after {remaining:.1f}s"
                )
            rec["locked_until"] = None
            rec["failed_attempts"] = 0

    def _record_failure(self, rec: dict[str, Any], now: float) -> float:
        failures = int(rec["failed_attempts"]) + 1
        rec["failed_attempts"] = failures
        delay = min(
            self.base_backoff_seconds * (2 ** max(0, failures - 1)),
            self.max_backoff_seconds,
        )
        if failures >= self.max_failed_attempts:
            rec["locked_until"] = now + self.lockout_seconds
        self.user_db._save()
        return delay

    def _record_success(self, rec: dict[str, Any], now: float) -> None:
        rec["failed_attempts"] = 0
        rec["locked_until"] = None
        rec["last_login_at"] = now
        self.user_db._save()

    def authenticate_password(self, username: str, password: str) -> UserProfile:
        """Verify username + password with salted scrypt, constant-time check, and lockout."""
        if not isinstance(username, str) or not isinstance(password, str) or not password:
            raise AuthenticationFailedError("Invalid credentials")
        now = self._now()

        with self.user_db._lock:
            rec = self.user_db._users.get(username)
            if rec is None:
                # Constant-time dummy scrypt computation to eliminate username timing oracle
                dummy = hashlib.scrypt(
                    password.encode("utf-8")[:1024],
                    salt=b"dummy-anti-enum-salt",
                    n=self.user_db.scrypt_n,
                    r=8,
                    p=1,
                    dklen=32,
                )
                hmac.compare_digest(dummy, b"\x00" * 32)
                raise AuthenticationFailedError("Invalid credentials")

            self._check_and_clear_expired_lockout(rec, now)
            salt = base64.b64decode(rec["salt_b64"])
            expected_hash = base64.b64decode(rec["password_hash_b64"])
            params = rec["scrypt"]

        derived = derive_key_scrypt(
            password,
            salt,
            n=int(params["n"]),
            r=int(params["r"]),
            p=int(params["p"]),
            dklen=len(expected_hash),
        )
        try:
            matched = hmac.compare_digest(bytes(derived), expected_hash)
        finally:
            secure_zero(derived)

        delay_to_apply = 0.0
        with self.user_db._lock:
            rec = self.user_db._users[username]
            if matched:
                self._record_success(rec, now)
                return self.user_db.get_profile(username)
            delay_to_apply = self._record_failure(rec, now)
            locked_now = rec["locked_until"] is not None

        if delay_to_apply > 0:
            self._sleep(delay_to_apply)
        if locked_now:
            raise AccountLockedError(
                f"Account locked after {self.max_failed_attempts} failed attempts"
            )
        raise AuthenticationFailedError("Invalid credentials")

    def issue_challenge(
        self,
        username: str,
        *,
        channel_binding: bytes = b"",
    ) -> AuthChallenge:
        """Issue a fresh single-use 32-byte server nonce challenge for ``username``."""
        now = self._now()
        with self.user_db._lock:
            rec = self.user_db._users.get(username)
            if rec is None:
                raise AuthenticationFailedError("Unknown user")
            self._check_and_clear_expired_lockout(rec, now)

        challenge = AuthChallenge(
            challenge_id=secrets.token_hex(16),
            username=username,
            server_nonce=secrets.token_bytes(32),
            issued_at=round(now, 6),
            expires_at=round(now + self.challenge_ttl_seconds, 6),
            channel_binding=bytes(channel_binding),
        )
        with self._lock:
            # Opportunistically prune expired challenges
            expired = [cid for cid, ch in self._pending_challenges.items() if now > ch.expires_at]
            for cid in expired:
                self._pending_challenges.pop(cid, None)
            self._pending_challenges[challenge.challenge_id] = challenge
        return challenge

    def verify_challenge_response(
        self,
        challenge_id: str,
        username: str,
        signature: bytes,
        *,
        channel_binding: bytes = b"",
    ) -> UserProfile:
        """Verify client's RSA-PSS signature over the single-use challenge and binding."""
        now = self._now()
        with self._lock:
            # Pop immediately so a captured signature can never be replayed
            challenge = self._pending_challenges.pop(challenge_id, None)

        if challenge is None:
            raise AuthenticationFailedError("Unknown or already consumed challenge")
        if challenge.username != username:
            raise AuthenticationFailedError("Challenge username mismatch")
        if now > challenge.expires_at:
            raise AuthenticationFailedError("Authentication challenge expired")
        if not hmac.compare_digest(challenge.channel_binding, bytes(channel_binding)):
            raise AuthenticationFailedError("Channel binding mismatch")

        with self.user_db._lock:
            rec = self.user_db._users.get(username)
            if rec is None:
                raise AuthenticationFailedError("Unknown user")
            self._check_and_clear_expired_lockout(rec, now)
            pub_pem = str(rec["rsa_public_key_pem"]).encode("utf-8")

        transcript = _canonical_challenge_transcript(challenge, bytes(channel_binding))
        ok = rsa_pss_verify(pub_pem, transcript, signature)

        delay_to_apply = 0.0
        with self.user_db._lock:
            rec = self.user_db._users[username]
            if ok:
                self._record_success(rec, now)
                return self.user_db.get_profile(username)
            delay_to_apply = self._record_failure(rec, now)
            locked_now = rec["locked_until"] is not None

        if delay_to_apply > 0:
            self._sleep(delay_to_apply)
        if locked_now:
            raise AccountLockedError(
                f"Account locked after {self.max_failed_attempts} failed challenge attempts"
            )
        raise AuthenticationFailedError("Challenge signature verification failed")
