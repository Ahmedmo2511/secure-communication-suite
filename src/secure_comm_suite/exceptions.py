"""Shared domain exceptions for the Secure Communication Suite.

All error messages are intentionally generic regarding secret state so that
cryptographic operations do not expose padding, tag, or credential oracles.
"""

from __future__ import annotations


class CryptoSuiteError(Exception):
    """Base exception for all Secure Communication Suite errors."""


class ValidationError(CryptoSuiteError):
    """Raised when caller-supplied arguments fail structural or policy checks."""


class DecryptionError(CryptoSuiteError):
    """Raised when symmetric or asymmetric authenticated decryption fails."""


class SignatureVerificationError(CryptoSuiteError):
    """Raised when a digital signature or MAC verification fails."""


class IntegrityError(CryptoSuiteError):
    """Raised when a hash digest or file integrity verification check fails."""


class KeyManagementError(CryptoSuiteError):
    """Base exception for key lifecycle, keystore, or registry errors."""


class KeyStoreError(KeyManagementError):
    """Raised when unlocking, decrypting, or saving an encrypted keystore fails."""


class KeyExpiredError(KeyManagementError):
    """Raised when attempting to use an expired or retired key for encryption."""


class KeySubstitutionError(KeyManagementError):
    """Raised when an unexpected public key change or fingerprint mismatch occurs."""


class AuthenticationError(CryptoSuiteError):
    """Base exception for user registration, login, and challenge failures."""


class AuthenticationFailedError(AuthenticationError):
    """Raised when credentials or challenge signatures cannot be verified."""


class AccountLockedError(AuthenticationError):
    """Raised when an account is temporarily locked after repeated failed attempts."""


class HandshakeError(CryptoSuiteError):
    """Raised when the secure channel handshake or peer identity check fails."""


class ReplayOrReorderError(CryptoSuiteError):
    """Raised when a secure channel detects a replayed, dropped, or reordered record."""


class ProtocolError(CryptoSuiteError):
    """Raised when socket framing or protocol payloads violate expected structure."""
