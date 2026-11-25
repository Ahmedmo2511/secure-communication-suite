"""Cryptographic Hashing & Message Authentication Module (SHA-256 + HMAC-SHA256).

Provides integrity digests for messages and streamed files using FIPS 180-4
**SHA-256** and keyed message authentication using RFC 2104 **HMAC-SHA256**.
Every digest and MAC verification strictly invokes :func:`hmac.compare_digest`
to eliminate timing side-channel leaks.
"""

from __future__ import annotations

import hmac
from pathlib import Path

from Crypto.Hash import HMAC, SHA256

from secure_comm_suite.exceptions import IntegrityError, ValidationError

SHA256_DIGEST_SIZE: int = 32
FILE_HASH_CHUNK_SIZE: int = 64 * 1024


def _ensure_bytes(value: bytes, name: str) -> bytes:
    if not isinstance(value, (bytes, bytearray)):
        raise ValidationError(f"{name} must be bytes or bytearray")
    return bytes(value)


def sha256_digest(data: bytes) -> bytes:
    """Compute the raw 32-byte SHA-256 digest of ``data``."""
    return SHA256.new(_ensure_bytes(data, "data")).digest()


def sha256_hex(data: bytes) -> str:
    """Compute the lowercase 64-character hex SHA-256 digest of ``data``."""
    return SHA256.new(_ensure_bytes(data, "data")).hexdigest()


def sha256_file_bytes(file_path: Path | str, chunk_size: int = FILE_HASH_CHUNK_SIZE) -> bytes:
    """Stream a file in fixed chunks and return its raw 32-byte SHA-256 digest."""
    if chunk_size <= 0:
        raise ValidationError("chunk_size must be positive")
    path = Path(file_path)
    if not path.is_file():
        raise ValidationError(f"File does not exist: {path}")
    hasher = SHA256.new()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            hasher.update(chunk)
    return hasher.digest()


def sha256_file(file_path: Path | str, chunk_size: int = FILE_HASH_CHUNK_SIZE) -> str:
    """Stream a file and return its lowercase hex SHA-256 digest."""
    return sha256_file_bytes(file_path, chunk_size=chunk_size).hex()


def verify_sha256(data: bytes, expected_digest: bytes | str) -> bool:
    """Verify SHA-256 digest in constant time using :func:`hmac.compare_digest`."""
    actual = sha256_digest(data)
    if isinstance(expected_digest, str):
        try:
            expected_bytes = bytes.fromhex(expected_digest.strip())
        except ValueError:
            return False
    elif isinstance(expected_digest, (bytes, bytearray)):
        expected_bytes = bytes(expected_digest)
    else:
        raise ValidationError("expected_digest must be hex str or bytes")

    if len(expected_bytes) != SHA256_DIGEST_SIZE:
        return False
    return hmac.compare_digest(actual, expected_bytes)


def verify_file_sha256(file_path: Path | str, expected_hex: str) -> bool:
    """Verify a file's SHA-256 hex digest in constant time."""
    if not isinstance(expected_hex, str):
        raise ValidationError("expected_hex must be a string")
    actual = sha256_file_bytes(file_path)
    try:
        expected_bytes = bytes.fromhex(expected_hex.strip())
    except ValueError:
        return False
    if len(expected_bytes) != SHA256_DIGEST_SIZE:
        return False
    return hmac.compare_digest(actual, expected_bytes)


def verify_file_sha256_strict(file_path: Path | str, expected_hex: str) -> None:
    """Raise :class:`IntegrityError` if the file digest does not match ``expected_hex``."""
    if not verify_file_sha256(file_path, expected_hex):
        raise IntegrityError("File SHA-256 integrity verification failed")


def hmac_sha256(key: bytes, data: bytes) -> bytes:
    """Compute a 32-byte HMAC-SHA256 authentication tag over ``data``."""
    key_b = _ensure_bytes(key, "key")
    if not key_b:
        raise ValidationError("HMAC key must be non-empty")
    data_b = _ensure_bytes(data, "data")
    return HMAC.new(key_b, msg=data_b, digestmod=SHA256).digest()


def hmac_sha256_hex(key: bytes, data: bytes) -> str:
    """Compute a lowercase hex HMAC-SHA256 tag over ``data``."""
    return hmac_sha256(key, data).hex()


def hmac_sha256_file(
    key: bytes,
    file_path: Path | str,
    chunk_size: int = FILE_HASH_CHUNK_SIZE,
) -> bytes:
    """Compute HMAC-SHA256 over a file in streaming chunks."""
    key_b = _ensure_bytes(key, "key")
    if not key_b:
        raise ValidationError("HMAC key must be non-empty")
    if chunk_size <= 0:
        raise ValidationError("chunk_size must be positive")
    path = Path(file_path)
    if not path.is_file():
        raise ValidationError(f"File does not exist: {path}")
    mac = HMAC.new(key_b, digestmod=SHA256)
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            mac.update(chunk)
    return mac.digest()


def verify_hmac_sha256(key: bytes, data: bytes, expected_mac: bytes | str) -> bool:
    """Verify an HMAC-SHA256 tag in constant time via :func:`hmac.compare_digest`."""
    computed = hmac_sha256(key, data)
    if isinstance(expected_mac, str):
        try:
            expected_bytes = bytes.fromhex(expected_mac.strip())
        except ValueError:
            return False
    elif isinstance(expected_mac, (bytes, bytearray)):
        expected_bytes = bytes(expected_mac)
    else:
        raise ValidationError("expected_mac must be hex str or bytes")

    if len(expected_bytes) != SHA256_DIGEST_SIZE:
        return False
    return hmac.compare_digest(computed, expected_bytes)


def verify_file_hmac_sha256(
    key: bytes,
    file_path: Path | str,
    expected_mac: bytes | str,
) -> bool:
    """Verify a file's HMAC-SHA256 tag in constant time."""
    computed = hmac_sha256_file(key, file_path)
    if isinstance(expected_mac, str):
        try:
            expected_bytes = bytes.fromhex(expected_mac.strip())
        except ValueError:
            return False
    elif isinstance(expected_mac, (bytes, bytearray)):
        expected_bytes = bytes(expected_mac)
    else:
        raise ValidationError("expected_mac must be hex str or bytes")

    if len(expected_bytes) != SHA256_DIGEST_SIZE:
        return False
    return hmac.compare_digest(computed, expected_bytes)
