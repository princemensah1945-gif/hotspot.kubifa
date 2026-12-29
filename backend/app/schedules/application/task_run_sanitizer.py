"""Sanitization helpers for Celery task execution logs.

The Schedules & Logs page is admin-visible operational history. Task return
values can contain router details, usernames or voucher information, and
exceptions can contain URLs/credentials. Only aggregate counters are stored in
`summary_json`; error messages are redacted and capped.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

MAX_ERROR_MESSAGE_LENGTH = 500
MAX_SUMMARY_KEYS = 40
MAX_KEY_LENGTH = 64

_SAFE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

_SENSITIVE_PREFIXES = (
    "code",
    "mac",
    "phone",
    "password",
    "secret",
    "username",
    "email",
    "token",
    "voucher",
)

_SENSITIVE_EXACT = {
    "id",
    "ip",
    "host",
    "url",
    "ref",
    "key",
    "auth",
    "cookie",
    "credential",
    "credentials",
    "kwargs",
    "args",
}

_URL_RE = re.compile(r"(?i)\bhttps?://[^\s,;]+")
_EMAIL_RE = re.compile(r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b")
_MAC_RE = re.compile(r"(?i)\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b")
_BEARER_RE = re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]+")
_ASSIGNMENT_RE = re.compile(
    r"(?i)[\"']?\b(password|passwd|token|secret|api[_-]?key|authorization|"
    r"cookie|voucher[_-]?code|mac[_-]?address|phone|username|code)\b"
    r"[\"']?\s*[:=]\s*[\"']?[^\s,;\"']+"
)
_LONG_UPPER_TOKEN_RE = re.compile(
    r"\b(?=[A-Z0-9_-]{10,}\b)(?=[A-Z0-9_-]*[A-Z])[A-Z0-9_-]+\b"
)
_LONG_MIXED_TOKEN_RE = re.compile(
    r"\b(?=[A-Za-z0-9_-]{12,}\b)"
    r"(?=[A-Za-z0-9_-]*[A-Za-z])"
    r"(?=[A-Za-z0-9_-]*\d)"
    r"[A-Za-z0-9_-]+\b"
)
_LONG_DIGITS_RE = re.compile(r"(?<!\w)\+?\d(?:[\s().-]?\d){8,14}(?!\w)")
_TRACEBACK_MARKER = "Traceback (most recent call last)"


def _is_sensitive_key(key: str) -> bool:
    lower = key.lower()
    if lower in _SENSITIVE_EXACT:
        return True
    if lower.endswith("_id") or lower.endswith("_ip"):
        return True
    return any(
        lower == prefix
        or lower.startswith(f"{prefix}_")
        or lower.endswith(f"_{prefix}")
        for prefix in _SENSITIVE_PREFIXES
    )


def sanitize_summary(task_name: str, retval: Any) -> dict[str, int | float | bool]:
    """Keep only safe aggregate numeric/boolean values from a task result.

    Strings, nested dictionaries and lists are deliberately dropped. The
    `task_name` argument is reserved for future per-task policy and is not
    persisted in the summary itself.
    """

    del task_name  # policy hook; aggregate filtering is task-agnostic
    if not isinstance(retval, Mapping):
        return {}

    cleaned: dict[str, int | float | bool] = {}
    for raw_key, value in retval.items():
        if len(cleaned) >= MAX_SUMMARY_KEYS:
            break
        if not isinstance(raw_key, str):
            continue
        key = raw_key.strip().lower()[:MAX_KEY_LENGTH]
        if not key or not _SAFE_KEY_RE.match(key):
            continue
        if _is_sensitive_key(key):
            continue

        if key == "skipped":
            if isinstance(value, bool):
                cleaned[key] = value
            elif value:
                # Lock-contention returns a reason string; record only that a
                # skipped result happened, never the free-form text.
                cleaned[key] = 1
            continue

        if isinstance(value, bool):
            cleaned[key] = value
        elif isinstance(value, int) and not isinstance(value, bool):
            cleaned[key] = value
        elif isinstance(value, float):
            if math.isfinite(value):
                cleaned[key] = value
    return cleaned


def sanitize_error_type(exception: BaseException | None) -> str:
    """Return a short, safe exception class name."""

    name = exception.__class__.__name__ if exception is not None else "TaskError"
    name = re.sub(r"[^A-Za-z0-9_.-]", "", name)
    return (name or "TaskError")[:128]


def sanitize_error_message(exception: BaseException | None) -> str | None:
    """Return a redacted, single-line, length-capped exception message."""

    if exception is None:
        return None
    raw = str(exception) or exception.__class__.__name__
    if _TRACEBACK_MARKER in raw:
        raw = raw.split(_TRACEBACK_MARKER, 1)[0]

    text = re.sub(r"[\r\n\t]+", " ", raw)
    text = _URL_RE.sub("[redacted-url]", text)
    text = _EMAIL_RE.sub("[redacted-email]", text)
    text = _MAC_RE.sub("[redacted-mac]", text)
    text = _BEARER_RE.sub("[redacted-token]", text)
    text = _ASSIGNMENT_RE.sub(r"\1=[redacted]", text)
    text = _LONG_UPPER_TOKEN_RE.sub("[redacted]", text)
    text = _LONG_MIXED_TOKEN_RE.sub("[redacted]", text)
    text = _LONG_DIGITS_RE.sub("[redacted]", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return None
    return text[:MAX_ERROR_MESSAGE_LENGTH]


_SUMMARY_DISPLAY_ORDER = (
    "deleted",
    "void_deleted",
    "batches",
    "dry_run",
    "candidates",
    "skipped_open_sessions",
    "radius_rows_removed",
    "handoff_tokens_deleted",
    "stale_handoff_tokens_deleted",
    "stale_trial_otps_deleted",
    "orphan_radius_rows_removed",
    "fup_queues_removed",
    "checked",
    "online",
    "offline",
    "raised",
    "resolved",
    "queues_verified",
    "infrastructure_checked",
    "infrastructure_online",
    "infrastructure_offline",
    "infrastructure_unknown",
    "alerts_raised",
    "alerts_resolved",
    "expired",
    "charged",
    "run_down",
    "in_use",
    "used",
    "enforced",
    "throttled",
    "failed",
    "confirmed",
    "fulfilled",
    "days",
    "skipped",
)

_PURGE_DISPLAY_KEYS = (
    "deleted",
    "void_deleted",
    "batches",
    "candidates",
    "skipped_open_sessions",
    "radius_rows_removed",
    "handoff_tokens_deleted",
    "stale_handoff_tokens_deleted",
    "stale_trial_otps_deleted",
    "orphan_radius_rows_removed",
    "fup_queues_removed",
)


def _summary_value(value: int | float | bool) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def format_summary(task_name: str, summary_json: Mapping[str, Any] | None) -> str | None:
    """Format a stored sanitized summary as `key=value · key=value`."""

    if not isinstance(summary_json, Mapping) or not summary_json:
        return None

    if task_name == "vouchers.purge_expired":
        keys = list(_PURGE_DISPLAY_KEYS)
        if summary_json.get("dry_run"):
            keys.append("dry_run")
        # Keep the primary purge counters visible; only surface the secondary
        # cleanup counters when they are non-zero so the common nightly row is
        # concise (`deleted=4 · void_deleted=4 · batches=1`).
        selected: list[str] = []
        primary = {"deleted", "void_deleted", "batches", "dry_run"}
        for key in keys:
            if key in primary:
                selected.append(key)
            elif key in summary_json and summary_json.get(key) not in (0, False, None):
                selected.append(key)
    else:
        order = {key: index for index, key in enumerate(_SUMMARY_DISPLAY_ORDER)}
        selected = sorted(
            (str(key) for key in summary_json.keys()),
            key=lambda key: (order.get(key, len(order)), key),
        )

    parts: list[str] = []
    for key in selected:
        if key not in summary_json:
            continue
        value = summary_json[key]
        if not isinstance(value, (bool, int, float)):
            continue
        parts.append(f"{key}={_summary_value(value)}")
    return " · ".join(parts) if parts else None
