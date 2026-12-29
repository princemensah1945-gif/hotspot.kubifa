"""Per-voucher device-switch secret (second factor for switching devices).

The secret is delivered to the buyer (SMS / printed receipt / admin reveal) and
is required together with the voucher code on the dedicated switch endpoint.
It must never be logged or returned by public APIs.
"""

from __future__ import annotations

import hmac
import re
import secrets

# Uppercase letters excluding I/O plus digits 2-9: no ambiguous glyphs.
SWITCH_SECRET_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SWITCH_SECRET_LENGTH = 8
_NOISE = re.compile(r"[^A-Z0-9]")


def generate_switch_secret(length: int = SWITCH_SECRET_LENGTH) -> str:
    length = max(4, int(length))
    return "".join(secrets.choice(SWITCH_SECRET_ALPHABET) for _ in range(length))


def normalise_switch_secret(value: str | None) -> str:
    cleaned = _NOISE.sub("", str(value or "").upper())
    return cleaned


def verify_switch_secret(expected: str | None, provided: str | None) -> bool:
    want = normalise_switch_secret(expected)
    got = normalise_switch_secret(provided)
    if not want or not got:
        return False
    return hmac.compare_digest(want, got)
