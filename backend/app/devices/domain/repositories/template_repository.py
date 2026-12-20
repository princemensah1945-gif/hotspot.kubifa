"""Local hotspot template repository port."""

from __future__ import annotations

from typing import Protocol

from app.devices.domain.entities.hotspot_template import HotspotTemplate


class TemplateRepository(Protocol):
    """The backend's copy of the hotspot pages (`app/templates/hotspot/public`)."""

    def list(self) -> list[str]:
        """Return every available template file name, sorted."""
        ...

    def read(self, filename: str) -> HotspotTemplate:
        """Return the local template; raises `TemplateNotFound`."""
        ...
