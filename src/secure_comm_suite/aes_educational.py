"""Educational From-Scratch AES-128 Implementation (FIPS 197).

===========================================================================
WARNING — EDUCATIONAL IMPLEMENTATION ONLY — DO NOT USE IN PRODUCTION!
This module implements raw single-block AES-128 in pure Python using table
lookups and byte loops for pedagogical analysis in the CSE461 report. It is
vulnerable to cache-timing side-channel attacks, lacks hardware AES-NI
acceleration, and provides no padding or authenticated mode of operation.
All production encryption MUST use ``secure_comm_suite.block_cipher``.
===========================================================================

Implements every core transformation defined in NIST FIPS 197 for AES-128
(``Nb = 4``, ``Nk = 4``, ``Nr = 10``):
- Finite field arithmetic in ``GF(2^8)`` modulo ``x^8 + x^4 + x^3 + x + 1`` (``0x11B``)
- Algebraic generation of the S-Box and Inverse S-Box
- ``KeyExpansion`` (44 32-bit words = 11 round keys)
- ``SubBytes`` / ``InvSubBytes``
- ``ShiftRows`` / ``InvShiftRows``
- ``MixColumns`` / ``InvMixColumns``
- ``AddRoundKey``
"""

from __future__ import annotations

from dataclasses import dataclass

from secure_comm_suite.exceptions import ValidationError

IS_EDUCATIONAL_ONLY: bool = True

_AES_IRREDUCIBLE: int = 0x11B
_NB: int = 4
_NK: int = 4
_NR: int = 10

_RCON: tuple[int, ...] = (
    0x00,
    0x01,
    0x02,
    0x04,
    0x08,
    0x10,
    0x20,
    0x40,
    0x80,
    0x1B,
    0x36,
)


def _rotl8(value: int, shift: int) -> int:
    """Circular 8-bit left rotation."""
    return ((value << shift) | (value >> (8 - shift))) & 0xFF


def gf_mul(a: int, b: int) -> int:
    """Multiply two bytes in Rijndael's finite field GF(2^8).

    Uses Russian peasant multiplication modulo ``x^8 + x^4 + x^3 + x + 1``.
    """
    product = 0
    x = a & 0xFF
    y = b & 0xFF
    for _ in range(8):
        if y & 1:
            product ^= x
        high_bit = x & 0x80
        x = (x << 1) & 0xFF
        if high_bit:
            x ^= _AES_IRREDUCIBLE & 0xFF
        y >>= 1
    return product


def gf_inv(a: int) -> int:
    """Compute the multiplicative inverse of ``a`` in GF(2^8) (0 maps to 0).

    By Lagrange's theorem on the multiplicative group of order 255,
    ``a^-1 = a^254`` in GF(2^8).
    """
    if a == 0:
        return 0
    acc = 1
    base = a & 0xFF
    exp = 254
    while exp > 0:
        if exp & 1:
            acc = gf_mul(acc, base)
        base = gf_mul(base, base)
        exp >>= 1
    return acc


def _compute_sbox_tables() -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Derive the FIPS 197 AES S-Box and Inverse S-Box algebraically."""
    sbox = [0] * 256
    inv_sbox = [0] * 256
    for byte_val in range(256):
        inv = gf_inv(byte_val)
        transformed = (
            inv
            ^ _rotl8(inv, 1)
            ^ _rotl8(inv, 2)
            ^ _rotl8(inv, 3)
            ^ _rotl8(inv, 4)
            ^ 0x63
        )
        sbox[byte_val] = transformed
        inv_sbox[transformed] = byte_val
    return tuple(sbox), tuple(inv_sbox)


SBOX, INV_SBOX = _compute_sbox_tables()


def _bytes_to_state(block: bytes) -> list[list[int]]:
    """Convert 16 bytes into a 4x4 column-major state matrix ``state[row][col]``."""
    return [[block[row + 4 * col] for col in range(4)] for row in range(4)]


def _state_to_bytes(state: list[list[int]]) -> bytes:
    """Convert a 4x4 column-major state matrix back into 16 bytes."""
    return bytes(state[row][col] for col in range(4) for row in range(4))


def _sub_word(word: int) -> int:
    """Apply the AES S-Box to each of the 4 bytes of a 32-bit word."""
    return (
        (SBOX[(word >> 24) & 0xFF] << 24)
        | (SBOX[(word >> 16) & 0xFF] << 16)
        | (SBOX[(word >> 8) & 0xFF] << 8)
        | SBOX[word & 0xFF]
    )


def _rot_word(word: int) -> int:
    """Cyclically shift a 32-bit word left by one byte."""
    return ((word << 8) & 0xFFFFFFFF) | ((word >> 24) & 0xFF)


def key_expansion(key: bytes) -> list[bytes]:
    """Expand a 16-byte AES-128 key into 11 16-byte round keys (44 words).

    Implements FIPS 197 Section 5.2 ``KeyExpansion``.
    """
    if not isinstance(key, (bytes, bytearray)) or len(key) != 16:
        raise ValidationError("Educational AES-128 requires an exact 16-byte key")
    key_b = bytes(key)

    words: list[int] = [0] * (_NB * (_NR + 1))
    for i in range(_NK):
        words[i] = int.from_bytes(key_b[4 * i : 4 * (i + 1)], "big")

    for i in range(_NK, _NB * (_NR + 1)):
        temp = words[i - 1]
        if i % _NK == 0:
            temp = _sub_word(_rot_word(temp)) ^ (_RCON[i // _NK] << 24)
        words[i] = words[i - _NK] ^ temp

    round_keys: list[bytes] = []
    for rnd in range(_NR + 1):
        rk_bytes = b"".join(words[4 * rnd + j].to_bytes(4, "big") for j in range(4))
        round_keys.append(rk_bytes)
    return round_keys


def sub_bytes(state: list[list[int]]) -> list[list[int]]:
    """Apply the nonlinear S-Box substitution to every byte in the state."""
    return [[SBOX[state[r][c]] for c in range(4)] for r in range(4)]


def inv_sub_bytes(state: list[list[int]]) -> list[list[int]]:
    """Apply the inverse S-Box substitution to every byte in the state."""
    return [[INV_SBOX[state[r][c]] for c in range(4)] for r in range(4)]


def shift_rows(state: list[list[int]]) -> list[list[int]]:
    """Cyclically left-shift row ``r`` by ``r`` bytes."""
    return [state[r][r:] + state[r][:r] for r in range(4)]


def inv_shift_rows(state: list[list[int]]) -> list[list[int]]:
    """Cyclically right-shift row ``r`` by ``r`` bytes."""
    return [state[r][-r:] + state[r][:-r] if r > 0 else list(state[0]) for r in range(4)]


def mix_columns(state: list[list[int]]) -> list[list[int]]:
    """Multiply each column modulo ``x^4 + 1`` by ``{03}x^3 + {01}x^2 + {01}x + {02}``."""
    out = [[0] * 4 for _ in range(4)]
    for c in range(4):
        s0, s1, s2, s3 = state[0][c], state[1][c], state[2][c], state[3][c]
        out[0][c] = gf_mul(0x02, s0) ^ gf_mul(0x03, s1) ^ s2 ^ s3
        out[1][c] = s0 ^ gf_mul(0x02, s1) ^ gf_mul(0x03, s2) ^ s3
        out[2][c] = s0 ^ s1 ^ gf_mul(0x02, s2) ^ gf_mul(0x03, s3)
        out[3][c] = gf_mul(0x03, s0) ^ s1 ^ s2 ^ gf_mul(0x02, s3)
    return out


def inv_mix_columns(state: list[list[int]]) -> list[list[int]]:
    """Apply the inverse MixColumns transformation over GF(2^8)."""
    out = [[0] * 4 for _ in range(4)]
    for c in range(4):
        s0, s1, s2, s3 = state[0][c], state[1][c], state[2][c], state[3][c]
        out[0][c] = gf_mul(0x0E, s0) ^ gf_mul(0x0B, s1) ^ gf_mul(0x0D, s2) ^ gf_mul(0x09, s3)
        out[1][c] = gf_mul(0x09, s0) ^ gf_mul(0x0E, s1) ^ gf_mul(0x0B, s2) ^ gf_mul(0x0D, s3)
        out[2][c] = gf_mul(0x0D, s0) ^ gf_mul(0x09, s1) ^ gf_mul(0x0E, s2) ^ gf_mul(0x0B, s3)
        out[3][c] = gf_mul(0x0B, s0) ^ gf_mul(0x0D, s1) ^ gf_mul(0x09, s2) ^ gf_mul(0x0E, s3)
    return out


def add_round_key(state: list[list[int]], round_key: bytes) -> list[list[int]]:
    """XOR the 4x4 state matrix with a 16-byte round key."""
    rk_state = _bytes_to_state(round_key)
    return [[state[r][c] ^ rk_state[r][c] for c in range(4)] for r in range(4)]


@dataclass(frozen=True, slots=True)
class AESRoundTrace:
    """Round-by-round intermediate trace for educational inspection."""

    round_index: int
    stage: str
    state_hex: str


def aes128_encrypt_block_with_trace(
    key: bytes,
    block: bytes,
) -> tuple[bytes, list[AESRoundTrace]]:
    """Encrypt a single 16-byte block with AES-128 and capture round traces."""
    if not isinstance(block, (bytes, bytearray)) or len(block) != 16:
        raise ValidationError("Educational AES-128 block must be exactly 16 bytes")
    round_keys = key_expansion(key)
    state = _bytes_to_state(bytes(block))
    trace: list[AESRoundTrace] = [
        AESRoundTrace(0, "input", _state_to_bytes(state).hex()),
        AESRoundTrace(0, "k_sch", round_keys[0].hex()),
    ]

    state = add_round_key(state, round_keys[0])
    for rnd in range(1, _NR):
        trace.append(AESRoundTrace(rnd, "start", _state_to_bytes(state).hex()))
        state = sub_bytes(state)
        trace.append(AESRoundTrace(rnd, "s_box", _state_to_bytes(state).hex()))
        state = shift_rows(state)
        trace.append(AESRoundTrace(rnd, "s_row", _state_to_bytes(state).hex()))
        state = mix_columns(state)
        trace.append(AESRoundTrace(rnd, "m_col", _state_to_bytes(state).hex()))
        trace.append(AESRoundTrace(rnd, "k_sch", round_keys[rnd].hex()))
        state = add_round_key(state, round_keys[rnd])

    trace.append(AESRoundTrace(_NR, "start", _state_to_bytes(state).hex()))
    state = sub_bytes(state)
    state = shift_rows(state)
    state = add_round_key(state, round_keys[_NR])
    ciphertext = _state_to_bytes(state)
    trace.append(AESRoundTrace(_NR, "output", ciphertext.hex()))
    return ciphertext, trace


def aes128_encrypt_block(key: bytes, block: bytes) -> bytes:
    """Encrypt one 16-byte plaintext block with educational AES-128."""
    ciphertext, _ = aes128_encrypt_block_with_trace(key, block)
    return ciphertext


def aes128_decrypt_block(key: bytes, block: bytes) -> bytes:
    """Decrypt one 16-byte ciphertext block with educational AES-128."""
    if not isinstance(block, (bytes, bytearray)) or len(block) != 16:
        raise ValidationError("Educational AES-128 block must be exactly 16 bytes")
    round_keys = key_expansion(key)
    state = _bytes_to_state(bytes(block))

    state = add_round_key(state, round_keys[_NR])
    for rnd in range(_NR - 1, 0, -1):
        state = inv_shift_rows(state)
        state = inv_sub_bytes(state)
        state = add_round_key(state, round_keys[rnd])
        state = inv_mix_columns(state)

    state = inv_shift_rows(state)
    state = inv_sub_bytes(state)
    state = add_round_key(state, round_keys[0])
    return _state_to_bytes(state)
