"""Validation and context-safe rendering for RouterOS hotspot templates.

RouterOS substitutes ``$(...)`` variables after serving a file, with no HTML
escaping. Untrusted values such as usernames or errors therefore cannot be
placed into markup safely. Shipped pages are static and redirect to the portal;
admin-supplied content is validated with a strict allowlist.
"""

from __future__ import annotations

import re
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from app.shared.background_asset import background_image_data_uri

PORTAL_PLACEHOLDER = "{{PORTAL_BASE_URL}}"
BRAND_PLACEHOLDER = "{{BRAND_NAME}}"
BRANCH_PLACEHOLDER = "{{BRANCH_ID}}"
BRANCH_SLUG_PLACEHOLDER = "{{BRANCH_SLUG}}"
PORTAL_KEY_PLACEHOLDER = "{{PORTAL_KEY}}"
BACKGROUND_IMAGE_PLACEHOLDER = "{{BACKGROUND_IMAGE}}"
LEGACY_PORTAL_URL_PLACEHOLDER = "{{PORTAL_URL}}"

_ALLOWED_PLACEHOLDERS = {
    PORTAL_PLACEHOLDER,
    BRAND_PLACEHOLDER,
    BRANCH_PLACEHOLDER,
    BRANCH_SLUG_PLACEHOLDER,
    PORTAL_KEY_PLACEHOLDER,
    BACKGROUND_IMAGE_PLACEHOLDER,
    LEGACY_PORTAL_URL_PLACEHOLDER,
}

_ROUTER_VARIABLE = re.compile(r"\$\([^)]*\)")
_PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")
_UNSAFE_URL_SCHEME = re.compile(r"^\s*(?:javascript|vbscript|data)\s*:", re.I)
_CSS_DANGER = re.compile(
    r"(@import|expression\s*\(|url\s*\(\s*['\"]?\s*(?:https?:|//|data:text/html))",
    re.I,
)
_BLOCKED_TAGS = {
    "script",
    "iframe",
    "object",
    "embed",
    "applet",
    "base",
    "link",
    "form",
    "svg",
    "math",
}
_DANGEROUS_ATTRS = {
    "srcdoc",
    "formaction",
    "xlink:href",
}
_URL_ATTRS = {"href", "src", "action", "poster"}
_META_REFRESH = re.compile(
    r"^\s*0\s*;\s*url\s*=\s*"
    r"("
    r"{{PORTAL_BASE_URL}}/{{BRANCH_SLUG}}/{{PORTAL_KEY}}"
    r"(?:/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*)?"
    r"(?:\?(?:logged_out=1|mac=\$\(mac\)))?"
    r"|{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}}(?:/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*)?"
    r"(?:\?(?:logged_out=1|mac=\$\(mac\)))?"
    r"|{{PORTAL_BASE_URL}}/status"
    r")\s*$",
    re.I,
)


class TemplateSecurityError(ValueError):
    """Raised when template content or a portal origin is unsafe."""


def validate_portal_base_url(
    value: str, *, allow_local_http: bool = True
) -> str:
    """Return a strict origin (scheme + host + optional port).

    Production templates must point at HTTPS. Plain HTTP is accepted only for
    loopback development hosts.
    """
    raw = (value or "").strip()
    if not raw:
        raise TemplateSecurityError("PORTAL_BASE_URL is required.")
    if any(ch in raw for ch in "\r\n\t \"'<>\\"):
        raise TemplateSecurityError("PORTAL_BASE_URL contains unsafe characters.")
    if any(token in raw for token in ("@", "?", "#")):
        raise TemplateSecurityError(
            "PORTAL_BASE_URL must be an origin without credentials, query or fragment."
        )

    parsed = urlsplit(raw)
    try:
        port = parsed.port
    except ValueError as exc:
        raise TemplateSecurityError("PORTAL_BASE_URL has an invalid port.") from exc

    if parsed.path not in ("", "/"):
        raise TemplateSecurityError(
            "PORTAL_BASE_URL must be an origin without a path."
        )

    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise TemplateSecurityError("PORTAL_BASE_URL must include a host.")

    allowed_http_hosts = {"localhost", "127.0.0.1", "::1"}
    if scheme == "https":
        pass
    elif scheme == "http" and allow_local_http and host in allowed_http_hosts:
        pass
    else:
        raise TemplateSecurityError(
            "PORTAL_BASE_URL must use https (http is only allowed for localhost in development)."
        )

    if not _valid_host(host):
        raise TemplateSecurityError("PORTAL_BASE_URL host is invalid.")

    authority = f"[{host}]" if ":" in host else host
    if port is not None:
        authority = f"{authority}:{port}"
    return f"{scheme}://{authority}"


def _valid_host(host: str) -> bool:
    if ":" in host:
        return bool(re.fullmatch(r"[0-9a-f:.]+", host))
    if len(host) > 253:
        return False
    try:
        import ipaddress

        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass
    return bool(
        re.fullmatch(
            r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*"
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
            host,
        )
    )


def _validate_url_value(value: str) -> None:
    stripped = value.strip()
    if not stripped:
        return
    if _UNSAFE_URL_SCHEME.match(stripped):
        raise TemplateSecurityError("Template contains a dangerous URL scheme.")
    # External absolute URLs are not allowed: templates may only link back to
    # the configured portal origin or to relative/router-local paths.
    lowered = stripped.lower()
    if lowered.startswith(("http://", "https://", "//")):
        raise TemplateSecurityError(
            "Templates may not reference external absolute URLs; use "
            "{{PORTAL_BASE_URL}} instead."
        )


class _TemplateValidator(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.errors: list[str] = []
        self._in_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        name = tag.lower()
        if name in _BLOCKED_TAGS:
            self.errors.append(f"<{name}> is not allowed in hotspot templates.")
            return
        attr_map = {key.lower(): (value or "") for key, value in attrs}
        for key, value in attr_map.items():
            if key.startswith("on"):
                self.errors.append(f"Event handler attribute {key!r} is not allowed.")
            if key in _DANGEROUS_ATTRS:
                self.errors.append(f"Attribute {key!r} is not allowed.")
            if key == "style" and _CSS_DANGER.search(value):
                self.errors.append("Inline style contains a disallowed URL/import.")
            if key in _URL_ATTRS and name != "meta":
                _validate_url_value(value)
            if _ROUTER_VARIABLE.search(value):
                meta_refresh = (
                    name == "meta"
                    and attr_map.get("http-equiv", "").lower() == "refresh"
                    and key == "content"
                    and _META_REFRESH.match(value)
                )
                if not meta_refresh:
                    self.errors.append(
                        "RouterOS $(...) substitutions are not allowed; use static pages "
                        "that redirect to the portal."
                    )
        if name == "meta" and attr_map.get("http-equiv", "").lower() == "refresh":
            content = attr_map.get("content", "")
            if not _META_REFRESH.match(content):
                self.errors.append(
                    "Meta refresh may only redirect to {{PORTAL_BASE_URL}}/{{BRANCH_SLUG}}/{{PORTAL_KEY}}, "
                    "{{PORTAL_BASE_URL}}/b/{{BRANCH_ID}} or {{PORTAL_BASE_URL}}/status."
                )
        if name == "style":
            self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style and _CSS_DANGER.search(data):
            self.errors.append("Style block contains a disallowed URL/import.")
        if _ROUTER_VARIABLE.search(data):
            self.errors.append(
                "RouterOS $(...) substitutions are not allowed; use static pages "
                "that redirect to the portal."
            )

    def handle_decl(self, decl: str) -> None:
        return

    def handle_comment(self, data: str) -> None:
        if _ROUTER_VARIABLE.search(data):
            self.errors.append(
                "RouterOS $(...) substitutions are not allowed, even in comments."
            )


def validate_template_content(content: str) -> None:
    """Raise `TemplateSecurityError` when template markup is unsafe."""
    if not isinstance(content, str) or not content.strip():
        raise TemplateSecurityError("Template content is required.")

    for match in _PLACEHOLDER.finditer(content):
        placeholder = "{{" + match.group(1) + "}}"
        if placeholder not in _ALLOWED_PLACEHOLDERS:
            raise TemplateSecurityError(
                f"Unknown template placeholder {placeholder!r}."
            )

    if re.search(r"\b(?:on[a-z]+\s*=|javascript\s*:)", content, re.I):
        raise TemplateSecurityError(
            "Event handlers and javascript: URLs are not allowed in templates."
        )

    parser = _TemplateValidator()
    try:
        parser.feed(content)
        parser.close()
    except Exception as exc:  # noqa: BLE001
        raise TemplateSecurityError("Template HTML could not be parsed.") from exc
    if parser.errors:
        raise TemplateSecurityError(parser.errors[0])


def render_template_content(
    content: str,
    portal_base_url: str,
    branch_id: int | None = None,
    brand_name: str | None = None,
    branch_slug: str | None = None,
    portal_key: str | None = None,
    *,
    allow_local_http: bool = True,
) -> str:
    """Validate and substitute placeholders with context-safe values."""
    validate_template_content(content)
    base = validate_portal_base_url(
        portal_base_url, allow_local_http=allow_local_http
    )

    slug = str(branch_slug or "").strip().lower()
    key = str(portal_key or "").strip().lower()
    has_portal_identity = bool(slug and key)
    if has_portal_identity:
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?", slug):
            raise TemplateSecurityError("Branch slug is invalid.")
        if not re.fullmatch(r"[a-z0-9]{32}", key):
            raise TemplateSecurityError("Portal key must be 32 alphanumeric characters.")
        content = content.replace(BRANCH_SLUG_PLACEHOLDER, escape(slug, quote=True))
        content = content.replace(PORTAL_KEY_PLACEHOLDER, escape(key, quote=True))
        portal_part = f"{slug}/{key}"
    else:
        content = content.replace(
            f"/{BRANCH_SLUG_PLACEHOLDER}/{PORTAL_KEY_PLACEHOLDER}", ""
        )
        content = content.replace(BRANCH_SLUG_PLACEHOLDER, "")
        content = content.replace(PORTAL_KEY_PLACEHOLDER, "")
        portal_part = ""

    if branch_id is None:
        content = content.replace(f"/b/{BRANCH_PLACEHOLDER}", "")
        content = content.replace(BRANCH_PLACEHOLDER, "")
        branch_part = ""
    else:
        if not isinstance(branch_id, int) or branch_id <= 0:
            raise TemplateSecurityError("Branch id must be a positive integer.")
        branch_part = str(branch_id)
        content = content.replace(BRANCH_PLACEHOLDER, branch_part)

    content = content.replace(PORTAL_PLACEHOLDER, escape(base, quote=True))
    content = content.replace(
        BACKGROUND_IMAGE_PLACEHOLDER, background_image_data_uri()
    )
    if brand_name is None:
        from app.shared.branding import get_brand_name

        brand = get_brand_name()
    else:
        brand = brand_name
    content = content.replace(BRAND_PLACEHOLDER, escape(brand, quote=True))
    if portal_part:
        legacy = f"{base}/{portal_part}"
    elif branch_part:
        legacy = f"{base}/b/{branch_part}"
    else:
        legacy = base
    return content.replace(
        LEGACY_PORTAL_URL_PLACEHOLDER, escape(legacy, quote=True)
    )
