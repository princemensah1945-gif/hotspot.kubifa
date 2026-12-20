"""Local hotspot template repository (filesystem adapter).

The root is `app/templates/hotspot/public/` by default and can be overridden
with `HOTSPOT_TEMPLATE_ROOT`. Only bare `*.html` file names are accepted, and
every resolved path is re-checked to stay inside the root, so a crafted
`../../etc/passwd` can never escape.
"""

from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.devices.domain.entities.hotspot_template import (
    HotspotTemplate,
    validate_filename,
)
from app.devices.domain.exceptions import TemplateNotFound

#: `<repo>/backend/app/templates/hotspot/public`
#: parents[4] is the `app` package (filesystem -> persistence -> infrastructure
#: -> devices -> app), so templates live one level below it.
DEFAULT_ROOT = (
    Path(__file__).resolve().parents[4] / "templates" / "hotspot" / "public"
)


class FileSystemTemplateRepository:
    def __init__(self, root: Path | None = None) -> None:
        configured = root or _configured_root()
        self._root = configured.resolve()

    @property
    def root(self) -> Path:
        return self._root

    # -------------------------------------------------------------- queries --
    def list(self) -> list[str]:
        if not self._root.is_dir():
            return []
        return sorted(
            entry.name
            for entry in self._root.iterdir()
            if entry.is_file() and entry.suffix.lower() in {".html", ".htm"}
        )

    def read(self, filename: str) -> HotspotTemplate:
        name = validate_filename(filename)
        path = (self._root / name).resolve()

        # Defence in depth: `validate_filename` already forbids separators, but
        # a symlink inside the root must not be able to point outside it.
        if self._root not in path.parents or not path.is_file():
            raise TemplateNotFound(f"{name} is not available locally.")

        try:
            content = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise TemplateNotFound(f"{name} could not be read: {exc}") from exc
        return HotspotTemplate(filename=name, content=content, source="local")


def _configured_root() -> Path:
    configured = (get_settings().hotspot_template_root or "").strip()
    return Path(configured) if configured else DEFAULT_ROOT
