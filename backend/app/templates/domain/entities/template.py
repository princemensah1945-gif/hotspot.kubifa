"""Hotspot template aggregate.

A template is a RouterOS hotspot page stored in the database. Every placeholder
is named after the value that fills it, and substitution happens only **on the
way out to the router**, so the stored content keeps them:

    {{PORTAL_BASE_URL}}  ->  os.getenv("PORTAL_BASE_URL")   (portal origin)
    {{BRANCH_ID}}        ->  devices.branch_id              (device's branch)

`{{PORTAL_URL}}` is accepted as a deprecated alias for
`{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}`; no shipped template uses it.

MikroTik's own `$(...)` substitutions are deliberately left alone; RouterOS
expands them when it serves the page.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime

from app.shared.template_security import (
    BACKGROUND_IMAGE_PLACEHOLDER,
    TemplateSecurityError,
    render_template_content,
    validate_template_content,
)
from app.templates.domain.exceptions import InvalidTemplate

#: Portal origin - same name as the `PORTAL_BASE_URL` environment variable.
PORTAL_PLACEHOLDER = "{{PORTAL_BASE_URL}}"

#: Configurable brand name - env `HOTSPOT_BRAND_NAME`.
BRAND_PLACEHOLDER = "{{BRAND_NAME}}"

#: The device's branch - same name as the `devices.branch_id` column.
BRANCH_PLACEHOLDER = "{{BRANCH_ID}}"
BRANCH_SLUG_PLACEHOLDER = "{{BRANCH_SLUG}}"
PORTAL_KEY_PLACEHOLDER = "{{PORTAL_KEY}}"

#: Inlined compressed tower background, so router-served pages paint offline.
#: (Re-exported for callers that import placeholders from this module.)

#: Deprecated alias for the branch's public portal URL.
LEGACY_PORTAL_URL_PLACEHOLDER = "{{PORTAL_URL}}"

_MAX_NAME_LENGTH = 120
_MAX_FILENAME_LENGTH = 120

#: A bare filename with an html extension. No slashes, no traversal.
_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.html?$")


@dataclass(slots=True)
class Template:
    """A hotspot page with its metadata.

    `hash` is not stored on the instance: it is always derived from `content`
    so the value can never go stale after an in-memory edit.
    """

    name: str
    filename: str
    content: str
    is_default: bool = False
    id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        self.name = (self.name or "").strip()
        self.filename = validate_filename(self.filename)
        self.content = self.content or ""
        self.is_default = bool(self.is_default)

        if not self.name:
            raise InvalidTemplate("Template name is required.")
        if len(self.name) > _MAX_NAME_LENGTH:
            raise InvalidTemplate(
                f"Template name must be at most {_MAX_NAME_LENGTH} characters."
            )

    # ---------------------------------------------------------- properties --
    @property
    def hash(self) -> str:
        """SHA-256 of the raw content (used for Local vs Live comparison)."""
        return hashlib.sha256(self.content.encode("utf-8")).hexdigest()

    @property
    def md5(self) -> str:
        return hashlib.md5(self.content.encode("utf-8")).hexdigest()

    @property
    def byte_size(self) -> int:
        return len(self.content.encode("utf-8"))

    @property
    def line_count(self) -> int:
        return self.content.count("\n") + 1

    @property
    def has_portal_placeholder(self) -> bool:
        return (
            PORTAL_PLACEHOLDER in self.content
            or BRANCH_SLUG_PLACEHOLDER in self.content
            or PORTAL_KEY_PLACEHOLDER in self.content
            or LEGACY_PORTAL_URL_PLACEHOLDER in self.content
        )

    @property
    def portal_placeholder_count(self) -> int:
        return (
            self.content.count(PORTAL_PLACEHOLDER)
            + self.content.count(BRANCH_PLACEHOLDER)
            + self.content.count(BRANCH_SLUG_PLACEHOLDER)
            + self.content.count(PORTAL_KEY_PLACEHOLDER)
            + self.content.count(LEGACY_PORTAL_URL_PLACEHOLDER)
            + self.content.count(BRAND_PLACEHOLDER)
        )

    # ----------------------------------------------------------- behaviour --
    def render(
        self,
        portal_base_url: str,
        branch_id: int | None = None,
        brand_name: str | None = None,
        branch_slug: str | None = None,
        portal_key: str | None = None,
    ) -> str:
        """Return the content with the portal placeholders substituted.

        * `{{PORTAL_BASE_URL}}` -> the portal origin (env PORTAL_BASE_URL).
        * `{{BRANCH_ID}}` -> the device's branch, giving `/b/<id>`. With no
          branch (preview) the `/b/<id>` segment is dropped and the link
          resolves to the root portal.

        A trailing slash is stripped so `{{PORTAL_BASE_URL}}/path` never becomes
        `https://host//path`.
        """
        try:
            return render_template_content(
                self.content,
                portal_base_url,
                branch_id,
                brand_name,
                branch_slug=branch_slug,
                portal_key=portal_key,
                allow_local_http=True,
            )
        except TemplateSecurityError as exc:
            raise InvalidTemplate(str(exc)) from exc

    def rename(self, name: str) -> None:
        cleaned = (name or "").strip()
        if not cleaned:
            raise InvalidTemplate("Template name is required.")
        if len(cleaned) > _MAX_NAME_LENGTH:
            raise InvalidTemplate(
                f"Template name must be at most {_MAX_NAME_LENGTH} characters."
            )
        self.name = cleaned

    def replace_content(self, content: str) -> None:
        if content is None:
            raise InvalidTemplate("Template content is required.")
        try:
            validate_template_content(content)
        except TemplateSecurityError as exc:
            raise InvalidTemplate(str(exc)) from exc
        self.content = content


def validate_filename(filename: str) -> str:
    """Reject anything that is not a plain template file name."""
    candidate = (filename or "").strip()
    if not candidate or candidate != candidate.replace("\\", "/").split("/")[-1]:
        raise InvalidTemplate("File name must be a bare file name.")
    if len(candidate) > _MAX_FILENAME_LENGTH:
        raise InvalidTemplate(
            f"File name must be at most {_MAX_FILENAME_LENGTH} characters."
        )
    if not _FILENAME_PATTERN.match(candidate):
        raise InvalidTemplate(
            "File name must look like login.html (letters, digits, dot, dash "
            "or underscore)."
        )
    return candidate
