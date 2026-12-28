"""Router-native hard byte cap queues for capped vouchers.

RouterOS simple queues support `limit-bytes-total`: once the queue's byte
counter reaches the configured threshold the router stops forwarding packets
for that target, independently of backend polling or RADIUS interim lag.

For every active capped session we maintain one queue:

    name     hotspot-cap-<voucher_code>
    comment  hotspot.kubifa-cap:<voucher_code>
    target   <live client ip>/32
    limit-bytes-total = current_queue_bytes + remaining_allowance

Adding the queue's already-counted bytes keeps the threshold exact even when
the same queue persists across enforcement sweeps: it will stop after exactly
`remaining_allowance` *more* bytes, so the lifetime total never exceeds the
plan cap.
"""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_COMMENT_PREFIX = "hotspot.kubifa-cap:"
_BYTES_TOKEN = re.compile(r"(\d+(?:\.\d+)?)\s*([KMGTP]?i?[Bb]?)?")
_BYTE_UNITS = {
    "": 1,
    "b": 1,
    "k": 1000,
    "kb": 1000,
    "kib": 1024,
    "m": 1_000_000,
    "mb": 1_000_000,
    "mib": 1024**2,
    "g": 1_000_000_000,
    "gb": 1_000_000_000,
    "gib": 1024**3,
    "t": 1_000_000_000_000,
    "tb": 1_000_000_000_000,
    "tib": 1024**4,
}


def cap_queue_name(voucher_code: str) -> str:
    return f"hotspot-cap-{voucher_code}"[:63]


def cap_queue_comment(voucher_code: str) -> str:
    return f"{_COMMENT_PREFIX}{voucher_code}"


def _parse_bytes(value: Any) -> int | None:
    """Parse RouterOS byte counters; None when the counter is unavailable."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return max(0, int(value))
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    total = 0.0
    matched = False
    for amount, unit in _BYTES_TOKEN.findall(text):
        suffix = str(unit or "").lower()
        factor = _BYTE_UNITS.get(suffix, 1)
        total += float(amount) * factor
        matched = True
    return max(0, int(total)) if matched else None


class RouteroSCapQueue:
    """Install/remove per-session `/queue/simple` hard byte limits."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def ensure(
        self,
        *,
        branch_id: int,
        voucher_code: str,
        target: str | None,
        remaining_bytes: int,
        router_ip: str | None = None,
    ) -> bool:
        target_text = str(target or "").strip()
        if not target_text:
            return False
        target_value = (
            target_text if "/" in target_text else f"{target_text}/32"
        )
        name = cap_queue_name(voucher_code)
        comment = cap_queue_comment(voucher_code)
        remaining = max(0, int(remaining_bytes))

        for router in self._routers(branch_id, router_ip):
            adapter = self._adapters(router)
            try:
                adapter.open()
                ensure = getattr(adapter, "ensure_simple_queue_limit", None)
                lister = getattr(adapter, "list_simple_queues", None)
                remover = getattr(adapter, "remove_simple_queue", None)
                if not callable(ensure):
                    continue
                rows = list(lister() or []) if callable(lister) else []
                existing = next(
                    (
                        row
                        for row in rows
                        if isinstance(row, dict)
                        and (
                            row.get("name") == name
                            or row.get("comment") == comment
                        )
                    ),
                    None,
                )
                if existing is not None:
                    existing_target = str(
                        existing.get("target") or ""
                    ).replace(" ", "")
                    if (
                        existing_target
                        and existing_target != target_value
                        and callable(remover)
                    ):
                        remover(name=name, comment=comment)
                        existing = None
                counted = (
                    _parse_bytes(existing.get("bytes"))
                    if existing is not None
                    else 0
                )
                if existing is not None and counted is None:
                    # Without the queue's own byte counter we cannot keep the
                    # threshold exact; recreate the queue so its counter starts
                    # at zero and the remaining allowance is authoritative.
                    if callable(remover):
                        remover(name=name, comment=comment)
                        existing = None
                        counted = 0
                    else:
                        # An existing hard limit is already installed; leave it
                        # rather than miscomputing an early cutoff.
                        return True
                threshold = int(counted or 0) + remaining
                if ensure(
                    name=name,
                    target=target_value,
                    max_limit="0/0",
                    comment=comment,
                    limit_bytes_total=threshold,
                ):
                    return True
            except Exception:  # noqa: BLE001 - best-effort router backstop
                logger.warning(
                    "Could not install data-cap queue %s on router %s",
                    name,
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001, S110
                    pass
        return False

    def remove(self, *, branch_id: int, voucher_code: str) -> int:
        name = cap_queue_name(voucher_code)
        comment = cap_queue_comment(voucher_code)
        removed = 0
        for router in self._routers(branch_id, None):
            adapter = self._adapters(router)
            try:
                adapter.open()
                remover = getattr(adapter, "remove_simple_queue", None)
                if not callable(remover):
                    continue
                removed += int(remover(name=name, comment=comment) or 0)
            except Exception:  # noqa: BLE001 - cleanup must not block expiry
                logger.warning(
                    "Could not remove data-cap queue %s on router %s",
                    name,
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001, S110
                    pass
        return removed

    def _routers(self, branch_id: int, router_ip: str | None) -> list[Any]:
        try:
            routers, _ = self._devices.list(
                branch_id=branch_id,
                status=None,
                search=None,
                offset=0,
                limit=50,
            )
        except Exception:  # noqa: BLE001 - unreachable listing
            logger.warning(
                "Could not list routers for branch %s data-cap queue",
                branch_id,
                exc_info=True,
            )
            return []
        items = list(routers or [])
        if router_ip:
            preferred = [
                router
                for router in items
                if str(getattr(router, "host_ip", "")) == str(router_ip)
            ]
            if preferred:
                return preferred
        return items
