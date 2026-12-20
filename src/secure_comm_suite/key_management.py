"""Key Management Module: CSPRNG Key Generation, scrypt KeyStore, Wrapping, PKI Registry & Rotation.

Provides full cryptographic lifecycle management:
- **CSPRNG Key Generation** via ``Crypto.Random.get_random_bytes`` and ``secrets``
- **Encrypted On-Disk KeyStore** protected by a 256-bit key derived from a
  master password via **scrypt** (``N=16384, r=8, p=1``, RFC 7914), storing
  symmetric and RSA-3072 keys encrypted with AES-256-GCM and binding all key
  metadata as GCM Additional Authenticated Data (AAD)
- **Key Distribution** by wrapping fresh session keys under a recipient's
  RSA-3072 OAEP-SHA256 public key with optional RSA-3072 PSS-SHA256 sender signing
- **Public Key Registry & Fingerprints** allowing users to compare SHA-256 and
  numeric safety-group fingerprints to detect key substitution / MITM attacks
- **Key Rotation & Expiry** enforcing TTL bounds while preserving retired keys
  exclusively for decrypting historical data when explicitly requested
- **Best-Effort Memory Zeroization** overwriting mutable ``bytearray`` buffers
  in-place via ``ctypes.memset`` / slice clearing
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import hmac
import json
import os
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Crypto.PublicKey import RSA

from secure_comm_suite.block_cipher import (
    AES_KEY_SIZE,
    decrypt_message,
    encrypt_message,
    generate_aes_key,
)
from secure_comm_suite.exceptions import (
    DecryptionError,
    KeyExpiredError,
    KeyManagementError,
    KeyStoreError,
    KeySubstitutionError,
    SignatureVerificationError,
    ValidationError,
)
from secure_comm_suite.hashing import hmac_sha256, sha256_digest, verify_hmac_sha256
from secure_comm_suite.public_key import (
    RSAKeyPair,
    generate_rsa_keypair,
    rsa_oaep_decrypt,
    rsa_oaep_encrypt,
    rsa_pss_sign,
    rsa_pss_verify,
)

SCRYPT_N: int = 16384
SCRYPT_R: int = 8
SCRYPT_P: int = 1
SCRYPT_DKLEN: int = 32
DEFAULT_SYMMETRIC_TTL_SECONDS: int = 30 * 24 * 3600
DEFAULT_RSA_TTL_SECONDS: int = 90 * 24 * 3600
MAX_PASSWORD_BYTES: int = 1024


def secure_zero(buffer: bytearray | memoryview) -> None:
    """Best-effort in-place memory zeroization for mutable byte buffers.

    Note: CPython's ``bytes`` objects are immutable and reference-counted, so no
    pure-Python API can retroactively erase existing immutable ``bytes`` copies.
    Security-critical callers should hold keys in ``bytearray`` instances and
    invoke :func:`secure_zero` or :func:`ephemeral_key_buffer` immediately after
    use.
    """
    if isinstance(buffer, bytearray):
        if len(buffer) > 0:
            raw = (ctypes.c_char * len(buffer)).from_buffer(buffer)
            ctypes.memset(raw, 0, len(buffer))
            for idx in range(len(buffer)):
                buffer[idx] = 0
    elif isinstance(buffer, memoryview) and not buffer.readonly:
        for idx in range(len(buffer)):
            buffer[idx] = 0
    else:
        raise ValidationError("secure_zero requires a writable bytearray or memoryview")


@contextmanager
def ephemeral_key_buffer(initial: bytes | bytearray) -> Iterator[bytearray]:
    """Context manager yielding a mutable ``bytearray`` wiped on exit."""
    buf = bytearray(initial)
    try:
        yield buf
    finally:
        secure_zero(buf)


def derive_key_scrypt(
    password: str,
    salt: bytes,
    *,
    n: int = SCRYPT_N,
    r: int = SCRYPT_R,
    p: int = SCRYPT_P,
    dklen: int = SCRYPT_DKLEN,
) -> bytearray:
    """Derive a key from a password and random salt via ``scrypt`` (RFC 7914).

    Returns a mutable ``bytearray`` so callers can securely wipe it after use.
    """
    if not isinstance(password, str) or not password:
        raise ValidationError("Password must be a non-empty string")
    pw_bytes = bytearray(password.encode("utf-8"))
    try:
        if len(pw_bytes) > MAX_PASSWORD_BYTES:
            raise ValidationError("Password exceeds maximum allowed length")
        if not isinstance(salt, (bytes, bytearray)) or len(salt) < 16:
            raise ValidationError("scrypt salt must be at least 16 bytes")
        derived = hashlib.scrypt(
            bytes(pw_bytes),
            salt=bytes(salt),
            n=n,
            r=r,
            p=p,
            dklen=dklen,
        )
        return bytearray(derived)
    finally:
        secure_zero(pw_bytes)


def compute_public_key_fingerprint(public_key_pem: bytes) -> str:
    """Compute a canonical SHA-256 fingerprint from RSA DER SubjectPublicKeyInfo."""
    if not isinstance(public_key_pem, (bytes, bytearray)):
        raise ValidationError("public_key_pem must be bytes or bytearray")
    try:
        pub = RSA.import_key(bytes(public_key_pem)).public_key()
        der = pub.export_key(format="DER")
    except (ValueError, IndexError, TypeError) as exc:
        raise ValidationError("Invalid public key PEM") from exc
    digest = sha256_digest(der)
    return "SHA256:" + ":".join(f"{b:02x}" for b in digest)


def compute_safety_numbers(public_key_pem: bytes) -> str:
    """Derive a human-readable 12-digit (~40-bit) verification code for out-of-band checks."""
    fp = compute_public_key_fingerprint(public_key_pem)
    raw = sha256_digest(fp.encode("ascii"))
    groups = [
        f"{int.from_bytes(raw[i : i + 3], 'big') % 10000:04d}"
        for i in range(0, 9, 3)
    ]
    return "-".join(groups)


@dataclass(frozen=True, slots=True)
class KeyMetadata:
    """Public metadata for a stored symmetric or asymmetric key."""

    key_id: str
    key_type: str  # "symmetric" | "rsa"
    created_at: float
    expires_at: float
    status: str  # "active" | "rotated" | "revoked"
    rotated_from: str | None = None
    fingerprint: str | None = None
    public_key_pem: str | None = None


@dataclass(frozen=True, slots=True)
class WrappedSessionKey:
    """Confidential and optionally sender-signed session-key distribution envelope."""

    encrypted_key: bytes
    recipient_fingerprint: str
    created_at: float
    sender_id: str | None = None
    sender_signature: bytes | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize envelope into a JSON-compatible dictionary."""
        return {
            "encrypted_key_b64": base64.b64encode(self.encrypted_key).decode("ascii"),
            "recipient_fingerprint": self.recipient_fingerprint,
            "created_at": self.created_at,
            "sender_id": self.sender_id,
            "sender_signature_b64": (
                base64.b64encode(self.sender_signature).decode("ascii")
                if self.sender_signature is not None
                else None
            ),
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> WrappedSessionKey:
        """Reconstruct :class:`WrappedSessionKey` from a parsed JSON dictionary."""
        sig_b64 = payload.get("sender_signature_b64")
        return cls(
            encrypted_key=base64.b64decode(payload["encrypted_key_b64"]),
            recipient_fingerprint=str(payload["recipient_fingerprint"]),
            created_at=float(payload["created_at"]),
            sender_id=payload.get("sender_id"),
            sender_signature=base64.b64decode(sig_b64) if sig_b64 is not None else None,
        )


def _canonical_wrap_transcript(
    encrypted_key: bytes,
    recipient_fingerprint: str,
    created_at: float,
    sender_id: str | None,
) -> bytes:
    return json.dumps(
        {
            "encrypted_key_b64": base64.b64encode(encrypted_key).decode("ascii"),
            "recipient_fingerprint": recipient_fingerprint,
            "created_at": round(created_at, 6),
            "sender_id": sender_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def wrap_session_key(
    session_key: bytes,
    recipient_public_key_pem: bytes,
    *,
    sender_private_key_pem: bytes | None = None,
    sender_id: str | None = None,
) -> WrappedSessionKey:
    """Wrap a fresh 32-byte session key under the recipient's RSA-3072 OAEP key."""
    if not isinstance(session_key, (bytes, bytearray)) or len(session_key) != AES_KEY_SIZE:
        raise ValidationError("Session key must be 32 bytes")
    recipient_fp = compute_public_key_fingerprint(recipient_public_key_pem)
    label = f"SCS-WRAP-v1|{recipient_fp}".encode("utf-8")
    encrypted_key = rsa_oaep_encrypt(recipient_public_key_pem, bytes(session_key), label=label)
    created_at = round(time.time(), 6)

    signature: bytes | None = None
    if sender_private_key_pem is not None:
        transcript = _canonical_wrap_transcript(
            encrypted_key,
            recipient_fp,
            created_at,
            sender_id,
        )
        signature = rsa_pss_sign(sender_private_key_pem, transcript)

    return WrappedSessionKey(
        encrypted_key=encrypted_key,
        recipient_fingerprint=recipient_fp,
        created_at=created_at,
        sender_id=sender_id,
        sender_signature=signature,
    )


def unwrap_session_key(
    wrapped: WrappedSessionKey,
    recipient_private_key_pem: bytes,
    *,
    expected_sender_public_key_pem: bytes | None = None,
    require_signature: bool = False,
) -> bytearray:
    """Verify optional sender PSS signature and unwrap the 32-byte session key."""
    if require_signature or expected_sender_public_key_pem is not None:
        if wrapped.sender_signature is None or expected_sender_public_key_pem is None:
            raise SignatureVerificationError("Missing sender signature or verification key")
        transcript = _canonical_wrap_transcript(
            wrapped.encrypted_key,
            wrapped.recipient_fingerprint,
            wrapped.created_at,
            wrapped.sender_id,
        )
        if not rsa_pss_verify(expected_sender_public_key_pem, transcript, wrapped.sender_signature):
            raise SignatureVerificationError("Wrapped session key sender signature is invalid")

    label = f"SCS-WRAP-v1|{wrapped.recipient_fingerprint}".encode("utf-8")
    try:
        raw_key = rsa_oaep_decrypt(recipient_private_key_pem, wrapped.encrypted_key, label=label)
    except DecryptionError as exc:
        raise KeyManagementError("Failed to unwrap session key") from exc
    return bytearray(raw_key)


class PublicKeyRegistry:
    """Persistent registry pinning identity public keys and detecting substitution."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        self._path = Path(registry_path) if registry_path is not None else None
        self._lock = threading.RLock()
        self._records: dict[str, dict[str, Any]] = {}
        if self._path is not None and self._path.exists():
            self._load()

    def _load(self) -> None:
        assert self._path is not None
        data = json.loads(self._path.read_text(encoding="utf-8"))
        entries = data.get("identities", {})
        if not isinstance(entries, dict):
            raise KeyManagementError("Invalid public key registry format")
        self._records = entries

    def _save(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"version": 1, "identities": self._records}, indent=2, sort_keys=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".scs_reg_", dir=str(self._path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp_path, self._path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def register_public_key(
        self,
        identity: str,
        public_key_pem: bytes,
        *,
        allow_rotation: bool = False,
    ) -> str:
        """Pin an identity's RSA public key or reject silent key substitution.

        If ``identity`` already exists with a different fingerprint and
        ``allow_rotation`` is ``False``, raises :class:`KeySubstitutionError`.
        """
        if not identity or not isinstance(identity, str):
            raise ValidationError("Identity must be a non-empty string")
        fingerprint = compute_public_key_fingerprint(public_key_pem)
        safety = compute_safety_numbers(public_key_pem)
        pem_str = bytes(public_key_pem).decode("utf-8")

        with self._lock:
            existing = self._records.get(identity)
            if existing is not None:
                if hmac.compare_digest(existing["fingerprint"], fingerprint):
                    return fingerprint
                if not allow_rotation:
                    raise KeySubstitutionError(
                        f"Public key substitution detected for identity '{identity}'"
                    )
            self._records[identity] = {
                "fingerprint": fingerprint,
                "safety_numbers": safety,
                "public_key_pem": pem_str,
                "registered_at": time.time(),
            }
            self._save()
        return fingerprint

    def get_public_key(self, identity: str) -> bytes:
        """Retrieve pinned RSA public key PEM bytes for ``identity``."""
        with self._lock:
            record = self._records.get(identity)
            if record is None:
                raise KeyManagementError(f"Identity '{identity}' is not registered")
            return str(record["public_key_pem"]).encode("utf-8")

    def get_fingerprint(self, identity: str) -> str:
        """Return pinned SHA-256 fingerprint for ``identity``."""
        with self._lock:
            record = self._records.get(identity)
            if record is None:
                raise KeyManagementError(f"Identity '{identity}' is not registered")
            return str(record["fingerprint"])

    def verify_fingerprint(self, identity: str, expected_fingerprint: str) -> bool:
        """Compare pinned and expected fingerprints in constant time."""
        if not isinstance(expected_fingerprint, str):
            return False
        with self._lock:
            record = self._records.get(identity)
            if record is None:
                return False
            return hmac.compare_digest(
                str(record["fingerprint"]).lower(),
                expected_fingerprint.strip().lower(),
            )

    def verify_public_key(self, identity: str, candidate_public_key_pem: bytes) -> bool:
        """Return True iff candidate key matches the registered key fingerprint."""
        try:
            candidate_fp = compute_public_key_fingerprint(candidate_public_key_pem)
        except ValidationError:
            return False
        return self.verify_fingerprint(identity, candidate_fp)

    def list_identities(self) -> dict[str, str]:
        """Return mapping of registered identity -> SHA-256 fingerprint."""
        with self._lock:
            return {k: str(v["fingerprint"]) for k, v in self._records.items()}


class KeyStore:
    """Encrypted on-disk keystore protecting AES-256 and RSA-3072 keys under scrypt + AES-GCM."""

    _FORMAT_VERSION = 1

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {}
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        try:
            parsed = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise KeyStoreError("Failed to read keystore file") from exc
        if not isinstance(parsed, dict) or parsed.get("version") != self._FORMAT_VERSION:
            raise KeyStoreError("Unsupported or corrupted keystore file")
        self._data = parsed

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(self._data, indent=2, sort_keys=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".scs_ks_", dir=str(self.path.parent))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
            os.replace(tmp_path, self.path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    @staticmethod
    def _derive_subkeys(master_key: bytearray) -> tuple[bytearray, bytearray]:
        """Split a 32B scrypt master key via domain-separated HMAC into enc_key & mac_key."""
        enc_key = bytearray(hmac_sha256(bytes(master_key), b"SCS-KEYSTORE-ENC-v1"))
        mac_key = bytearray(hmac_sha256(bytes(master_key), b"SCS-KEYSTORE-MAC-v1"))
        return enc_key, mac_key

    def _unlock_subkeys(self, master_password: str) -> tuple[bytearray, bytearray]:
        if not self._data:
            raise KeyStoreError("Keystore has not been initialized")
        salt = base64.b64decode(self._data["kdf_salt_b64"])
        params = self._data["scrypt"]
        master_key = derive_key_scrypt(
            master_password,
            salt,
            n=int(params["n"]),
            r=int(params["r"]),
            p=int(params["p"]),
            dklen=SCRYPT_DKLEN,
        )
        try:
            enc_key, mac_key = self._derive_subkeys(master_key)
        finally:
            secure_zero(master_key)

        expected_verifier = base64.b64decode(self._data["verifier_b64"])
        if not verify_hmac_sha256(bytes(mac_key), b"SCS-KEYSTORE-UNLOCK-CHECK", expected_verifier):
            secure_zero(enc_key)
            secure_zero(mac_key)
            raise KeyStoreError("Invalid master password or corrupted keystore")
        return enc_key, mac_key

    @staticmethod
    def _entry_aad(meta: dict[str, Any]) -> bytes:
        return json.dumps(meta, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def initialize(
        self,
        master_password: str,
        *,
        overwrite: bool = False,
        scrypt_n: int = SCRYPT_N,
    ) -> None:
        """Create a new scrypt-protected on-disk keystore."""
        if not isinstance(master_password, str) or len(master_password) < 8:
            raise ValidationError("Master password must be at least 8 characters")
        with self._lock:
            if self.path.exists() and not overwrite:
                raise KeyStoreError(f"Keystore already exists at {self.path}")
            salt = os.urandom(16)
            master_key = derive_key_scrypt(master_password, salt, n=scrypt_n)
            try:
                enc_key, mac_key = self._derive_subkeys(master_key)
            finally:
                secure_zero(master_key)
            try:
                verifier = hmac_sha256(bytes(mac_key), b"SCS-KEYSTORE-UNLOCK-CHECK")
            finally:
                secure_zero(enc_key)
                secure_zero(mac_key)

            self._data = {
                "version": self._FORMAT_VERSION,
                "kdf_salt_b64": base64.b64encode(salt).decode("ascii"),
                "scrypt": {"n": scrypt_n, "r": SCRYPT_R, "p": SCRYPT_P},
                "verifier_b64": base64.b64encode(verifier).decode("ascii"),
                "keys": {},
            }
            self._save()

    def _store_secret_entry(
        self,
        key_id: str,
        key_type: str,
        secret_bytes: bytes,
        master_password: str,
        *,
        ttl_seconds: int,
        rotated_from: str | None = None,
        public_key_pem: bytes | None = None,
        fingerprint: str | None = None,
    ) -> KeyMetadata:
        if not key_id or not isinstance(key_id, str):
            raise ValidationError("key_id must be a non-empty string")
        if ttl_seconds <= 0:
            raise ValidationError("ttl_seconds must be positive")
        now = time.time()
        meta: dict[str, Any] = {
            "key_id": key_id,
            "key_type": key_type,
            "created_at": now,
            "expires_at": now + ttl_seconds,
            "status": "active",
            "rotated_from": rotated_from,
            "fingerprint": fingerprint,
            "public_key_pem": public_key_pem.decode("utf-8") if public_key_pem else None,
        }
        enc_key, mac_key = self._unlock_subkeys(master_password)
        try:
            aad = self._entry_aad(meta)
            pkt = encrypt_message(bytes(enc_key), secret_bytes, aad=aad)
            self._data["keys"][key_id] = {
                "meta": meta,
                "nonce_b64": base64.b64encode(pkt.nonce).decode("ascii"),
                "ciphertext_b64": base64.b64encode(pkt.ciphertext).decode("ascii"),
                "tag_b64": base64.b64encode(pkt.tag).decode("ascii"),
            }
            self._save()
        finally:
            secure_zero(enc_key)
            secure_zero(mac_key)
        return KeyMetadata(**meta)

    def create_symmetric_key(
        self,
        key_id: str,
        master_password: str,
        *,
        ttl_seconds: int = DEFAULT_SYMMETRIC_TTL_SECONDS,
    ) -> KeyMetadata:
        """Generate a fresh AES-256 key via CSPRNG and store it encrypted."""
        with self._lock:
            if key_id in self._data.get("keys", {}):
                raise KeyStoreError(f"Key '{key_id}' already exists")
            secret = bytearray(generate_aes_key(AES_KEY_SIZE))
            try:
                return self._store_secret_entry(
                    key_id,
                    "symmetric",
                    bytes(secret),
                    master_password,
                    ttl_seconds=ttl_seconds,
                )
            finally:
                secure_zero(secret)

    def create_rsa_keypair(
        self,
        key_id: str,
        master_password: str,
        *,
        bits: int = 3072,
        ttl_seconds: int = DEFAULT_RSA_TTL_SECONDS,
    ) -> KeyMetadata:
        """Generate an RSA-3072 keypair and store its private PEM encrypted."""
        with self._lock:
            if key_id in self._data.get("keys", {}):
                raise KeyStoreError(f"Key '{key_id}' already exists")
            pair = generate_rsa_keypair(bits)
            fp = compute_public_key_fingerprint(pair.public_key_pem)
            return self._store_secret_entry(
                key_id,
                "rsa",
                pair.private_key_pem,
                master_password,
                ttl_seconds=ttl_seconds,
                public_key_pem=pair.public_key_pem,
                fingerprint=fp,
            )

    def import_rsa_keypair(
        self,
        key_id: str,
        pair: RSAKeyPair,
        master_password: str,
        *,
        ttl_seconds: int = DEFAULT_RSA_TTL_SECONDS,
    ) -> KeyMetadata:
        """Encrypt and store an externally generated RSA-3072 keypair."""
        with self._lock:
            if key_id in self._data.get("keys", {}):
                raise KeyStoreError(f"Key '{key_id}' already exists")
            fp = compute_public_key_fingerprint(pair.public_key_pem)
            return self._store_secret_entry(
                key_id,
                "rsa",
                pair.private_key_pem,
                master_password,
                ttl_seconds=ttl_seconds,
                public_key_pem=pair.public_key_pem,
                fingerprint=fp,
            )

    def get_metadata(self, key_id: str) -> KeyMetadata:
        """Return public metadata for a stored key without unlocking secrets."""
        with self._lock:
            entry = self._data.get("keys", {}).get(key_id)
            if entry is None:
                raise KeyStoreError(f"Key '{key_id}' not found")
            return KeyMetadata(**entry["meta"])

    def list_keys(self) -> list[KeyMetadata]:
        """List metadata for all keys stored in the keystore."""
        with self._lock:
            return [KeyMetadata(**entry["meta"]) for entry in self._data.get("keys", {}).values()]

    def get_key_secret(
        self,
        key_id: str,
        master_password: str,
        *,
        allow_retired_for_decryption: bool = False,
        now: float | None = None,
    ) -> bytearray:
        """Decrypt and return key material as a mutable ``bytearray``.

        Enforces key active status and expiration unless ``allow_retired_for_decryption``
        is explicitly requested for decrypting archival data.
        """
        current_time = time.time() if now is None else now
        with self._lock:
            entry = self._data.get("keys", {}).get(key_id)
            if entry is None:
                raise KeyStoreError(f"Key '{key_id}' not found")
            meta = entry["meta"]
            status = meta["status"]
            if status == "revoked":
                raise KeyExpiredError(f"Key '{key_id}' has been revoked")
            if status != "active" and not allow_retired_for_decryption:
                raise KeyExpiredError(f"Key '{key_id}' is retired (status={status})")
            if current_time >= float(meta["expires_at"]) and not allow_retired_for_decryption:
                raise KeyExpiredError(f"Key '{key_id}' has expired")

            enc_key, mac_key = self._unlock_subkeys(master_password)
            try:
                aad = self._entry_aad(meta)
                nonce = base64.b64decode(entry["nonce_b64"])
                ct = base64.b64decode(entry["ciphertext_b64"])
                tag = base64.b64decode(entry["tag_b64"])
                try:
                    plaintext = decrypt_message(bytes(enc_key), nonce, ct, tag, aad=aad)
                except DecryptionError as exc:
                    raise KeyStoreError("Keystore entry authentication failed") from exc
                return bytearray(plaintext)
            finally:
                secure_zero(enc_key)
                secure_zero(mac_key)

    def _reencrypt_entry_status(
        self,
        key_id: str,
        new_status: str,
        master_password: str,
    ) -> None:
        """Re-seal an entry with updated metadata AAD so GCM tag binds the new status."""
        enc_key, mac_key = self._unlock_subkeys(master_password)
        try:
            entry = self._data["keys"][key_id]
            old_meta = entry["meta"]
            old_aad = self._entry_aad(old_meta)
            nonce = base64.b64decode(entry["nonce_b64"])
            ct = base64.b64decode(entry["ciphertext_b64"])
            tag = base64.b64decode(entry["tag_b64"])
            secret_buf = bytearray(decrypt_message(bytes(enc_key), nonce, ct, tag, aad=old_aad))
            try:
                new_meta = dict(old_meta)
                new_meta["status"] = new_status
                new_aad = self._entry_aad(new_meta)
                new_pkt = encrypt_message(bytes(enc_key), bytes(secret_buf), aad=new_aad)
                self._data["keys"][key_id] = {
                    "meta": new_meta,
                    "nonce_b64": base64.b64encode(new_pkt.nonce).decode("ascii"),
                    "ciphertext_b64": base64.b64encode(new_pkt.ciphertext).decode("ascii"),
                    "tag_b64": base64.b64encode(new_pkt.tag).decode("ascii"),
                }
            finally:
                secure_zero(secret_buf)
        finally:
            secure_zero(enc_key)
            secure_zero(mac_key)

    def rotate_symmetric_key(
        self,
        old_key_id: str,
        new_key_id: str,
        master_password: str,
        *,
        ttl_seconds: int = DEFAULT_SYMMETRIC_TTL_SECONDS,
    ) -> KeyMetadata:
        """Atomically retire ``old_key_id`` as rotated and generate ``new_key_id``."""
        with self._lock:
            entry = self._data.get("keys", {}).get(old_key_id)
            if entry is None:
                raise KeyStoreError(f"Key '{old_key_id}' not found")
            if entry["meta"]["key_type"] != "symmetric":
                raise ValidationError(f"Key '{old_key_id}' is not a symmetric key")
            if new_key_id in self._data["keys"]:
                raise KeyStoreError(f"Target key '{new_key_id}' already exists")

            self._reencrypt_entry_status(old_key_id, "rotated", master_password)
            secret = bytearray(generate_aes_key(AES_KEY_SIZE))
            try:
                return self._store_secret_entry(
                    new_key_id,
                    "symmetric",
                    bytes(secret),
                    master_password,
                    ttl_seconds=ttl_seconds,
                    rotated_from=old_key_id,
                )
            finally:
                secure_zero(secret)

    def rotate_rsa_key(
        self,
        old_key_id: str,
        new_key_id: str,
        master_password: str,
        *,
        bits: int = 3072,
        ttl_seconds: int = DEFAULT_RSA_TTL_SECONDS,
    ) -> KeyMetadata:
        """Atomically retire ``old_key_id`` and generate a fresh RSA-3072 keypair."""
        with self._lock:
            entry = self._data.get("keys", {}).get(old_key_id)
            if entry is None:
                raise KeyStoreError(f"Key '{old_key_id}' not found")
            if entry["meta"]["key_type"] != "rsa":
                raise ValidationError(f"Key '{old_key_id}' is not an RSA key")
            if new_key_id in self._data["keys"]:
                raise KeyStoreError(f"Target key '{new_key_id}' already exists")

            self._reencrypt_entry_status(old_key_id, "rotated", master_password)
            pair = generate_rsa_keypair(bits)
            fp = compute_public_key_fingerprint(pair.public_key_pem)
            return self._store_secret_entry(
                new_key_id,
                "rsa",
                pair.private_key_pem,
                master_password,
                ttl_seconds=ttl_seconds,
                rotated_from=old_key_id,
                public_key_pem=pair.public_key_pem,
                fingerprint=fp,
            )

    def revoke_key(self, key_id: str, master_password: str) -> None:
        """Permanently revoke a key and re-seal its authenticated metadata."""
        with self._lock:
            if key_id not in self._data.get("keys", {}):
                raise KeyStoreError(f"Key '{key_id}' not found")
            self._reencrypt_entry_status(key_id, "revoked", master_password)
            self._save()
