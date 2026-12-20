"""Reversible encryption for stored secrets.

A router's API password must be replayed to the device on every health probe,
so a one-way hash is useless. Secrets are sealed with Fernet (AES-128-CBC +
HMAC-SHA256) using a key derived from `BACKEND_SECRET_KEY`, which lives in the
process environment and never in the database.

Rotation caveat: changing `BACKEND_SECRET_KEY` makes every stored device
password undecryptable (`SecretDecryptionError`). Re-enter those passwords
after a rotation instead of deleting rows.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class SecretDecryptionError(RuntimeError):
    """Stored ciphertext cannot be opened with the current key."""


class SecretBox:
    """Seal / unseal short strings with a symmetric key."""

    __slots__ = ("_fernet",)

    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    @classmethod
    def from_passphrase(
        cls, passphrase: str, *, purpose: str = "device-secrets"
    ) -> "SecretBox":
        """Derive a 32-byte Fernet key from an arbitrary passphrase.

        The `purpose` tag domain-separates this key from any other use of the
        same passphrase (e.g. signing).
        """
        digest = hashlib.sha256(f"{purpose}:{passphrase}".encode()).digest()
        return cls(base64.urlsafe_b64encode(digest))

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode()).decode("ascii")

    def decrypt(self, token: str) -> str:
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode()
        except (InvalidToken, ValueError, UnicodeError) as exc:
            raise SecretDecryptionError(
                "The stored secret cannot be decrypted with BACKEND_SECRET_KEY; "
                "re-enter the device credentials after a key rotation."
            ) from exc


@lru_cache(maxsize=1)
def get_secret_box() -> SecretBox:
    """Process-wide box derived from the configured backend secret."""
    return SecretBox.from_passphrase(get_settings().backend_secret_key)
