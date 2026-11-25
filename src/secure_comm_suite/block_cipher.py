"""Production Block Cipher Module (AES-256-GCM / EAX + Thread-Safe Workers).

This module provides authenticated symmetric encryption for messages and files
using PyCryptodome's constant-time, hardware-accelerated AES implementation.
It defaults strictly to **AES-256 in GCM mode** (NIST SP 800-38D) with a fresh
96-bit cryptographically random nonce per encryption call and a 128-bit tag.

It also repairs and extends the CSE461 course skeleton ``EncryptionWorker``:
the original skeleton constructed a single ``AES.new(...)`` object once in
``__init__`` and called ``encrypt_and_digest`` repeatedly inside ``run()``,
which violates PyCryptodome's single-use cipher object contract and would allow
catastrophic nonce reuse. Both :class:`EncryptionWorker` and the matching
:class:`DecryptionWorker` construct a fresh cipher object and fresh random nonce
for every queued message, returning ``(nonce, ciphertext, tag)`` tuples safely.
"""

from __future__ import annotations

import os
import queue
import struct
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes

from secure_comm_suite.exceptions import DecryptionError, ValidationError

AES_KEY_SIZE: int = 32  # 256 bits
GCM_NONCE_SIZE: int = 12  # 96 bits (NIST SP 800-38D recommended)
EAX_NONCE_SIZE: int = 16  # 128 bits (PyCryptodome default for EAX)
GCM_TAG_SIZE: int = 16  # 128 bits
FILE_CHUNK_SIZE: int = 64 * 1024  # 64 KiB streaming chunk size
_FILE_MAGIC: bytes = b"SCSGCM01"
_HEADER_STRUCT = struct.Struct("!8s12sI")  # magic, nonce, aad_len


class EncryptedPacket(NamedTuple):
    """Immutable container for authenticated symmetric encryption output.

    Supports positional unpacking (``nonce, ciphertext, tag = packet``) as well
    as named field access and length-prefixed binary serialization.
    """

    nonce: bytes
    ciphertext: bytes
    tag: bytes

    def to_bytes(self) -> bytes:
        """Serialize the packet into a length-prefixed binary frame."""
        return (
            struct.pack("!HI", len(self.nonce), len(self.tag))
            + self.nonce
            + self.tag
            + self.ciphertext
        )

    @classmethod
    def from_bytes(cls, data: bytes) -> EncryptedPacket:
        """Deserialize a binary frame produced by :meth:`to_bytes`."""
        if not isinstance(data, (bytes, bytearray)) or len(data) < 6:
            raise ValidationError("Invalid serialized EncryptedPacket frame")
        raw = bytes(data)
        nonce_len, tag_len = struct.unpack("!HI", raw[:6])
        expected_min = 6 + nonce_len + tag_len
        if nonce_len == 0 or tag_len == 0 or len(raw) < expected_min:
            raise ValidationError("Corrupted EncryptedPacket frame lengths")
        nonce = raw[6 : 6 + nonce_len]
        tag = raw[6 + nonce_len : 6 + nonce_len + tag_len]
        ciphertext = raw[6 + nonce_len + tag_len :]
        return cls(nonce=nonce, ciphertext=ciphertext, tag=tag)


@dataclass(frozen=True, slots=True)
class WorkerResult:
    """Envelope emitted by :class:`DecryptionWorker` when handling failed packets safely."""

    ok: bool
    plaintext: bytes | None = None
    error: str | None = None


def _validate_aes_key(key: bytes, *, require_256_bit: bool = True) -> bytes:
    """Validate symmetric key type and size without exposing key bytes."""
    if not isinstance(key, (bytes, bytearray)):
        raise ValidationError("AES key must be bytes or bytearray")
    key_bytes = bytes(key)
    if require_256_bit:
        if len(key_bytes) != AES_KEY_SIZE:
            raise ValidationError(f"AES-256 key must be exactly {AES_KEY_SIZE} bytes")
    elif len(key_bytes) not in (16, 24, 32):
        raise ValidationError("AES key must be 16, 24, or 32 bytes")
    return key_bytes


def _validate_bytes_arg(value: bytes, name: str) -> bytes:
    """Ensure binary payload arguments are bytes-like and normalized to bytes."""
    if not isinstance(value, (bytes, bytearray)):
        raise ValidationError(f"{name} must be bytes or bytearray")
    return bytes(value)


def generate_aes_key(key_size: int = AES_KEY_SIZE) -> bytes:
    """Generate a cryptographically random AES key.

    Args:
        key_size: Key length in bytes. Defaults to ``32`` (AES-256).

    Returns:
        Random key bytes drawn from the OS CSPRNG via ``get_random_bytes``.
    """
    if key_size not in (16, 24, 32):
        raise ValidationError("AES key_size must be 16, 24, or 32 bytes")
    return get_random_bytes(key_size)


def encrypt_message(
    key: bytes,
    plaintext: bytes,
    aad: bytes = b"",
) -> EncryptedPacket:
    """Encrypt and authenticate a message using AES-256-GCM.

    Generates a fresh 96-bit random nonce and instantiates a dedicated cipher
    instance for every invocation.

    Args:
        key: 32-byte AES-256 secret key.
        plaintext: Arbitrary byte payload to protect.
        aad: Optional additional authenticated data bound to the GCM tag.

    Returns:
        An :class:`EncryptedPacket` containing ``(nonce, ciphertext, tag)``.
    """
    valid_key = _validate_aes_key(key, require_256_bit=True)
    pt_bytes = _validate_bytes_arg(plaintext, "plaintext")
    aad_bytes = _validate_bytes_arg(aad, "aad")

    nonce = get_random_bytes(GCM_NONCE_SIZE)
    cipher = AES.new(valid_key, AES.MODE_GCM, nonce=nonce, mac_len=GCM_TAG_SIZE)
    if aad_bytes:
        cipher.update(aad_bytes)
    ciphertext, tag = cipher.encrypt_and_digest(pt_bytes)
    return EncryptedPacket(nonce=nonce, ciphertext=ciphertext, tag=tag)


def decrypt_message(
    key: bytes,
    nonce: bytes,
    ciphertext: bytes,
    tag: bytes,
    aad: bytes = b"",
) -> bytes:
    """Verify and decrypt an AES-256-GCM encrypted message.

    Args:
        key: 32-byte AES-256 secret key.
        nonce: 12-byte GCM nonce generated during encryption.
        ciphertext: Encrypted payload bytes.
        tag: 16-byte GCM authentication tag.
        aad: Additional authenticated data matching encryption.

    Returns:
        Authenticated plaintext bytes.

    Raises:
        DecryptionError: If authentication tag verification fails for any reason.
    """
    valid_key = _validate_aes_key(key, require_256_bit=True)
    nonce_bytes = _validate_bytes_arg(nonce, "nonce")
    ct_bytes = _validate_bytes_arg(ciphertext, "ciphertext")
    tag_bytes = _validate_bytes_arg(tag, "tag")
    aad_bytes = _validate_bytes_arg(aad, "aad")

    if len(nonce_bytes) != GCM_NONCE_SIZE:
        raise ValidationError(f"GCM nonce must be {GCM_NONCE_SIZE} bytes")
    if len(tag_bytes) != GCM_TAG_SIZE:
        raise ValidationError(f"GCM tag must be {GCM_TAG_SIZE} bytes")

    cipher = AES.new(valid_key, AES.MODE_GCM, nonce=nonce_bytes, mac_len=GCM_TAG_SIZE)
    if aad_bytes:
        cipher.update(aad_bytes)
    try:
        return cipher.decrypt_and_verify(ct_bytes, tag_bytes)
    except (ValueError, KeyError) as exc:
        raise DecryptionError("Authenticated decryption failed") from exc


def encrypt_file(
    key: bytes,
    input_path: Path | str,
    output_path: Path | str,
    aad: bytes = b"",
) -> EncryptedPacket:
    """Encrypt a file in 64 KiB streaming chunks using AES-256-GCM.

    File format written atomically:
    ``magic (8B: b'SCSGCM01') || nonce (12B) || aad_len (4B uint32) || aad || ciphertext || tag (16B)``

    The header fields (magic, nonce, aad_len, aad) are bound into GCM AAD so
    header modifications are rejected upon decryption.

    Args:
        key: 32-byte AES-256 key.
        input_path: Source plaintext file path.
        output_path: Destination encrypted file path.
        aad: Optional additional authenticated metadata.

    Returns:
        An :class:`EncryptedPacket` summarizing ``nonce``, empty placeholder for
        streamed ``ciphertext`` (or full metadata), and ``tag``. Specifically,
        ``nonce`` and ``tag`` match the written file.
    """
    valid_key = _validate_aes_key(key, require_256_bit=True)
    aad_bytes = _validate_bytes_arg(aad, "aad")
    src = Path(input_path)
    dst = Path(output_path)
    if not src.is_file():
        raise ValidationError(f"Source file does not exist: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)

    nonce = get_random_bytes(GCM_NONCE_SIZE)
    header = _HEADER_STRUCT.pack(_FILE_MAGIC, nonce, len(aad_bytes)) + aad_bytes
    cipher = AES.new(valid_key, AES.MODE_GCM, nonce=nonce, mac_len=GCM_TAG_SIZE)
    cipher.update(header)

    fd, tmp_name = tempfile.mkstemp(prefix=".scs_enc_", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fout, src.open("rb") as fin:
            fout.write(header)
            while chunk := fin.read(FILE_CHUNK_SIZE):
                fout.write(cipher.encrypt(chunk))
            tag = cipher.digest()
            fout.write(tag)
        os.replace(tmp_path, dst)
        return EncryptedPacket(nonce=nonce, ciphertext=b"", tag=tag)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def decrypt_file(
    key: bytes,
    input_path: Path | str,
    output_path: Path | str,
    expected_aad: bytes = b"",
) -> Path:
    """Verify and decrypt an AES-256-GCM encrypted file atomically.

    Plaintext chunks are staged into a temporary file and atomically moved to
    ``output_path`` only **after** the trailing 16-byte GCM authentication tag
    verifies cleanly. On any verification failure, the staging file is deleted
    so unauthenticated plaintext never reaches ``output_path``.

    Args:
        key: 32-byte AES-256 key.
        input_path: Source encrypted file created by :func:`encrypt_file`.
        output_path: Destination decrypted file path.
        expected_aad: Expected AAD provided during encryption.

    Returns:
        Resolved destination :class:`pathlib.Path`.

    Raises:
        DecryptionError: If header, AAD, ciphertext, or tag verification fails.
    """
    valid_key = _validate_aes_key(key, require_256_bit=True)
    aad_expected = _validate_bytes_arg(expected_aad, "expected_aad")
    src = Path(input_path)
    dst = Path(output_path)
    if not src.is_file():
        raise ValidationError(f"Encrypted file does not exist: {src}")

    file_size = src.stat().st_size
    min_size = _HEADER_STRUCT.size + GCM_TAG_SIZE
    if file_size < min_size:
        raise DecryptionError("Encrypted file is truncated or invalid")

    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".scs_dec_", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        with src.open("rb") as fin:
            fixed_header = fin.read(_HEADER_STRUCT.size)
            magic, nonce, aad_len = _HEADER_STRUCT.unpack(fixed_header)
            if magic != _FILE_MAGIC:
                raise DecryptionError("Unrecognized encrypted file header")
            min_with_aad = _HEADER_STRUCT.size + aad_len + GCM_TAG_SIZE
            if file_size < min_with_aad:
                raise DecryptionError("Encrypted file header lengths are invalid")

            file_aad = fin.read(aad_len)
            if file_aad != aad_expected:
                raise DecryptionError("Encrypted file AAD mismatch")

            header = fixed_header + file_aad
            ciphertext_len = file_size - len(header) - GCM_TAG_SIZE
            cipher = AES.new(valid_key, AES.MODE_GCM, nonce=nonce, mac_len=GCM_TAG_SIZE)
            cipher.update(header)

            with os.fdopen(fd, "wb") as fout:
                remaining = ciphertext_len
                while remaining > 0:
                    to_read = min(FILE_CHUNK_SIZE, remaining)
                    chunk = fin.read(to_read)
                    if len(chunk) != to_read:
                        raise DecryptionError("Unexpected EOF while reading ciphertext")
                    fout.write(cipher.decrypt(chunk))
                    remaining -= len(chunk)

            tag = fin.read(GCM_TAG_SIZE)
            if len(tag) != GCM_TAG_SIZE:
                raise DecryptionError("Missing authentication tag")
            try:
                cipher.verify(tag)
            except ValueError as exc:
                raise DecryptionError("Authenticated file decryption failed") from exc

        os.replace(tmp_path, dst)
        return dst
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class EncryptionWorker(threading.Thread):
    """Thread-safe queue worker performing authenticated AES encryption.

    Replaces the buggy CSE461 course skeleton that stored a single ``AES.new``
    cipher instance on ``self.cipher`` and attempted to reuse it across every
    queued message. Instead, each iteration draws a fresh random nonce and
    creates an isolated cipher instance inside ``run()``, outputting an
    :class:`EncryptedPacket` ``(nonce, ciphertext, tag)`` to ``ciphertext_queue``.
    """

    def __init__(
        self,
        plaintext_queue: queue.Queue[bytes | None],
        ciphertext_queue: queue.Queue[EncryptedPacket | None],
        key: bytes | None = None,
        mode: Literal["GCM", "EAX"] = "GCM",
        aad: bytes = b"",
        *,
        propagate_sentinel: bool = False,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "EncryptionWorker", daemon=True)
        if mode not in ("GCM", "EAX"):
            raise ValidationError("Supported worker modes are 'GCM' and 'EAX'")
        self.plaintext_queue = plaintext_queue
        self.ciphertext_queue = ciphertext_queue
        self._mode: Literal["GCM", "EAX"] = mode
        self._aes_mode = AES.MODE_GCM if mode == "GCM" else AES.MODE_EAX
        self._nonce_len = GCM_NONCE_SIZE if mode == "GCM" else EAX_NONCE_SIZE
        self._aad = _validate_bytes_arg(aad, "aad")
        self._propagate_sentinel = propagate_sentinel
        self._lock = threading.Lock()
        self.key: bytes = (
            generate_aes_key(AES_KEY_SIZE)
            if key is None
            else _validate_aes_key(key, require_256_bit=True)
        )
        self.processed_count: int = 0
        self.last_error: Exception | None = None

    def _encrypt_one(self, plaintext: bytes) -> EncryptedPacket:
        """Create a fresh cipher with a fresh nonce for a single message."""
        pt = _validate_bytes_arg(plaintext, "plaintext")
        nonce = get_random_bytes(self._nonce_len)
        with self._lock:
            key = self.key
            aad = self._aad
            aes_mode = self._aes_mode
        cipher = AES.new(key, aes_mode, nonce=nonce, mac_len=GCM_TAG_SIZE)
        if aad:
            cipher.update(aad)
        ciphertext, tag = cipher.encrypt_and_digest(pt)
        return EncryptedPacket(nonce=nonce, ciphertext=ciphertext, tag=tag)

    def run(self) -> None:
        """Consume plaintext items until ``None`` sentinel and emit packets."""
        while True:
            item = self.plaintext_queue.get()
            try:
                if item is None:
                    if self._propagate_sentinel:
                        self.ciphertext_queue.put(None)
                    break
                packet = self._encrypt_one(item)
                self.ciphertext_queue.put(packet)
                with self._lock:
                    self.processed_count += 1
            except Exception as exc:
                self.last_error = exc
                raise
            finally:
                self.plaintext_queue.task_done()


class DecryptionWorker(threading.Thread):
    """Matching thread-safe queue worker for :class:`EncryptionWorker`.

    Consumes ``(nonce, ciphertext, tag)`` tuples or :class:`EncryptedPacket`
    instances, creates a fresh cipher object per packet, verifies tags via
    ``decrypt_and_verify``, and writes either plaintext ``bytes`` (default) or
    :class:`WorkerResult` envelopes when ``emit_result_envelope=True``.
    """

    def __init__(
        self,
        ciphertext_queue: queue.Queue[EncryptedPacket | tuple[bytes, bytes, bytes] | None],
        plaintext_queue: queue.Queue[bytes | WorkerResult | None],
        key: bytes,
        mode: Literal["GCM", "EAX"] = "GCM",
        aad: bytes = b"",
        *,
        emit_result_envelope: bool = False,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name or "DecryptionWorker", daemon=True)
        if mode not in ("GCM", "EAX"):
            raise ValidationError("Supported worker modes are 'GCM' and 'EAX'")
        self.ciphertext_queue = ciphertext_queue
        self.plaintext_queue = plaintext_queue
        self._mode: Literal["GCM", "EAX"] = mode
        self._aes_mode = AES.MODE_GCM if mode == "GCM" else AES.MODE_EAX
        self._aad = _validate_bytes_arg(aad, "aad")
        self._emit_result_envelope = emit_result_envelope
        self._lock = threading.Lock()
        self.key = _validate_aes_key(key, require_256_bit=True)
        self.processed_count: int = 0
        self.rejected_count: int = 0

    def _decrypt_one(self, item: EncryptedPacket | tuple[bytes, bytes, bytes]) -> bytes:
        """Instantiate a fresh cipher and verify tag for one encrypted packet."""
        if not isinstance(item, tuple) or len(item) != 3:
            raise ValidationError("Encrypted queue item must be (nonce, ciphertext, tag)")
        nonce, ciphertext, tag = item
        nonce_b = _validate_bytes_arg(nonce, "nonce")
        ct_b = _validate_bytes_arg(ciphertext, "ciphertext")
        tag_b = _validate_bytes_arg(tag, "tag")
        with self._lock:
            key = self.key
            aad = self._aad
            aes_mode = self._aes_mode
        cipher = AES.new(key, aes_mode, nonce=nonce_b, mac_len=GCM_TAG_SIZE)
        if aad:
            cipher.update(aad)
        try:
            return cipher.decrypt_and_verify(ct_b, tag_b)
        except (ValueError, KeyError) as exc:
            raise DecryptionError("Authenticated decryption failed") from exc

    def run(self) -> None:
        """Consume encrypted items until ``None`` sentinel and emit verified output."""
        while True:
            item = self.ciphertext_queue.get()
            try:
                if item is None:
                    break
                try:
                    plaintext = self._decrypt_one(item)
                except (DecryptionError, ValidationError) as exc:
                    with self._lock:
                        self.rejected_count += 1
                    if self._emit_result_envelope:
                        self.plaintext_queue.put(WorkerResult(ok=False, error=str(exc)))
                    else:
                        self.plaintext_queue.put(None)
                else:
                    with self._lock:
                        self.processed_count += 1
                    if self._emit_result_envelope:
                        self.plaintext_queue.put(WorkerResult(ok=True, plaintext=plaintext))
                    else:
                        self.plaintext_queue.put(plaintext)
            finally:
                self.ciphertext_queue.task_done()
