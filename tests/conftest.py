"""Shared pytest fixtures for the Secure Communication Suite test suite."""

from __future__ import annotations

import pytest

from secure_comm_suite.public_key import RSAKeyPair, generate_rsa_keypair


@pytest.fixture(scope="session")
def alice_rsa() -> RSAKeyPair:
    """Session-scoped 3072-bit RSA keypair representing Alice."""
    return generate_rsa_keypair(3072)


@pytest.fixture(scope="session")
def bob_rsa() -> RSAKeyPair:
    """Session-scoped 3072-bit RSA keypair representing Bob."""
    return generate_rsa_keypair(3072)


@pytest.fixture(scope="session")
def server_rsa() -> RSAKeyPair:
    """Session-scoped 3072-bit RSA keypair representing the trusted server."""
    return generate_rsa_keypair(3072)


@pytest.fixture(scope="session")
def mallory_rsa() -> RSAKeyPair:
    """Session-scoped 3072-bit RSA keypair representing an active MITM attacker."""
    return generate_rsa_keypair(3072)
