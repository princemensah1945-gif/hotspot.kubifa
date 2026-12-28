"""Verify a CoA outcome against the router's live hotspot/queue state."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class RouterCoaVerifier:
    """Confirm Disconnect/CoA-ACK actually changed `/ip/hotspot/active`/`/queue/simple`."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def verify_disconnect(
        self,
        *,
        branch_id: int,
        username: str,
        device_ip: str | None = None,
        mac_address: str | None = None,
    ) -> bool:
        live = self._read_live(branch_id=branch_id, device_ip=device_ip)
        if not live:
            return False
        for active, _queues in live:
            if any(
                _matches_session(row, username=username, mac_address=mac_address)
                for row in active
            ):
                return False
        return True

    def verify_rate_limit(
        self,
        *,
        branch_id: int,
        username: str,
        rate_limit: str,
        device_ip: str | None = None,
        mac_address: str | None = None,
    ) -> bool:
        for active, queues in self._read_live(
            branch_id=branch_id, device_ip=device_ip
        ):
            if not any(
                _matches_session(row, username=username, mac_address=mac_address)
                for row in active
            ):
                continue
            if any(
                _matches_queue(
                    row,
                    username=username,
                    mac_address=mac_address,
                    rate_limit=rate_limit,
                )
                for row in queues
            ):
                return True
        return False

    def ensure_fallback_queue(
        self,
        *,
        branch_id: int,
        username: str,
        rate_limit: str,
        target: str | None,
        device_ip: str | None = None,
    ) -> bool:
        """Install a persistent simple-queue limit for future/new sessions."""
        if not target:
            return False
        routers, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        if device_ip:
            preferred = [
                router
                for router in routers
                if str(getattr(router, "host_ip", "")) == str(device_ip)
            ]
            routers = preferred or routers
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                ensure = getattr(adapter, "ensure_simple_queue_limit", None)
                if not callable(ensure):
                    continue
                if ensure(
                    name=f"fup-{username}",
                    target=target,
                    max_limit=rate_limit,
                    comment=f"fup:{username}",
                ):
                    return True
            except Exception:  # noqa: BLE001 - best-effort fallback
                logger.warning(
                    "Fallback FUP queue failed on router %s",
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return False

    def _read_live(
        self, *, branch_id: int, device_ip: str | None
    ) -> list[tuple[list[dict[str, Any]], list[dict[str, Any]]]]:
        routers, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        if device_ip:
            preferred = [r for r in routers if str(getattr(r, "host_ip", "")) == str(device_ip)]
            routers = preferred or routers
        results: list[tuple[list[dict[str, Any]], list[dict[str, Any]]]] = []
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                active = adapter.list_active_sessions()
                lister = getattr(adapter, "list_simple_queues", None)
                if not callable(lister):
                    continue
                queues = lister()
                results.append((list(active or []), list(queues or [])))
            except Exception:  # noqa: BLE001 - unreachable router cannot verify
                logger.warning(
                    "CoA live verification failed on router %s",
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return results


def _matches_session(
    row: dict[str, Any],
    *,
    username: str,
    mac_address: str | None,
) -> bool:
    row_mac = None
    for key in ("mac-address", "mac_address", "caller-id", "calling-station-id"):
        if row.get(key):
            row_mac = _norm_mac(row.get(key))
            break
    if mac_address:
        wanted = _norm_mac(mac_address)
        if row_mac:
            return row_mac == wanted
        # Older rows without a MAC attribute can still be matched by username.
    for key in ("user", "username", "name"):
        if str(row.get(key) or "").strip() == username:
            return True
    return False


def _matches_queue(
    row: dict[str, Any],
    *,
    username: str,
    mac_address: str | None,
    rate_limit: str,
) -> bool:
    expected = _norm_rate(rate_limit)
    actual = _norm_rate(
        row.get("max-limit")
        or row.get("max_limit")
        or row.get("rate-limit")
        or row.get("rate_limit")
    )
    if not actual or actual != expected:
        return False
    haystack = " ".join(str(value) for value in row.values() if value is not None)
    if username and username in haystack:
        return True
    if mac_address:
        wanted = _norm_mac(mac_address)
        if wanted and wanted.replace(":", "").lower() in haystack.replace(":", "").lower():
            return True
    return False


def _norm_rate(value: Any) -> str:
    return str(value or "").replace(" ", "").upper()


def _norm_mac(value: Any) -> str:
    return str(value or "").replace("-", ":").strip().upper()
