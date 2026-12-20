"""MacAddress value object.

Accepts the shapes a customer/MikroTik may send (`aa:bb:...`, `AA-BB-...`,
`aabb.ccdd.eeff`, `AABBCCDDEEFF`), stores the canonical colon form and exposes
the exact username format FreeRADIUS sees from MikroTik (uppercase, no
separators).
"""

from __future__ import annotations

from dataclasses import dataclass
from re import compile as re_compile

from app.vouchers.domain.exceptions import InvalidMacAddress

_NOISE = re_compile(r"[^0-9A-Fa-f]")
_HEX12 = re_compile(r"^[0-9A-F]{12}$")


@dataclass(frozen=True, slots=True)
class MacAddress:
    value: str

    def __post_init__(self) -> None:
        raw = _NOISE.sub("", str(self.value or "")).upper()
        if not _HEX12.match(raw):
            raise InvalidMacAddress()
        canonical = ":".join(raw[index : index + 2] for index in range(0, 12, 2))
        object.__setattr__(self, "value", canonical)

    @property
    def radius_username(self) -> str:
        """Username MikroTik sends to FreeRADIUS: `AABBCCDDEEFF`."""
        return self.value.replace(":", "")

    @classmethod
    def coerce(cls, value: "MacAddress | str") -> "MacAddress":
        return value if isinstance(value, MacAddress) else cls(value)

    def __str__(self) -> str:
        return self.value
