"""FreeRADIUS `nas` repository port.

The Devices context is the only writer of this table: every create/update of a
device must be mirrored here or the router will be rejected by FreeRADIUS.
"""

from __future__ import annotations

from typing import Protocol

from app.devices.domain.entities.nas_client import NasClient


class NasRepository(Protocol):
    def upsert(
        self, nas: NasClient, *, previous_address: str | None = None
    ) -> NasClient:
        """Insert or update the row for `nas.nasname`.

        `previous_address` lets the row follow a device whose IP changed
        instead of leaving an orphan behind.
        """
        ...

    def delete(self, nasname: str) -> None:
        """Remove every row advertising `nasname` (no-op when absent)."""
        ...

    def find(self, nasname: str) -> NasClient | None: ...

    def all(self) -> list[NasClient]: ...
