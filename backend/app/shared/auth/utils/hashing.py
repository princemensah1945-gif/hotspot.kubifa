"""Argon2id primitives.

The dummy hash exists so a login for an unknown identifier still performs one
full Argon2 verification - otherwise response timing leaks whether an account
exists.
"""

from __future__ import annotations

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_TIME_COST = 3
_MEMORY_COST_KIB = 65536  # 64 MiB
_PARALLELISM = 2
_HASH_LEN = 32
_SALT_LEN = 16

_DUMMY_PASSWORD = "hotspot.kubifa-dummy-password-for-timing-equalisation"


@lru_cache(maxsize=1)
def _argon2() -> PasswordHasher:
    return PasswordHasher(
        time_cost=_TIME_COST,
        memory_cost=_MEMORY_COST_KIB,
        parallelism=_PARALLELISM,
        hash_len=_HASH_LEN,
        salt_len=_SALT_LEN,
    )


def hash_secret(plain_password: str) -> str:
    """Return a PHC-format Argon2id hash."""
    return _argon2().hash(plain_password)


def verify_secret(plain_password: str, encoded_hash: str) -> bool:
    """Constant-time verification; never raises on a mismatch."""
    try:
        return _argon2().verify(encoded_hash, plain_password)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(encoded_hash: str) -> bool:
    """True when the hash was produced with weaker/older parameters."""
    try:
        return _argon2().check_needs_rehash(encoded_hash)
    except InvalidHashError:
        return True


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    """Hash used to burn the same CPU time when the admin does not exist."""
    return hash_secret(_DUMMY_PASSWORD)
