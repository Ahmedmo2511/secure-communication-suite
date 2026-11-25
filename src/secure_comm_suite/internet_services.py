"""Internet Services & Data-at-Rest Security Module.

Integrates Modules 1-5 over real TCP sockets and local filesystem storage:
1. **Authenticated ECDHE-RSA Secure Channel (:class:`SecureChannel`)**:
   - Ephemeral NIST P-256 ECDH key agreement signed by the server's long-term
     RSA-3072 PSS-SHA256 identity key and verified against trusted fingerprints
     (stopping MITM impersonation and guaranteeing forward secrecy).
   - ``HKDF-SHA256`` directional key schedule deriving independent
     ``client_write_key``, ``server_write_key``, and ``session_id`` values.
   - Mutual HMAC-SHA256 ``Finished`` verification before application data flows.
   - AES-256-GCM record framing binding ``(session_id, seq_no, record_type)``
     into GCM AAD and strictly enforcing monotonic sequence numbers to block
     replay, truncation, and reordering attacks.
2. **Multi-Client Secure Chat & File Transfer Server/Client**:
   - Concurrent threaded TCP server authenticating every client via Module 5's
     zero-password RSA-PSS challenge-response bound to ``channel.session_id``.
   - Supports broadcast chat, private direct messages, online user listing, and
     chunked binary file transfers with filename sanitization and end-to-end
     SHA-256 + RSA-PSS signature verification.
3. **Encrypted File Vault (:class:`EncryptedFileVault`)**:
   - Protects files at rest with AES-256-GCM streaming encryption, a ``KeyStore``
     master-password-protected vault key, an HMAC-SHA256 authenticated vault
     manifest, and atomic vault key rotation.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import queue
import secrets
import socket
import struct
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Crypto.Hash import SHA256
from Crypto.Protocol.KDF import HKDF

from secure_comm_suite.authentication import (
    AuthChallenge,
    AuthenticationManager,
    sign_challenge,
)
from secure_comm_suite.block_cipher import (
    GCM_NONCE_SIZE,
    GCM_TAG_SIZE,
    decrypt_file,
    decrypt_message,
    encrypt_file,
    encrypt_message,
)
from secure_comm_suite.exceptions import (
    AuthenticationFailedError,
    HandshakeError,
    IntegrityError,
    ProtocolError,
    ReplayOrReorderError,
    SignatureVerificationError,
    ValidationError,
)
from secure_comm_suite.hashing import (
    hmac_sha256,
    sha256_digest,
    sha256_file,
    verify_file_sha256,
    verify_hmac_sha256,
)
from secure_comm_suite.key_management import (
    KeyStore,
    PublicKeyRegistry,
    compute_public_key_fingerprint,
    ephemeral_key_buffer,
    secure_zero,
)
from secure_comm_suite.public_key import (
    derive_ecdh_shared_secret,
    generate_ephemeral_ecdh_keypair,
    rsa_pss_sign,
    rsa_pss_verify,
)

PROTOCOL_VERSION: str = "SCS/1.0"
MAX_FRAME_SIZE: int = 16 * 1024 * 1024  # 16 MiB
RECORD_HANDSHAKE_FINISHED: int = 0x01
RECORD_APP_JSON: int = 0x02
RECORD_CLOSE: int = 0x03
RECORD_FILE_CHUNK: int = 0x04

_FRAME_LEN_STRUCT = struct.Struct("!I")
_RECORD_HEADER_STRUCT = struct.Struct("!QB")  # seq_no (uint64), record_type (uint8)
_FILE_STREAM_CHUNK: int = 32 * 1024
_TRANSFER_ID_LEN: int = 16


def _file_manifest_bytes(transfer_id: str, filename: str, size: int, sha256_hex: str) -> bytes:
    """Build domain-separated file transfer manifest signed by the sender's RSA key."""
    return f"SCS-FILE-v1|{transfer_id}|{filename}|{size}|{sha256_hex}".encode("utf-8")


def send_frame(sock: socket.socket, payload: bytes) -> None:
    """Transmit a 4-byte length-prefixed frame completely over a TCP socket."""
    if not isinstance(payload, (bytes, bytearray)):
        raise ValidationError("Socket frame payload must be bytes")
    if len(payload) > MAX_FRAME_SIZE:
        raise ProtocolError("Outgoing frame exceeds MAX_FRAME_SIZE")
    header = _FRAME_LEN_STRUCT.pack(len(payload))
    sock.sendall(header + bytes(payload))


def _recv_exact(sock: socket.socket, num_bytes: int) -> bytes:
    """Receive exactly ``num_bytes`` from ``sock`` or raise :class:`ProtocolError`."""
    chunks: list[bytes] = []
    remaining = num_bytes
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ProtocolError("Socket closed prematurely while reading frame")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def recv_frame(sock: socket.socket, max_size: int = MAX_FRAME_SIZE) -> bytes:
    """Receive one 4-byte length-prefixed frame safely bounded by ``max_size``."""
    raw_len = _recv_exact(sock, _FRAME_LEN_STRUCT.size)
    (frame_len,) = _FRAME_LEN_STRUCT.unpack(raw_len)
    if frame_len == 0 or frame_len > max_size:
        raise ProtocolError(f"Invalid incoming frame length: {frame_len}")
    return _recv_exact(sock, frame_len)


def _handshake_signature_transcript(
    client_hello_raw: bytes,
    server_id: str,
    server_random: bytes,
    server_ecdh_pub: bytes,
) -> bytes:
    return (
        b"SCS-HANDSHAKE-SIG-v1|"
        + sha256_digest(client_hello_raw)
        + b"|"
        + server_id.encode("utf-8")
        + b"|"
        + server_random
        + b"|"
        + server_ecdh_pub
    )


def _derive_session_keys(
    shared_secret: bytes,
    transcript_hash: bytes,
) -> tuple[bytearray, bytearray, bytes, bytes]:
    """Derive directional AES-256 keys, session_id, and finished MAC key via HKDF."""
    with ephemeral_key_buffer(shared_secret) as secret_buf:
        okm = HKDF(
            master=bytes(secret_buf),
            key_len=112,  # 32 client + 32 server + 16 session_id + 32 finished_key
            salt=transcript_hash,
            hashmod=SHA256,
            context=b"SCS-CHANNEL-KEYS-v1",
        )
    client_key = bytearray(okm[:32])
    server_key = bytearray(okm[32:64])
    session_id = bytes(okm[64:80])
    finished_key = bytes(okm[80:112])
    return client_key, server_key, session_id, finished_key


class SecureChannel:
    """Authenticated, forward-secure, anti-replay encrypted TCP record channel."""

    def __init__(
        self,
        sock: socket.socket,
        *,
        is_server: bool,
        send_key: bytearray,
        recv_key: bytearray,
        session_id: bytes,
        peer_id: str,
    ) -> None:
        self._sock = sock
        self.is_server = is_server
        self._send_key = send_key
        self._recv_key = recv_key
        self.session_id = session_id
        self.peer_id = peer_id
        self._send_seq: int = 0
        self._recv_seq: int = 0
        self._send_lock = threading.Lock()
        self._recv_lock = threading.Lock()
        self._closed = False

    @property
    def send_seq(self) -> int:
        return self._send_seq

    @property
    def recv_seq(self) -> int:
        return self._recv_seq

    @staticmethod
    def _record_aad(session_id: bytes, seq_no: int, record_type: int) -> bytes:
        return b"SCS-REC-v1" + session_id + _RECORD_HEADER_STRUCT.pack(seq_no, record_type)

    def send_record(self, record_type: int, plaintext: bytes) -> None:
        """Encrypt and send one authenticated record bound to ``_send_seq``."""
        with self._send_lock:
            if self._closed:
                raise ProtocolError("Cannot send on closed SecureChannel")
            seq = self._send_seq
            aad = self._record_aad(self.session_id, seq, record_type)
            pkt = encrypt_message(bytes(self._send_key), plaintext, aad=aad)
            wire = (
                _RECORD_HEADER_STRUCT.pack(seq, record_type)
                + pkt.nonce
                + pkt.tag
                + pkt.ciphertext
            )
            send_frame(self._sock, wire)
            self._send_seq += 1

    def recv_record(self) -> tuple[int, bytes]:
        """Receive, verify sequence monotonicity, decrypt, and authenticate one record."""
        with self._recv_lock:
            if self._closed:
                raise ProtocolError("Cannot receive on closed SecureChannel")
            wire = recv_frame(self._sock)
            min_len = _RECORD_HEADER_STRUCT.size + GCM_NONCE_SIZE + GCM_TAG_SIZE
            if len(wire) < min_len:
                raise ProtocolError("Truncated encrypted channel record")

            wire_seq, record_type = _RECORD_HEADER_STRUCT.unpack(
                wire[: _RECORD_HEADER_STRUCT.size]
            )
            if wire_seq != self._recv_seq:
                raise ReplayOrReorderError(
                    f"Expected record sequence {self._recv_seq}, got {wire_seq}"
                )

            pos = _RECORD_HEADER_STRUCT.size
            nonce = wire[pos : pos + GCM_NONCE_SIZE]
            pos += GCM_NONCE_SIZE
            tag = wire[pos : pos + GCM_TAG_SIZE]
            ciphertext = wire[pos + GCM_TAG_SIZE :]

            aad = self._record_aad(self.session_id, wire_seq, record_type)
            plaintext = decrypt_message(bytes(self._recv_key), nonce, ciphertext, tag, aad=aad)
            self._recv_seq += 1
            return record_type, plaintext

    def send_json(self, message: dict[str, Any]) -> None:
        """Serialize JSON dictionary and send as ``RECORD_APP_JSON``."""
        raw = json.dumps(message, separators=(",", ":"), sort_keys=True).encode("utf-8")
        self.send_record(RECORD_APP_JSON, raw)

    def recv_json(self) -> dict[str, Any]:
        """Receive one ``RECORD_APP_JSON`` record and parse it safely."""
        record_type, payload = self.recv_record()
        if record_type == RECORD_CLOSE:
            raise ProtocolError("Peer closed SecureChannel")
        if record_type != RECORD_APP_JSON:
            raise ProtocolError(f"Unexpected record type {record_type}")
        parsed = json.loads(payload.decode("utf-8"))
        if not isinstance(parsed, dict):
            raise ProtocolError("JSON record payload must be an object")
        return parsed

    def close(self) -> None:
        """Send best-effort close notification, wipe directional session keys, and close socket."""
        if not self._closed:
            try:
                self.send_record(RECORD_CLOSE, b"close")
            except OSError:
                pass
            except ProtocolError:
                pass
        self._closed = True
        secure_zero(self._send_key)
        secure_zero(self._recv_key)
        try:
            self._sock.close()
        except OSError:
            pass

    @classmethod
    def client_handshake(
        cls,
        sock: socket.socket,
        *,
        expected_server_id: str,
        trusted_server_pub_pem: bytes | None = None,
        registry: PublicKeyRegistry | None = None,
    ) -> SecureChannel:
        """Perform ECDHE-RSA client handshake, verifying server identity & Finished MAC."""
        c_priv_der, c_pub_der = generate_ephemeral_ecdh_keypair()
        client_random = secrets.token_bytes(32)
        client_hello = {
            "type": "ClientHello",
            "version": PROTOCOL_VERSION,
            "client_random_b64": base64.b64encode(client_random).decode("ascii"),
            "client_ecdh_pub_b64": base64.b64encode(c_pub_der).decode("ascii"),
        }
        client_hello_raw = json.dumps(client_hello, sort_keys=True).encode("utf-8")
        send_frame(sock, client_hello_raw)

        server_hello_raw = recv_frame(sock)
        try:
            server_hello = json.loads(server_hello_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HandshakeError("Malformed ServerHello") from exc

        if (
            server_hello.get("type") != "ServerHello"
            or server_hello.get("version") != PROTOCOL_VERSION
        ):
            raise HandshakeError("Protocol version or ServerHello mismatch")

        server_id = str(server_hello.get("server_id", ""))
        if server_id != expected_server_id:
            raise HandshakeError(f"Unexpected server identity '{server_id}'")

        server_pub_pem = str(server_hello["server_rsa_pub_pem"]).encode("utf-8")
        if trusted_server_pub_pem is not None:
            if compute_public_key_fingerprint(server_pub_pem) != compute_public_key_fingerprint(
                trusted_server_pub_pem
            ):
                raise HandshakeError("Server RSA public key does not match pinned key")
        elif registry is not None:
            if not registry.verify_public_key(server_id, server_pub_pem):
                raise HandshakeError("Server RSA key failed PKI registry fingerprint check")
        else:
            raise ValidationError("Client must supply trusted_server_pub_pem or registry")

        server_random = base64.b64decode(server_hello["server_random_b64"])
        server_ecdh_pub = base64.b64decode(server_hello["server_ecdh_pub_b64"])
        signature = base64.b64decode(server_hello["signature_b64"])

        sig_transcript = _handshake_signature_transcript(
            client_hello_raw,
            server_id,
            server_random,
            server_ecdh_pub,
        )
        if not rsa_pss_verify(server_pub_pem, sig_transcript, signature):
            raise HandshakeError("Invalid server RSA-PSS handshake signature (possible MITM)")

        shared_secret = derive_ecdh_shared_secret(c_priv_der, server_ecdh_pub)
        transcript_hash = sha256_digest(client_hello_raw + server_hello_raw)
        client_key, server_key, session_id, finished_key = _derive_session_keys(
            shared_secret, transcript_hash
        )

        channel = cls(
            sock,
            is_server=False,
            send_key=client_key,
            recv_key=server_key,
            session_id=session_id,
            peer_id=server_id,
        )

        client_finished = hmac_sha256(finished_key, b"CLIENT-FINISHED|" + transcript_hash)
        channel.send_record(RECORD_HANDSHAKE_FINISHED, client_finished)

        rec_type, server_finished = channel.recv_record()
        expected_server_finished = hmac_sha256(
            finished_key, b"SERVER-FINISHED|" + transcript_hash
        )
        if rec_type != RECORD_HANDSHAKE_FINISHED or not hmac.compare_digest(
            server_finished, expected_server_finished
        ):
            channel.close()
            raise HandshakeError("Server Finished verification failed")

        return channel

    @classmethod
    def server_handshake(
        cls,
        sock: socket.socket,
        *,
        server_id: str,
        server_rsa_private_pem: bytes,
        server_rsa_public_pem: bytes,
    ) -> SecureChannel:
        """Perform ECDHE-RSA server handshake, signing ephemeral parameters with RSA-3072 PSS."""
        client_hello_raw = recv_frame(sock)
        try:
            client_hello = json.loads(client_hello_raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HandshakeError("Malformed ClientHello") from exc

        if (
            client_hello.get("type") != "ClientHello"
            or client_hello.get("version") != PROTOCOL_VERSION
        ):
            raise HandshakeError("Protocol version or ClientHello mismatch")

        client_ecdh_pub = base64.b64decode(client_hello["client_ecdh_pub_b64"])
        s_priv_der, s_pub_der = generate_ephemeral_ecdh_keypair()
        server_random = secrets.token_bytes(32)

        sig_transcript = _handshake_signature_transcript(
            client_hello_raw,
            server_id,
            server_random,
            s_pub_der,
        )
        signature = rsa_pss_sign(server_rsa_private_pem, sig_transcript)

        server_hello = {
            "type": "ServerHello",
            "version": PROTOCOL_VERSION,
            "server_id": server_id,
            "server_random_b64": base64.b64encode(server_random).decode("ascii"),
            "server_ecdh_pub_b64": base64.b64encode(s_pub_der).decode("ascii"),
            "server_rsa_pub_pem": bytes(server_rsa_public_pem).decode("utf-8"),
            "signature_b64": base64.b64encode(signature).decode("ascii"),
        }
        server_hello_raw = json.dumps(server_hello, sort_keys=True).encode("utf-8")
        send_frame(sock, server_hello_raw)

        shared_secret = derive_ecdh_shared_secret(s_priv_der, client_ecdh_pub)
        transcript_hash = sha256_digest(client_hello_raw + server_hello_raw)
        client_key, server_key, session_id, finished_key = _derive_session_keys(
            shared_secret, transcript_hash
        )

        channel = cls(
            sock,
            is_server=True,
            send_key=server_key,
            recv_key=client_key,
            session_id=session_id,
            peer_id="unauthenticated-client",
        )

        rec_type, client_finished = channel.recv_record()
        expected_client_finished = hmac_sha256(
            finished_key, b"CLIENT-FINISHED|" + transcript_hash
        )
        if rec_type != RECORD_HANDSHAKE_FINISHED or not hmac.compare_digest(
            client_finished, expected_client_finished
        ):
            channel.close()
            raise HandshakeError("Client Finished verification failed")

        server_finished = hmac_sha256(finished_key, b"SERVER-FINISHED|" + transcript_hash)
        channel.send_record(RECORD_HANDSHAKE_FINISHED, server_finished)
        return channel


def _sanitize_filename(raw_name: str) -> str:
    """Prevent directory traversal by restricting transferred names to safe base filenames."""
    base = Path(raw_name).name.strip()
    if not base or base in (".", "..") or any(ch in base for ch in ("/", "\\", "\x00")):
        raise ValidationError("Unsafe or empty filename")
    return base


class SecureChatServer:
    """Multi-client encrypted chat and integrity-verified file transfer TCP server."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        server_id: str,
        server_rsa_private_pem: bytes,
        server_rsa_public_pem: bytes,
        auth_manager: AuthenticationManager,
        storage_dir: Path | str,
    ) -> None:
        self.host = host
        self.port = port
        self.server_id = server_id
        self._server_priv_pem = server_rsa_private_pem
        self._server_pub_pem = server_rsa_public_pem
        self.auth_manager = auth_manager
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)

        self._server_sock: socket.socket | None = None
        self._accept_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._clients_lock = threading.RLock()
        self._clients: dict[str, SecureChannel] = {}
        self._client_threads: list[threading.Thread] = []
        self.received_files: list[dict[str, Any]] = []

    @property
    def bound_address(self) -> tuple[str, int]:
        if self._server_sock is None:
            raise RuntimeError("Server socket is not bound")
        addr = self._server_sock.getsockname()
        return str(addr[0]), int(addr[1])

    def start(self) -> tuple[str, int]:
        """Bind listening TCP socket and launch the background accept loop."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(64)
        sock.settimeout(0.25)
        self._server_sock = sock
        self._stop_event.clear()
        self._accept_thread = threading.Thread(
            target=self._accept_loop,
            name="SecureChatServer-Accept",
            daemon=True,
        )
        self._accept_thread.start()
        return self.bound_address

    def stop(self) -> None:
        """Stop accepting connections and close all active client channels."""
        self._stop_event.set()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
        with self._clients_lock:
            for ch in list(self._clients.values()):
                ch.close()
            self._clients.clear()
        if self._accept_thread is not None:
            self._accept_thread.join(timeout=2.0)

    def _accept_loop(self) -> None:
        assert self._server_sock is not None
        while not self._stop_event.is_set():
            try:
                conn, _ = self._server_sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            conn.settimeout(15.0)
            thread = threading.Thread(
                target=self._handle_client,
                args=(conn,),
                daemon=True,
            )
            self._client_threads.append(thread)
            thread.start()

    def _authenticate_client(self, channel: SecureChannel) -> str:
        """Run zero-password RSA-PSS challenge-response over the encrypted channel."""
        auth_req = channel.recv_json()
        if auth_req.get("action") != "AUTH_REQUEST" or not auth_req.get("username"):
            raise AuthenticationFailedError("Expected AUTH_REQUEST with username")
        username = str(auth_req["username"])

        challenge = self.auth_manager.issue_challenge(
            username, channel_binding=channel.session_id
        )
        channel.send_json({"action": "AUTH_CHALLENGE", "challenge": challenge.to_dict()})

        resp = channel.recv_json()
        if resp.get("action") != "AUTH_RESPONSE":
            raise AuthenticationFailedError("Expected AUTH_RESPONSE")
        signature = base64.b64decode(resp["signature_b64"])

        profile = self.auth_manager.verify_challenge_response(
            challenge.challenge_id,
            username,
            signature,
            channel_binding=channel.session_id,
        )
        channel.peer_id = profile.username
        channel.send_json(
            {
                "action": "AUTH_OK",
                "username": profile.username,
                "fingerprint": profile.public_key_fingerprint,
            }
        )
        return profile.username

    def _handle_client(self, conn: socket.socket) -> None:
        channel: SecureChannel | None = None
        username: str | None = None
        try:
            channel = SecureChannel.server_handshake(
                conn,
                server_id=self.server_id,
                server_rsa_private_pem=self._server_priv_pem,
                server_rsa_public_pem=self._server_pub_pem,
            )
            username = self._authenticate_client(channel)
            with self._clients_lock:
                self._clients[username] = channel

            self._serve_client_loop(username, channel)
        except Exception as exc:
            if channel is not None:
                try:
                    channel.send_json({"action": "ERROR", "message": str(exc)})
                except Exception:
                    pass
        finally:
            if username is not None:
                with self._clients_lock:
                    if self._clients.get(username) is channel:
                        self._clients.pop(username, None)
            if channel is not None:
                channel.close()
            else:
                try:
                    conn.close()
                except OSError:
                    pass

    def _serve_client_loop(self, username: str, channel: SecureChannel) -> None:
        transfers: dict[str, dict[str, Any]] = {}
        while not self._stop_event.is_set():
            try:
                rec_type, raw_payload = channel.recv_record()
            except TimeoutError:
                continue
            if rec_type == RECORD_CLOSE:
                break
            if rec_type == RECORD_FILE_CHUNK:
                if len(raw_payload) < _TRANSFER_ID_LEN:
                    raise ProtocolError("Malformed binary file chunk record")
                transfer_id = raw_payload[:_TRANSFER_ID_LEN].decode("ascii")
                chunk = raw_payload[_TRANSFER_ID_LEN:]
                state = transfers.get(transfer_id)
                if state is None:
                    raise ProtocolError("Unknown file transfer_id")
                with state["tmp_path"].open("ab") as fh:
                    fh.write(chunk)
                state["bytes_written"] += len(chunk)
                continue
            if rec_type != RECORD_APP_JSON:
                raise ProtocolError(f"Unexpected record type {rec_type}")
            msg = json.loads(raw_payload.decode("utf-8"))
            if not isinstance(msg, dict):
                raise ProtocolError("JSON record payload must be an object")
            action = msg.get("action")
            if action == "CHAT_BROADCAST":
                text = str(msg.get("text", ""))
                packet = {"action": "CHAT_MESSAGE", "from": username, "to": "*", "text": text}
                self._broadcast(packet)
            elif action == "CHAT_DIRECT":
                recipient = str(msg.get("to", ""))
                text = str(msg.get("text", ""))
                packet = {
                    "action": "CHAT_MESSAGE",
                    "from": username,
                    "to": recipient,
                    "text": text,
                }
                self._send_direct(channel, recipient, packet)
            elif action == "USER_LIST":
                with self._clients_lock:
                    users = sorted(self._clients.keys())
                channel.send_json({"action": "USER_LIST_RESULT", "users": users})
            elif action == "FILE_TRANSFER_INIT":
                raw_name = str(msg["filename"])
                if any(sep in raw_name for sep in ("/", "\\", "..")):
                    raise ValidationError("Unsafe path traversal characters in filename")
                safe_name = _sanitize_filename(raw_name)
                transfer_id = str(msg["transfer_id"])
                expected_sha256 = str(msg["sha256"])
                expected_size = int(msg["size"])
                sig_b64 = msg.get("signature_b64")
                if not isinstance(sig_b64, str):
                    raise SignatureVerificationError("Missing sender RSA-PSS file manifest signature")
                manifest_bytes = _file_manifest_bytes(
                    transfer_id, safe_name, expected_size, expected_sha256
                )
                sender_pub = self.auth_manager.user_db.get_public_key(username)
                if not rsa_pss_verify(sender_pub, manifest_bytes, base64.b64decode(sig_b64)):
                    raise SignatureVerificationError("Invalid sender RSA-PSS file manifest signature")
                fd, tmp_path_str = tempfile.mkstemp(
                    prefix=f".scs_rx_{username}_", dir=str(self.storage_dir)
                )
                os.close(fd)
                transfers[transfer_id] = {
                    "filename": safe_name,
                    "expected_sha256": expected_sha256,
                    "expected_size": expected_size,
                    "tmp_path": Path(tmp_path_str),
                    "bytes_written": 0,
                }
                channel.send_json({"action": "FILE_TRANSFER_READY", "transfer_id": transfer_id})
            elif action == "FILE_TRANSFER_CHUNK":
                transfer_id = str(msg["transfer_id"])
                state = transfers.get(transfer_id)
                if state is None:
                    raise ProtocolError("Unknown file transfer_id")
                chunk = base64.b64decode(msg["data_b64"])
                with state["tmp_path"].open("ab") as fh:
                    fh.write(chunk)
                state["bytes_written"] += len(chunk)
            elif action == "FILE_TRANSFER_END":
                transfer_id = str(msg["transfer_id"])
                state = transfers.pop(transfer_id, None)
                if state is None:
                    raise ProtocolError("Unknown file transfer_id")
                tmp_path: Path = state["tmp_path"]
                try:
                    if state["bytes_written"] != state["expected_size"]:
                        raise IntegrityError("Transferred byte count mismatch")
                    if not verify_file_sha256(tmp_path, state["expected_sha256"]):
                        raise IntegrityError("Transferred file SHA-256 verification failed")
                    dest_path = self.storage_dir / f"{username}_{state['filename']}"
                    os.replace(tmp_path, dest_path)
                    actual_sha = sha256_file(dest_path)
                    record = {
                        "sender": username,
                        "filename": state["filename"],
                        "path": str(dest_path),
                        "sha256": actual_sha,
                        "size": state["bytes_written"],
                    }
                    with self._clients_lock:
                        self.received_files.append(record)
                    channel.send_json(
                        {
                            "action": "FILE_TRANSFER_ACK",
                            "transfer_id": transfer_id,
                            "filename": state["filename"],
                            "sha256": actual_sha,
                            "verified": True,
                        }
                    )
                except Exception:
                    tmp_path.unlink(missing_ok=True)
                    raise
            elif action == "DISCONNECT":
                break
            else:
                channel.send_json({"action": "ERROR", "message": f"Unsupported action: {action}"})

    def _broadcast(self, packet: dict[str, Any]) -> None:
        with self._clients_lock:
            targets = list(self._clients.values())
        for target in targets:
            try:
                target.send_json(packet)
            except Exception:
                pass

    def _send_direct(
        self,
        sender_channel: SecureChannel,
        recipient: str,
        packet: dict[str, Any],
    ) -> None:
        with self._clients_lock:
            target = self._clients.get(recipient)
        if target is None:
            sender_channel.send_json(
                {"action": "ERROR", "message": f"Recipient '{recipient}' is not online"}
            )
            return
        target.send_json(packet)


class SecureChatClient:
    """Thread-safe authenticated client over :class:`SecureChannel`."""

    def __init__(
        self,
        username: str,
        private_key_pem: bytes,
        *,
        expected_server_id: str,
        trusted_server_pub_pem: bytes | None = None,
        registry: PublicKeyRegistry | None = None,
        on_chat_message: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.username = username
        self._private_key_pem = private_key_pem
        self.expected_server_id = expected_server_id
        self._trusted_server_pub_pem = trusted_server_pub_pem
        self._registry = registry
        self._on_chat_message = on_chat_message
        self.channel: SecureChannel | None = None
        self._incoming: queue.Queue[dict[str, Any]] = queue.Queue()
        self._rx_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._last_error: Exception | None = None

    def connect(self, host: str, port: int, *, timeout: float = 10.0) -> dict[str, Any]:
        """Connect TCP socket, run ECDHE-RSA handshake, and complete challenge-response."""
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.settimeout(timeout)
        channel = SecureChannel.client_handshake(
            sock,
            expected_server_id=self.expected_server_id,
            trusted_server_pub_pem=self._trusted_server_pub_pem,
            registry=self._registry,
        )
        channel.send_json({"action": "AUTH_REQUEST", "username": self.username})
        chal_msg = channel.recv_json()
        if chal_msg.get("action") != "AUTH_CHALLENGE":
            channel.close()
            raise AuthenticationFailedError(str(chal_msg.get("message", "Auth failed")))

        challenge = AuthChallenge.from_dict(
            chal_msg["challenge"], channel_binding=channel.session_id
        )
        signature = sign_challenge(
            self._private_key_pem,
            challenge,
            channel_binding=channel.session_id,
        )
        channel.send_json(
            {
                "action": "AUTH_RESPONSE",
                "signature_b64": base64.b64encode(signature).decode("ascii"),
            }
        )
        auth_ok = channel.recv_json()
        if auth_ok.get("action") != "AUTH_OK":
            channel.close()
            raise AuthenticationFailedError(str(auth_ok.get("message", "Challenge rejected")))

        self.channel = channel
        sock.settimeout(0.5)
        self._stop_event.clear()
        self._rx_thread = threading.Thread(
            target=self._recv_loop,
            name=f"SecureClient-Rx-{self.username}",
            daemon=True,
        )
        self._rx_thread.start()
        return auth_ok

    def _recv_loop(self) -> None:
        assert self.channel is not None
        while not self._stop_event.is_set():
            try:
                msg = self.channel.recv_json()
            except TimeoutError:
                continue
            except Exception as exc:
                self._last_error = exc
                break
            if msg.get("action") == "CHAT_MESSAGE" and self._on_chat_message is not None:
                try:
                    self._on_chat_message(msg)
                except Exception:
                    pass
            self._incoming.put(msg)

    def send_broadcast(self, text: str) -> None:
        if self.channel is None:
            raise ProtocolError("Client is not connected")
        self.channel.send_json({"action": "CHAT_BROADCAST", "text": text})

    def send_direct(self, recipient: str, text: str) -> None:
        if self.channel is None:
            raise ProtocolError("Client is not connected")
        self.channel.send_json({"action": "CHAT_DIRECT", "to": recipient, "text": text})

    def request_user_list(self, timeout: float = 3.0) -> list[str]:
        if self.channel is None:
            raise ProtocolError("Client is not connected")
        self.channel.send_json({"action": "USER_LIST"})
        msg = self.wait_for_action("USER_LIST_RESULT", timeout=timeout)
        return [str(u) for u in msg["users"]]

    def send_file(self, file_path: Path | str, timeout: float = 10.0) -> dict[str, Any]:
        """Stream a file in binary encrypted records with RSA-PSS manifest & SHA-256 ACK."""
        if self.channel is None:
            raise ProtocolError("Client is not connected")
        src = Path(file_path)
        if not src.is_file():
            raise ValidationError(f"File not found: {src}")
        transfer_id = secrets.token_hex(8)
        expected_sha256 = sha256_file(src)
        size = src.stat().st_size
        manifest_sig = rsa_pss_sign(
            self._private_key_pem,
            _file_manifest_bytes(transfer_id, src.name, size, expected_sha256),
        )

        self.channel.send_json(
            {
                "action": "FILE_TRANSFER_INIT",
                "transfer_id": transfer_id,
                "filename": src.name,
                "size": size,
                "sha256": expected_sha256,
                "signature_b64": base64.b64encode(manifest_sig).decode("ascii"),
            }
        )
        ready = self.wait_for_action("FILE_TRANSFER_READY", timeout=timeout)
        if ready.get("transfer_id") != transfer_id:
            raise ProtocolError("Transfer ID mismatch")

        tid_prefix = transfer_id.encode("ascii")
        with src.open("rb") as fh:
            while chunk := fh.read(_FILE_STREAM_CHUNK):
                self.channel.send_record(RECORD_FILE_CHUNK, tid_prefix + chunk)

        self.channel.send_json({"action": "FILE_TRANSFER_END", "transfer_id": transfer_id})
        ack = self.wait_for_action("FILE_TRANSFER_ACK", timeout=timeout)
        if not ack.get("verified") or ack.get("sha256") != expected_sha256:
            raise IntegrityError("Server file verification failed")
        return ack

    def wait_for_action(self, action: str, *, timeout: float = 5.0) -> dict[str, Any]:
        """Wait for a specific incoming message action while preserving others in queue."""
        deadline = time.monotonic() + timeout
        deferred: list[dict[str, Any]] = []
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for action '{action}'")
                msg = self._incoming.get(timeout=remaining)
                if msg.get("action") == action:
                    return msg
                if msg.get("action") == "ERROR":
                    raise ProtocolError(str(msg.get("message", "Server error")))
                deferred.append(msg)
        finally:
            for item in deferred:
                self._incoming.put(item)

    def receive_chat_message(self, timeout: float = 5.0) -> dict[str, Any]:
        """Await the next incoming ``CHAT_MESSAGE`` packet."""
        return self.wait_for_action("CHAT_MESSAGE", timeout=timeout)

    def close(self) -> None:
        self._stop_event.set()
        if self.channel is not None:
            try:
                self.channel.send_json({"action": "DISCONNECT"})
            except Exception:
                pass
            self.channel.close()
            self.channel = None
        if self._rx_thread is not None:
            self._rx_thread.join(timeout=2.0)


@dataclass(frozen=True, slots=True)
class VaultEntry:
    """Metadata describing an encrypted file stored in :class:`EncryptedFileVault`."""

    entry_name: str
    blob_name: str
    key_id: str
    original_sha256: str
    original_size: int
    added_at: float


class EncryptedFileVault:
    """Data-at-rest encrypted file vault combining KeyStore, AES-256-GCM, and HMAC."""

    _MANIFEST_NAME = "vault_manifest.json"
    _ACTIVE_KEY_ID = "vault-active"

    def __init__(self, vault_dir: Path | str) -> None:
        self.vault_dir = Path(vault_dir)
        self.keystore_path = self.vault_dir / "vault.keystore.json"
        self.manifest_path = self.vault_dir / self._MANIFEST_NAME
        self.blobs_dir = self.vault_dir / "blobs"
        self._lock = threading.RLock()

    def initialize(self, master_password: str, *, overwrite: bool = False) -> None:
        """Create vault keystore, initial AES-256 vault key, and HMAC-authenticated manifest."""
        with self._lock:
            self.vault_dir.mkdir(parents=True, exist_ok=True)
            self.blobs_dir.mkdir(parents=True, exist_ok=True)
            ks = KeyStore(self.keystore_path)
            ks.initialize(master_password, overwrite=overwrite)
            ks.create_symmetric_key(self._ACTIVE_KEY_ID, master_password)
            ks.create_symmetric_key("vault-manifest-mac", master_password)
            manifest = {"version": 1, "active_key_id": self._ACTIVE_KEY_ID, "entries": {}}
            self._write_manifest(manifest, master_password)

    def _load_verified_manifest(self, master_password: str) -> dict[str, Any]:
        if not self.manifest_path.exists():
            raise IntegrityError("Vault has not been initialized")
        raw = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest = raw["manifest"]
        mac_hex = raw["hmac_sha256"]
        ks = KeyStore(self.keystore_path)
        mac_key = ks.get_key_secret("vault-manifest-mac", master_password)
        try:
            canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
            if not verify_hmac_sha256(bytes(mac_key), canonical, mac_hex):
                raise IntegrityError("Vault manifest HMAC verification failed (tampering detected)")
            return manifest
        finally:
            secure_zero(mac_key)

    def _write_manifest(self, manifest: dict[str, Any], master_password: str) -> None:
        ks = KeyStore(self.keystore_path)
        mac_key = ks.get_key_secret("vault-manifest-mac", master_password)
        try:
            canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
            mac_hex = hmac_sha256(bytes(mac_key), canonical).hex()
        finally:
            secure_zero(mac_key)

        wrapper = {"manifest": manifest, "hmac_sha256": mac_hex}
        fd, tmp_name = tempfile.mkstemp(prefix=".scs_vault_", dir=str(self.vault_dir))
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(wrapper, indent=2, sort_keys=True))
            os.replace(tmp_path, self.manifest_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def add_file(
        self,
        source_path: Path | str,
        master_password: str,
        *,
        entry_name: str | None = None,
    ) -> VaultEntry:
        """Encrypt ``source_path`` with AES-256-GCM and record SHA-256 metadata in the vault."""
        src = Path(source_path)
        if not src.is_file():
            raise ValidationError(f"Source file does not exist: {src}")
        safe_name = _sanitize_filename(entry_name or src.name)
        with self._lock:
            manifest = self._load_verified_manifest(master_password)
            active_key_id = str(manifest["active_key_id"])
            ks = KeyStore(self.keystore_path)
            aes_key = ks.get_key_secret(active_key_id, master_password)
            try:
                digest = sha256_file(src)
                blob_name = f"{secrets.token_hex(12)}.vault"
                blob_path = self.blobs_dir / blob_name
                aad = f"vault:{safe_name}:{active_key_id}".encode("utf-8")
                encrypt_file(bytes(aes_key), src, blob_path, aad=aad)
            finally:
                secure_zero(aes_key)

            entry_dict = {
                "entry_name": safe_name,
                "blob_name": blob_name,
                "key_id": active_key_id,
                "original_sha256": digest,
                "original_size": src.stat().st_size,
                "added_at": time.time(),
            }
            manifest["entries"][safe_name] = entry_dict
            self._write_manifest(manifest, master_password)
            return VaultEntry(**entry_dict)

    def extract_file(
        self,
        entry_name: str,
        destination_path: Path | str,
        master_password: str,
    ) -> Path:
        """Decrypt an entry from the vault and verify both GCM tag and original SHA-256."""
        safe_name = _sanitize_filename(entry_name)
        with self._lock:
            manifest = self._load_verified_manifest(master_password)
            entry = manifest["entries"].get(safe_name)
            if entry is None:
                raise ValidationError(f"Vault entry '{safe_name}' not found")
            key_id = str(entry["key_id"])
            blob_path = self.blobs_dir / str(entry["blob_name"])
            ks = KeyStore(self.keystore_path)
            aes_key = ks.get_key_secret(
                key_id,
                master_password,
                allow_retired_for_decryption=True,
            )
            try:
                aad = f"vault:{safe_name}:{key_id}".encode("utf-8")
                out_path = decrypt_file(
                    bytes(aes_key), blob_path, destination_path, expected_aad=aad
                )
            finally:
                secure_zero(aes_key)

            if not verify_file_sha256(out_path, str(entry["original_sha256"])):
                out_path.unlink(missing_ok=True)
                raise IntegrityError("Decrypted vault file SHA-256 does not match manifest")
            return out_path

    def list_files(self, master_password: str) -> list[VaultEntry]:
        """Return verified metadata entries stored inside the vault."""
        with self._lock:
            manifest = self._load_verified_manifest(master_password)
            return [VaultEntry(**entry) for entry in manifest["entries"].values()]

    def remove_file(self, entry_name: str, master_password: str) -> None:
        """Securely overwrite and delete a vault blob and update the HMAC manifest."""
        safe_name = _sanitize_filename(entry_name)
        with self._lock:
            manifest = self._load_verified_manifest(master_password)
            entry = manifest["entries"].pop(safe_name, None)
            if entry is None:
                raise ValidationError(f"Vault entry '{safe_name}' not found")
            blob_path = self.blobs_dir / str(entry["blob_name"])
            if blob_path.is_file():
                blob_size = blob_path.stat().st_size
                with blob_path.open("r+b") as fh:
                    fh.write(b"\x00" * blob_size)
                    fh.flush()
                blob_path.unlink(missing_ok=True)
            self._write_manifest(manifest, master_password)

    def rotate_vault_key(self, new_key_id: str, master_password: str) -> str:
        """Rotate the active vault AES-256 key and re-encrypt all stored vault blobs."""
        with self._lock:
            manifest = self._load_verified_manifest(master_password)
            old_key_id = str(manifest["active_key_id"])
            ks = KeyStore(self.keystore_path)
            ks.rotate_symmetric_key(old_key_id, new_key_id, master_password)
            new_key = ks.get_key_secret(new_key_id, master_password)
            try:
                for safe_name, entry in list(manifest["entries"].items()):
                    entry_key_id = str(entry["key_id"])
                    old_key = ks.get_key_secret(
                        entry_key_id,
                        master_password,
                        allow_retired_for_decryption=True,
                    )
                    try:
                        old_blob = self.blobs_dir / str(entry["blob_name"])
                        fd_tmp, tmp_plain_str = tempfile.mkstemp(dir=str(self.vault_dir))
                        os.close(fd_tmp)
                        tmp_plain = Path(tmp_plain_str)
                        new_blob_name = f"{secrets.token_hex(12)}.vault"
                        new_blob = self.blobs_dir / new_blob_name
                        try:
                            decrypt_file(
                                bytes(old_key),
                                old_blob,
                                tmp_plain,
                                expected_aad=f"vault:{safe_name}:{entry_key_id}".encode("utf-8"),
                            )
                            encrypt_file(
                                bytes(new_key),
                                tmp_plain,
                                new_blob,
                                aad=f"vault:{safe_name}:{new_key_id}".encode("utf-8"),
                            )
                            old_blob.unlink(missing_ok=True)
                            entry["blob_name"] = new_blob_name
                            entry["key_id"] = new_key_id
                        finally:
                            tmp_plain.unlink(missing_ok=True)
                    finally:
                        secure_zero(old_key)
                manifest["active_key_id"] = new_key_id
                self._write_manifest(manifest, master_password)
                return new_key_id
            finally:
                secure_zero(new_key)
