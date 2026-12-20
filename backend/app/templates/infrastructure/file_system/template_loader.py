"""Reads the shipped hotspot pages from the backend file system.

This adapter is only used for **seeding**: the six default pages in
`app/templates/hotspot/public/` are imported into the database on first boot.
After that the database is authoritative.
"""

from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings
from app.templates.domain.entities.template import Template, validate_filename
from app.templates.domain.exceptions import TemplateNotFound

#: Files the product ships. Seeded as `is_default=True` (undeletable).
DEFAULT_TEMPLATE_FILES: tuple[str, ...] = (
    "login.html",
    "redirect.html",
    "error.html",
    "logout.html",
    "alogin.html",
    "status.html",
)

#: `<repo>/backend/app/templates/hotspot/public`
#: parents[2] is the `templates` package (file_system -> infrastructure ->
#: templates), and the static pages live directly below it.
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "hotspot" / "public"


class TemplateFileLoader:
    def __init__(self, root: Path | None = None) -> None:
        configured = root or _configured_root()
        self._root = configured.resolve()

    @property
    def root(self) -> Path:
        return self._root

    def list(self) -> list[str]:
        if not self._root.is_dir():
            return []
        return sorted(
            entry.name
            for entry in self._root.iterdir()
            if entry.is_file() and entry.suffix.lower() in {".html", ".htm"}
        )

    def read(self, filename: str) -> str:
        name = validate_filename(filename)
        path = (self._root / name).resolve()
        if self._root not in path.parents or not path.is_file():
            raise TemplateNotFound(f"{name} is not available on disk.")
        try:
            return path.read_text(encoding="utf-8")
        except OSError as exc:
            raise TemplateNotFound(f"{name} could not be read: {exc}") from exc

    def load_defaults(self) -> list[Template]:
        """Build Template entities for every shipped file that exists."""
        templates: list[Template] = []
        for filename in DEFAULT_TEMPLATE_FILES:
            try:
                content = self.read(filename)
            except TemplateNotFound:
                continue
            templates.append(
                Template(
                    name=_display_name(filename),
                    filename=filename,
                    content=content,
                    is_default=True,
                )
            )
        return templates


def _display_name(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    return stem.replace("_", " ").replace("-", " ").title()


def _configured_root() -> Path:
    configured = (get_settings().hotspot_template_root or "").strip()
    return Path(configured) if configured else DEFAULT_ROOT
