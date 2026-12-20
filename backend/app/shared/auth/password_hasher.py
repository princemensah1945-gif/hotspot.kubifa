"""Password hashing port and its Argon2id adapter."""

from __future__ import annotations

from typing import Protocol

from app.shared.auth.utils import hashing


class PasswordHasher(Protocol):
    """Port used by the domain to hash and verify secrets."""

    def hash(self, plain_password: str) -> str: ...

    def verify(self, plain_password: str, encoded_hash: str) -> bool: ...

    def verify_dummy(self, plain_password: str) -> None:
        """Burn one verification against a dummy hash (timing equalisation)."""
        ...

    def needs_rehash(self, encoded_hash: str) -> bool: ...


class Argon2PasswordHasher:
    """Adapter around argon2-cffi; parameters live in `utils.hashing`."""

    def hash(self, plain_password: str) -> str:
        return hashing.hash_secret(plain_password)

    def verify(self, plain_password: str, encoded_hash: str) -> bool:
        return hashing.verify_secret(plain_password, encoded_hash)

    def verify_dummy(self, plain_password: str) -> None:
        hashing.verify_secret(plain_password, hashing.dummy_password_hash())

    def needs_rehash(self, encoded_hash: str) -> bool:
        return hashing.needs_rehash(encoded_hash)
