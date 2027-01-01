"""Hotspot template value object.

A template is an HTML file that lives either in the backend
(`app/templates/hotspot/public/`) or on the router (`flash/hotspot/`). Every
placeholder is named after the value that fills it:

    {{PORTAL_BASE_URL}}  ->  settings.portal_base_url   (env PORTAL_BASE_URL)
    {{BRANCH_ID}}        ->  devices.branch_id          (the device's branch)

so `{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}` becomes the catalogue URL of the
branch the router belongs to. Substitution happens only on the way out to the
router. Without a branch (admin preview) the `/b/<id>` segment is dropped and
the link points at the root portal, which is the owner view.

`{{PORTAL_URL}}` is still accepted as a **deprecated alias** for
`{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}` so rows seeded before the rename keep
working; no shipped template uses it.

MikroTik's own `$(...)` substitutions are deliberately left alone; RouterOS
expands them when it serves the page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.devices.domain.exceptions import InvalidTemplateName
from app.shared.template_security import (
    BACKGROUND_IMAGE_PLACEHOLDER,
    TemplateSecurityError,
    render_template_content,
)

#: Portal origin - same name as the `PORTAL_BASE_URL` environment variable.
PORTAL_PLACEHOLDER = "{{PORTAL_BASE_URL}}"

#: Configurable brand name - env `HOTSPOT_BRAND_NAME`.
BRAND_PLACEHOLDER = "{{BRAND_NAME}}"

#: The device's branch - same name as the `devices.branch_id` column.
BRANCH_PLACEHOLDER = "{{BRANCH_ID}}"
BRANCH_SLUG_PLACEHOLDER = "{{BRANCH_SLUG}}"
PORTAL_KEY_PLACEHOLDER = "{{PORTAL_KEY}}"

#: Inlined compressed tower background, so router-served pages paint offline.

#: Deprecated alias for the branch's public portal URL.
LEGACY_PORTAL_URL_PLACEHOLDER = "{{PORTAL_URL}}"

#: A bare filename with an html extension. No slashes, no traversal.
_FILENAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.html?$")

TemplateSource = Literal["local", "live"]


@dataclass(frozen=True, slots=True)
class HotspotTemplate:
    filename: str
    content: str
    source: TemplateSource = "local"

    def __post_init__(self) -> None:
        validate_filename(self.filename)

    @property
    def byte_size(self) -> int:
        return len(self.content.encode())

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
        * `{{BRANCH_ID}}` -> the device's branch, giving `/b/<id>`: the router
          therefore sends the customer to the catalogue of ITS branch. With no
          branch (admin preview) the whole `/b/<id>` segment is dropped and the
          link resolves to the root portal.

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
            raise InvalidTemplateName(str(exc)) from exc


def validate_filename(filename: str) -> str:
    """Reject anything that is not a plain template file name."""
    candidate = (filename or "").strip()
    if not candidate or candidate != candidate.replace("\\", "/").split("/")[-1]:
        raise InvalidTemplateName("Template name must be a bare file name.")
    if not _FILENAME_PATTERN.match(candidate):
        raise InvalidTemplateName(
            "Template name must look like login.html (letters, digits, dot, "
            "dash or underscore)."
        )
    return candidate
