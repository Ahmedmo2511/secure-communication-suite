"""Generate high-resolution (300 DPI) architecture, UML, sequence, and benchmark figures.

All plots in ``fig6_benchmark_charts.png`` are driven strictly from the real
measured timings stored in ``docs/benchmark_results.json``.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

ROOT = Path(__file__).resolve().parent.parent
DIAG_DIR = ROOT / "docs" / "diagrams"
BENCH_PATH = ROOT / "docs" / "benchmark_results.json"

NAVY = "#1B365D"
BLUE = "#2B5B84"
TEAL = "#1F7A8C"
SLATE = "#4A5568"
LIGHT_BG = "#F7FAFC"
ACCENT_RED = "#B83227"
ACCENT_GREEN = "#237A4B"
ACCENT_AMBER = "#B7791F"


def _draw_box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    *,
    facecolor: str = "#EDF2F7",
    edgecolor: str = NAVY,
    title_color: str = NAVY,
    fontsize: float = 9.5,
    sub_fontsize: float = 8.0,
    lw: float = 1.6,
    linestyle: str = "-",
) -> None:
    box = FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=lw,
        linestyle=linestyle,
    )
    ax.add_patch(box)
    if subtitle:
        ax.text(
            x + w / 2,
            y + h * 0.67,
            title,
            ha="center",
            va="center",
            fontsize=fontsize,
            fontweight="bold",
            color=title_color,
        )
        ax.text(
            x + w / 2,
            y + h * 0.30,
            subtitle,
            ha="center",
            va="center",
            fontsize=sub_fontsize,
            color="#2D3748",
        )
    else:
        ax.text(
            x + w / 2,
            y + h / 2,
            title,
            ha="center",
            va="center",
            fontsize=fontsize,
            fontweight="bold",
            color=title_color,
        )


def _arrow(
    ax: plt.Axes,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    color: str = SLATE,
    label: str = "",
    lx_offset: float = 0.0,
    ly_offset: float = 0.018,
    lw: float = 1.4,
    style: str = "-|>",
    ls: str = "-",
) -> None:
    arr = FancyArrowPatch(
        (x1, y1),
        (x2, y2),
        arrowstyle=style,
        mutation_scale=13,
        linewidth=lw,
        linestyle=ls,
        color=color,
    )
    ax.add_patch(arr)
    if label:
        ax.text(
            (x1 + x2) / 2 + lx_offset,
            (y1 + y2) / 2 + ly_offset,
            label,
            ha="center",
            va="center",
            fontsize=7.8,
            color=color,
            bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.9},
        )


def build_fig1_architecture() -> None:
    """4-layer architecture and module dependency diagram."""
    fig, ax = plt.subplots(figsize=(11, 6.8), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.96,
        "Secure Communication Suite — 4-Layer Architecture & Module Integration",
        ha="center",
        va="center",
        fontsize=13,
        fontweight="bold",
        color=NAVY,
    )

    # Layer 4: CLI & Demos
    _draw_box(
        ax,
        0.04,
        0.80,
        0.68,
        0.10,
        "Layer 4: Interface & Tooling  (cli.py, __main__.py, demo_walkthrough.py, benchmark.py)",
        "Unified CLI subcommands: cipher | pkey | hash | keystore | auth | vault | server | chat | transfer",
        facecolor="#EBF8FF",
        edgecolor=BLUE,
    )

    # Layer 3: Internet Services & Vault
    _draw_box(
        ax,
        0.04,
        0.59,
        0.33,
        0.13,
        "Module 6a: SecureChannel & TCP Services\n(internet_services.py)",
        "ECDHE-P256 + RSA-3072-PSS Handshake\nHKDF-SHA256 | Anti-Replay Chat & File Tx",
        facecolor="#E6FFFA",
        edgecolor=TEAL,
    )
    _draw_box(
        ax,
        0.39,
        0.59,
        0.33,
        0.13,
        "Module 6b: EncryptedFileVault (At-Rest)\n(internet_services.py)",
        "Streaming AES-256-GCM Blobs\nHMAC-SHA256 Manifest + Vault Key Rotation",
        facecolor="#E6FFFA",
        edgecolor=TEAL,
    )

    # Layer 2: Key Management & Auth
    _draw_box(
        ax,
        0.04,
        0.36,
        0.33,
        0.14,
        "Module 4: Key Management\n(key_management.py)",
        "scrypt Encrypted KeyStore (AAD-bound)\nRSA Key Wrapping, PKI Registry, Rotation, Zeroing",
        facecolor="#FEFCBF",
        edgecolor=ACCENT_AMBER,
    )
    _draw_box(
        ax,
        0.39,
        0.36,
        0.33,
        0.14,
        "Module 5: Authentication\n(authentication.py)",
        "Salted scrypt UserDatabase (No Plaintext)\nExponential Lockout + RSA-PSS Challenge-Resp.",
        facecolor="#FEFCBF",
        edgecolor=ACCENT_AMBER,
    )

    # Layer 1: Primitives
    _draw_box(
        ax,
        0.04,
        0.10,
        0.21,
        0.16,
        "Module 1: Block Cipher\n(block_cipher.py)",
        "AES-256-GCM / EAX\nFresh CSPRNG Nonce\nEncryption/DecryptionWorker",
        facecolor="#EDF2F7",
        edgecolor=NAVY,
    )
    _draw_box(
        ax,
        0.275,
        0.10,
        0.21,
        0.16,
        "Module 2: Public Key\n(public_key.py)",
        "RSA-3072 (e=65537)\nOAEP-SHA256 & PSS-SHA256\nEphemeral ECDH P-256",
        facecolor="#EDF2F7",
        edgecolor=NAVY,
    )
    _draw_box(
        ax,
        0.51,
        0.10,
        0.21,
        0.16,
        "Module 3: Hashing\n(hashing.py)",
        "SHA-256 & HMAC-SHA256\nStreaming File Hashing\nhmac.compare_digest()",
        facecolor="#EDF2F7",
        edgecolor=NAVY,
    )

    # Isolated Educational Box
    _draw_box(
        ax,
        0.76,
        0.10,
        0.21,
        0.80,
        "ISOLATED EDUCATIONAL\n(aes_educational.py)\n\n"
        "Pure-Python AES-128\n(FIPS-197)\n\n"
        "- GF(2^8) Algebraic S-Box\n"
        "- KeyExpansion (11 RKs)\n"
        "- SubBytes / ShiftRows\n"
        "- MixColumns / AddRK\n\n"
        "NEVER IMPORTED BY\nPRODUCTION MODULES\n(Timing Side-Channel Risk)",
        facecolor="#FFF5F5",
        edgecolor=ACCENT_RED,
        title_color=ACCENT_RED,
        fontsize=8.7,
        lw=1.8,
        linestyle="--",
    )

    # Arrows between layers
    _arrow(ax, 0.20, 0.80, 0.20, 0.72, color=BLUE)
    _arrow(ax, 0.55, 0.80, 0.55, 0.72, color=BLUE)
    _arrow(ax, 0.20, 0.59, 0.20, 0.50, color=TEAL)
    _arrow(ax, 0.27, 0.59, 0.52, 0.50, color=TEAL)
    _arrow(ax, 0.55, 0.59, 0.25, 0.50, color=TEAL)
    _arrow(ax, 0.145, 0.36, 0.145, 0.26, color=NAVY)
    _arrow(ax, 0.21, 0.36, 0.37, 0.26, color=NAVY)
    _arrow(ax, 0.55, 0.36, 0.39, 0.26, color=NAVY)
    _arrow(ax, 0.61, 0.36, 0.61, 0.26, color=NAVY)
    _arrow(ax, 0.72, 0.85, 0.76, 0.85, color=ACCENT_RED, ls="--", label="CLI trace", ly_offset=0.032)

    ax.text(
        0.5,
        0.03,
        "Shared Safe Exception Hierarchy (exceptions.py): CryptoSuiteError, DecryptionError, ReplayOrReorderError, KeySubstitutionError, AccountLockedError",
        ha="center",
        va="center",
        fontsize=8.2,
        style="italic",
        color=SLATE,
    )

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig1_architecture.png", dpi=300)
    plt.close(fig)


def build_fig2_uml_classes() -> None:
    """UML Class Overview Diagram across all 6 core modules."""
    fig, ax = plt.subplots(figsize=(11.5, 7.2), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.965,
        "UML Package & Key Class Structure — Secure Communication Suite",
        ha="center",
        va="center",
        fontsize=13,
        fontweight="bold",
        color=NAVY,
    )

    classes = [
        (
            0.03,
            0.66,
            0.29,
            0.25,
            "block_cipher.py",
            "EncryptedPacket / EncryptionWorker /\nDecryptionWorker (threading.Thread)\n"
            "+ generate_aes_key(32)\n"
            "+ encrypt_message(key, pt, aad)\n"
            "+ decrypt_message(key, nonce, ct, tag, aad)\n"
            "+ encrypt_file / decrypt_file (64KB stream)",
            "#EDF2F7",
        ),
        (
            0.355,
            0.66,
            0.29,
            0.25,
            "public_key.py",
            "RSAKeyPair (modulus >= 3072, e=65537)\n"
            "+ generate_rsa_keypair(bits=3072)\n"
            "+ rsa_oaep_encrypt / rsa_oaep_decrypt\n"
            "+ rsa_pss_sign / rsa_pss_verify\n"
            "+ generate_ephemeral_ecdh_keypair (P-256)\n"
            "+ derive_ecdh_shared_secret()",
            "#EDF2F7",
        ),
        (
            0.68,
            0.66,
            0.29,
            0.25,
            "hashing.py",
            "SHA-256 & HMAC-SHA256 Engine\n"
            "+ sha256_digest / sha256_file\n"
            "+ verify_sha256 / verify_file_sha256\n"
            "+ hmac_sha256 / hmac_sha256_file\n"
            "+ verify_hmac_sha256()\n"
            "  [uses hmac.compare_digest()]",
            "#EDF2F7",
        ),
        (
            0.03,
            0.35,
            0.45,
            0.25,
            "key_management.py",
            "KeyStore | PublicKeyRegistry | WrappedSessionKey\n"
            "+ derive_key_scrypt(pw, salt, N=16384, r=8, p=1)\n"
            "+ create_symmetric_key / create_rsa_keypair\n"
            "+ rotate_symmetric_key / rotate_rsa_key / revoke_key\n"
            "+ wrap_session_key / unwrap_session_key\n"
            "+ register_public_key (anti-substitution) & secure_zero()",
            "#FEFCBF",
        ),
        (
            0.52,
            0.35,
            0.45,
            0.25,
            "authentication.py",
            "UserDatabase | AuthenticationManager | AuthChallenge\n"
            "+ register_user(username, password, rsa_pub_pem)\n"
            "+ authenticate_password() [salted scrypt + dummy check]\n"
            "+ exponential backoff & 5-failure AccountLockedError\n"
            "+ issue_challenge(user, channel_binding=session_id)\n"
            "+ sign_challenge() / verify_challenge_response()",
            "#FEFCBF",
        ),
        (
            0.03,
            0.05,
            0.94,
            0.24,
            "internet_services.py",
            "SecureChannel | SecureChatServer | SecureChatClient | EncryptedFileVault\n"
            "• SecureChannel: client_handshake() / server_handshake(), send_record() / recv_record() [monotonic seq_no + AAD]\n"
            "• SecureChatServer / Client: concurrent TCP accept loop, challenge-response auth, chat, chunked SHA-256 file tx\n"
            "• EncryptedFileVault: scrypt KeyStore + AES-256-GCM file blobs + HMAC-SHA256 manifest + rotate_vault_key()",
            "#E6FFFA",
        ),
    ]

    for x, y, w, h, hdr, body, bg in classes:
        _draw_box(ax, x, y, w, h, "", facecolor=bg, edgecolor=NAVY, lw=1.5)
        hdr_h = 0.045
        _draw_box(
            ax,
            x,
            y + h - hdr_h,
            w,
            hdr_h,
            hdr,
            facecolor=NAVY,
            edgecolor=NAVY,
            title_color="white",
            fontsize=9.5,
        )
        ax.text(
            x + 0.014,
            y + (h - hdr_h) * 0.5,
            body,
            ha="left",
            va="center",
            fontsize=7.9,
            family="monospace",
            color="#1A202C",
            linespacing=1.32,
        )

    _arrow(ax, 0.25, 0.60, 0.17, 0.66, color=SLATE)
    _arrow(ax, 0.35, 0.60, 0.48, 0.66, color=SLATE)
    _arrow(ax, 0.75, 0.60, 0.80, 0.66, color=SLATE)
    _arrow(ax, 0.65, 0.60, 0.54, 0.66, color=SLATE)
    _arrow(ax, 0.25, 0.29, 0.25, 0.35, color=TEAL, label="uses KeyStore & Registry")
    _arrow(ax, 0.74, 0.29, 0.74, 0.35, color=TEAL, label="uses AuthManager")

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig2_uml_classes.png", dpi=300)
    plt.close(fig)


def build_fig3_worker_pipeline() -> None:
    """Comparison of course skeleton bug vs. fixed thread-safe EncryptionWorker / DecryptionWorker."""
    fig, ax = plt.subplots(figsize=(11, 5.8), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.955,
        "Block Cipher Worker Redesign: Course Skeleton Bug Fix (AES-256-GCM / EAX)",
        ha="center",
        va="center",
        fontsize=12.5,
        fontweight="bold",
        color=NAVY,
    )

    # Top half: Buggy Skeleton
    _draw_box(
        ax,
        0.03,
        0.53,
        0.94,
        0.37,
        "",
        facecolor="#FFF5F5",
        edgecolor=ACCENT_RED,
        lw=1.6,
        linestyle="--",
    )
    ax.text(
        0.05,
        0.865,
        "A. Original Course Skeleton (VULNERABLE / BROKEN)",
        ha="left",
        va="center",
        fontsize=10.5,
        fontweight="bold",
        color=ACCENT_RED,
    )
    _draw_box(ax, 0.05, 0.60, 0.20, 0.18, "plaintext_queue", "msg 1, msg 2, ...", facecolor="white", edgecolor=SLATE)
    _draw_box(
        ax,
        0.32,
        0.58,
        0.32,
        0.22,
        "Single self.cipher in __init__\nAES.new(16B key, MODE_EAX)",
        "BUG 1: Reuses 1 cipher object across calls!\nBUG 2: Raises TypeError/corrupts nonce on msg #2\nBUG 3: Never outputs nonce for decryption!",
        facecolor="#FED7D7",
        edgecolor=ACCENT_RED,
        title_color=ACCENT_RED,
        fontsize=8.8,
        sub_fontsize=7.6,
    )
    _draw_box(
        ax,
        0.72,
        0.60,
        0.22,
        0.18,
        "ciphertext_queue",
        "(ciphertext, tag)\n[MISSING NONCE -> UNDECRYPTABLE]",
        facecolor="white",
        edgecolor=ACCENT_RED,
    )
    _arrow(ax, 0.25, 0.69, 0.32, 0.69, color=ACCENT_RED, label="get()")
    _arrow(ax, 0.64, 0.69, 0.72, 0.69, color=ACCENT_RED, label="put()")

    # Bottom half: Fixed Pipeline
    _draw_box(
        ax,
        0.03,
        0.06,
        0.94,
        0.41,
        "",
        facecolor="#F0FFF4",
        edgecolor=ACCENT_GREEN,
        lw=1.6,
    )
    ax.text(
        0.05,
        0.435,
        "B. Redesigned Thread-Safe Suite Pipeline (AES-256-GCM Default & EAX Compatible)",
        ha="left",
        va="center",
        fontsize=10.5,
        fontweight="bold",
        color=ACCENT_GREEN,
    )
    _draw_box(ax, 0.05, 0.14, 0.16, 0.20, "plaintext_queue", "bytes + None sentinel\n(thread-safe Queue)", facecolor="white", edgecolor=NAVY)
    _draw_box(
        ax,
        0.26,
        0.11,
        0.24,
        0.26,
        "EncryptionWorker\n(32B Key + threading.Lock)",
        "Per message inside run():\n1. nonce = get_random_bytes(12)\n2. c = AES.new(key, GCM, nonce)\n3. c.update(aad)\n4. ct, tag = c.encrypt_and_digest()",
        facecolor="#C6F6D5",
        edgecolor=ACCENT_GREEN,
        title_color=ACCENT_GREEN,
        fontsize=8.8,
        sub_fontsize=7.5,
    )
    _draw_box(
        ax,
        0.55,
        0.14,
        0.16,
        0.20,
        "ciphertext_queue",
        "EncryptedPacket\n(nonce, ciphertext, tag)",
        facecolor="white",
        edgecolor=NAVY,
        fontsize=8.8,
        sub_fontsize=7.6,
    )
    _draw_box(
        ax,
        0.76,
        0.11,
        0.19,
        0.26,
        "DecryptionWorker\n-> plaintext_queue",
        "Fresh cipher per packet:\ndecrypt_and_verify(ct, tag)\nTamper -> WorkerResult(ok=False)",
        facecolor="#BEE3F8",
        edgecolor=BLUE,
        title_color=NAVY,
        fontsize=8.6,
        sub_fontsize=7.5,
    )
    _arrow(ax, 0.21, 0.24, 0.26, 0.24, color=ACCENT_GREEN)
    _arrow(ax, 0.50, 0.24, 0.55, 0.24, color=ACCENT_GREEN)
    _arrow(ax, 0.71, 0.24, 0.76, 0.24, color=BLUE)

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig3_worker_pipeline.png", dpi=300)
    plt.close(fig)


def build_fig4_handshake_sequence() -> None:
    """UML Sequence Diagram for SecureChannel ECDHE-RSA Handshake & Record Layer."""
    fig, ax = plt.subplots(figsize=(10.5, 6.8), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.96,
        "SecureChannel Protocol Sequence: ECDHE-RSA Handshake & Anti-Replay Record Layer",
        ha="center",
        va="center",
        fontsize=12.5,
        fontweight="bold",
        color=NAVY,
    )

    x_client, x_net, x_server = 0.18, 0.50, 0.82
    for x, title, sub in [
        (x_client, "SecureChatClient", "Trusted Server RSA Pub / Registry"),
        (x_net, "TCP Socket / Wire", "(Dolev-Yao Untrusted Channel)"),
        (x_server, "SecureChatServer", "RSA-3072 Identity Keypair"),
    ]:
        _draw_box(ax, x - 0.13, 0.85, 0.26, 0.08, title, sub, facecolor="#EBF8FF", edgecolor=NAVY, fontsize=9.2, sub_fontsize=7.4)
        ax.plot([x, x], [0.06, 0.85], linestyle="--", color="#A0AEC0", linewidth=1.2)

    steps = [
        (0.79, x_client, x_server, "1. ClientHello (version='SCS/1.0', client_random[32B], client_ecdh_pub P-256)", BLUE),
        (0.70, x_server, x_client, "2. ServerHello (server_id, server_random[32B], server_ecdh_pub, RSA-PSS sig)", TEAL),
    ]
    for y, x1, x2, lbl, col in steps:
        _arrow(ax, x1, y, x2, y, color=col, label=lbl, ly_offset=0.025, lw=1.7)

    _draw_box(
        ax,
        0.04,
        0.56,
        0.28,
        0.085,
        "Client Verification & KDF",
        "Verify server RSA fingerprint + PSS sig\nZ = ECDH(c_priv, s_pub) -> HKDF-SHA256",
        facecolor="#FEFCBF",
        edgecolor=ACCENT_AMBER,
        fontsize=8.3,
        sub_fontsize=7.3,
    )
    _draw_box(
        ax,
        0.68,
        0.56,
        0.28,
        0.085,
        "Server KDF Derivation",
        "Z = ECDH(s_priv, c_pub)\nHKDF -> (c_key, s_key, session_id, fin_key)",
        facecolor="#FEFCBF",
        edgecolor=ACCENT_AMBER,
        fontsize=8.3,
        sub_fontsize=7.3,
    )

    _arrow(ax, x_client, 0.49, x_server, 0.49, color=ACCENT_GREEN, label="3. Encrypted Record [seq=0]: Client Finished (HMAC-SHA256 transcript)", ly_offset=0.024, lw=1.6)
    _arrow(ax, x_server, 0.40, x_client, 0.40, color=ACCENT_GREEN, label="4. Encrypted Record [seq=0]: Server Finished (HMAC-SHA256 transcript)", ly_offset=0.024, lw=1.6)

    _draw_box(
        ax,
        0.24,
        0.27,
        0.52,
        0.075,
        "Phase Transition -> Mutual Challenge-Response Authentication (see Fig. 5)",
        "Bound to session_id[16B]; zero passwords transmitted",
        facecolor="#E6FFFA",
        edgecolor=TEAL,
        fontsize=8.6,
        sub_fontsize=7.6,
    )

    _arrow(ax, x_client, 0.19, x_server, 0.19, color=NAVY, label="5. App Record [seq=1,2,...]: seq || type || 12B nonce || 16B tag || AES-GCM(payload)", ly_offset=0.025, lw=1.7)
    _draw_box(
        ax,
        0.16,
        0.07,
        0.68,
        0.07,
        "Receiver Strict Monotonic Check: if wire_seq != expected_recv_seq -> raise ReplayOrReorderError",
        "AAD = 'SCS-REC-v1' || session_id || seq || record_type (any bit flip -> DecryptionError)",
        facecolor="#FFF5F5",
        edgecolor=ACCENT_RED,
        title_color=ACCENT_RED,
        fontsize=8.4,
        sub_fontsize=7.5,
    )

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig4_handshake_sequence.png", dpi=300)
    plt.close(fig)


def build_fig5_auth_sequence() -> None:
    """UML Sequence Diagram for Registration and Zero-Password Challenge-Response Login."""
    fig, ax = plt.subplots(figsize=(10.5, 6.4), dpi=300)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(
        0.5,
        0.955,
        "Authentication Flows: Salted scrypt Registration & Zero-Password Challenge-Response",
        ha="center",
        va="center",
        fontsize=12.2,
        fontweight="bold",
        color=NAVY,
    )

    x_cl, x_srv, x_db = 0.17, 0.50, 0.83
    for x, title in [
        (x_cl, "Client + KeyStore\n(Local RSA-3072 PrivKey)"),
        (x_srv, "AuthenticationManager\n(over SecureChannel)"),
        (x_db, "UserDatabase + Registry\n(scrypt + Pinned PubKeys)"),
    ]:
        _draw_box(ax, x - 0.13, 0.83, 0.26, 0.085, title, facecolor="#EBF8FF", edgecolor=NAVY, fontsize=8.8)
        ax.plot([x, x], [0.06, 0.83], linestyle="--", color="#A0AEC0", linewidth=1.2)

    # Registration section
    _draw_box(ax, 0.04, 0.695, 0.92, 0.085, "", facecolor="#F7FAFC", edgecolor="#CBD5E0", lw=1.0)
    ax.text(0.055, 0.758, "Phase A — Registration (Offline / Provisioning)", fontsize=9.0, fontweight="bold", color=TEAL, ha="left")
    _arrow(ax, x_cl, 0.72, x_db, 0.72, color=TEAL, label="register_user(user, pw, rsa_pub_pem) -> 16B salt + scrypt(N=16384) + pin fingerprint", ly_offset=0.017)

    # Challenge-Response login section
    ax.text(0.055, 0.645, "Phase B — Network Challenge-Response Login (Zero Password Over Network)", fontsize=9.0, fontweight="bold", color=NAVY, ha="left")
    _arrow(ax, x_cl, 0.59, x_srv, 0.59, color=BLUE, label="1. AUTH_REQUEST {username}", ly_offset=0.022)
    _arrow(ax, x_srv, 0.515, x_db, 0.515, color=SLATE, label="2. Lookup user & verify not locked", ly_offset=0.022)
    _arrow(ax, x_srv, 0.44, x_cl, 0.44, color=BLUE, label="3. AUTH_CHALLENGE {challenge_id, server_nonce[32B], expires_at}", ly_offset=0.022)

    _draw_box(
        ax,
        0.04,
        0.29,
        0.28,
        0.115,
        "",
        facecolor="#C6F6D5",
        edgecolor=ACCENT_GREEN,
    )
    ax.text(0.18, 0.382, "Client Signs Transcript", ha="center", va="center", fontsize=8.6, fontweight="bold", color=ACCENT_GREEN)
    ax.text(
        0.18,
        0.33,
        "transcript = 'SCS-CR-AUTH-v1|' || cid ||\nuser || nonce || ts || channel.session_id\nsig = RSA-PSS-SHA256(priv_pem)",
        ha="center",
        va="center",
        fontsize=7.2,
        color="#1A202C",
    )
    _arrow(ax, x_cl, 0.25, x_srv, 0.25, color=ACCENT_GREEN, label="4. AUTH_RESPONSE {signature_b64}", ly_offset=0.022)
    _arrow(ax, x_srv, 0.17, x_db, 0.17, color=NAVY, label="5. Pop challenge (1-time), verify PSS sig + binding; reset or increment fail count", ly_offset=0.022)
    _arrow(ax, x_srv, 0.095, x_cl, 0.095, color=ACCENT_GREEN, label="6. AUTH_OK {username, fingerprint}  [or AccountLockedError after 5 failures]", ly_offset=0.022)

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig5_auth_sequence.png", dpi=300)
    plt.close(fig)


def build_fig6_benchmark_charts() -> None:
    """Plot real throughput and latency benchmarks from docs/benchmark_results.json."""
    data = json.loads(BENCH_PATH.read_text(encoding="utf-8"))
    aes_rows = data["aes_gcm_throughput"]
    asym = data["asymmetric_and_kdf"]
    net = data["network_channel"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.8), dpi=300)

    # Panel A: Throughput MB/s
    labels = [row["label"] for row in aes_rows]
    enc_mb = [row["encrypt_mb_s"] for row in aes_rows]
    dec_mb = [row["decrypt_mb_s"] for row in aes_rows]
    x_idx = list(range(len(labels)))
    width = 0.36

    b1 = ax1.bar([i - width / 2 for i in x_idx], enc_mb, width, label="Encrypt (AES-256-GCM)", color=NAVY)
    b2 = ax1.bar([i + width / 2 for i in x_idx], dec_mb, width, label="Decrypt & Verify", color=TEAL)
    ax1.set_title("A. AES-256-GCM Throughput vs. Payload Size", fontsize=11, fontweight="bold", color=NAVY)
    ax1.set_xticks(x_idx)
    ax1.set_xticklabels(labels, fontsize=8.8)
    ax1.set_ylabel("Throughput (MB/s)", fontsize=9.5)
    ax1.grid(axis="y", linestyle=":", alpha=0.6)
    ax1.legend(fontsize=8.3, loc="upper left")
    ax1.set_ylim(0, max(dec_mb) * 1.18)
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            h + max(dec_mb) * 0.015,
            f"{h:.0f}" if h >= 10 else f"{h:.1f}",
            ha="center",
            va="bottom",
            fontsize=7.2,
            color="#2D3748",
        )

    # Panel B: Operation latencies (ms)
    ops = [
        "RSA-3072\nOAEP Enc",
        "RSA-3072\nPSS Verify",
        "RSA-3072\nOAEP Dec",
        "RSA-3072\nPSS Sign",
        "ECDHE-RSA\nHandshake",
        "scrypt\n(N=16384)",
        "Handshake+\nChallenge Auth",
        "1 MB TCP\nFile Tx",
    ]
    vals = [
        asym["rsa3072_oaep_encrypt_ms_mean"],
        asym["rsa3072_pss_verify_ms_mean"],
        asym["rsa3072_oaep_decrypt_ms_mean"],
        asym["rsa3072_pss_sign_ms_mean"],
        net["ecdhe_rsa_handshake_ms_mean"],
        asym["scrypt_16384_ms_mean"],
        net["full_handshake_plus_challenge_auth_ms"],
        net["tcp_1mb_file_transfer_ms"],
    ]
    y_pos = list(range(len(ops)))
    colors = [BLUE, BLUE, AMBER := ACCENT_AMBER, AMBER, TEAL, ACCENT_RED, NAVY, ACCENT_GREEN]
    bars = ax2.barh(y_pos, vals, color=colors, height=0.62)
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(ops, fontsize=8.3)
    ax2.invert_yaxis()
    ax2.set_xlabel("Mean Wall-Clock Latency (ms)", fontsize=9.5)
    ax2.set_title("B. Asymmetric, KDF & Channel Latencies", fontsize=11, fontweight="bold", color=NAVY)
    ax2.grid(axis="x", linestyle=":", alpha=0.6)
    ax2.set_xlim(0, max(vals) * 1.24)
    for bar, val in zip(bars, vals):
        ax2.text(
            val + max(vals) * 0.02,
            bar.get_y() + bar.get_height() / 2,
            f"{val:.2f} ms",
            va="center",
            ha="left",
            fontsize=8.0,
            color="#1A202C",
        )

    plt.tight_layout()
    fig.savefig(DIAG_DIR / "fig6_benchmark_charts.png", dpi=300)
    plt.close(fig)


def main() -> None:
    DIAG_DIR.mkdir(parents=True, exist_ok=True)
    build_fig1_architecture()
    build_fig2_uml_classes()
    build_fig3_worker_pipeline()
    build_fig4_handshake_sequence()
    build_fig5_auth_sequence()
    build_fig6_benchmark_charts()
    print("Generated 6 figures in", DIAG_DIR)


if __name__ == "__main__":
    main()
