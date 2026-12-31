"""Best-effort RouterOS hotspot ip-binding hooks for voucher sessions."""

from __future__ import annotations

import logging
from typing import Any

from app.vouchers.infrastructure.network.routeros_antitether import (
    RouteroSAntiTethering,
)
from app.vouchers.infrastructure.network.routeros_cap_queue import (
    RouteroSCapQueue,
)

logger = logging.getLogger(__name__)

_COMMENT_PREFIX = "hotspot.kubifa-voucher:"


class RouteroSTrialBinding:
    """Bind/unbind a MAC in `/ip/hotspot/ip-binding` for a voucher."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory
        self._anti = RouteroSAntiTethering(devices, adapter_factory)
        self._cap_queue = RouteroSCapQueue(devices, adapter_factory)

    def bind(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        max_devices: int | None = None,
        rate_limit: str | None = None,
        username: str | None = None,
        client_ip: str | None = None,
    ) -> bool:
        bound = self._apply(
            branch_id=branch_id,
            mac_address=mac_address,
            voucher_code=voucher_code,
            remove=False,
        )
        anti = False
        if max_devices is not None:
            anti = self._anti.apply(
                branch_id=branch_id,
                voucher_code=voucher_code,
                mac_address=mac_address,
                max_devices=max_devices,
                rate_limit=rate_limit,
                client_ip=client_ip,
            )
        return bound or anti

    def unbind(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        remove_data_cap: bool = False,
        **_kwargs: Any,
    ) -> bool:
        removed = self._apply(
            branch_id=branch_id,
            mac_address=mac_address,
            voucher_code=voucher_code,
            remove=True,
        )
        cleaned = self._anti.remove(
            branch_id=branch_id,
            voucher_code=voucher_code,
            mac_address=mac_address,
        )
        cap_removed = 0
        if remove_data_cap:
            try:
                cap_removed = self._cap_queue.remove(
                    branch_id=branch_id, voucher_code=voucher_code
                )
            except Exception:  # noqa: BLE001 - cleanup must not block unbind
                logger.warning(
                    "RouterOS cap queue removal failed for %s",
                    voucher_code,
                    exc_info=True,
                )
        return removed or cleaned or cap_removed > 0

    def cleanup_voucher_tethering(
        self, *, branch_id: int, voucher_code: str
    ) -> bool:
        """Remove every anti-tethering rule for the voucher (all MACs)."""
        return self._anti.remove_for_voucher(
            branch_id=branch_id, voucher_code=voucher_code
        )

    def cleanup_orphaned_tethering(
        self, *, branch_id: int, active_codes: set[str] | frozenset[str]
    ) -> bool:
        return self._anti.cleanup_orphaned(
            branch_id=branch_id, active_codes=active_codes
        )

    def _apply(
        self,
        *,
        branch_id: int,
        mac_address: str,
        voucher_code: str,
        remove: bool,
    ) -> bool:
        mac = str(mac_address).strip().upper()
        comment = f"{_COMMENT_PREFIX}{voucher_code}:{mac}"
        changed = False
        routers, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        for router in routers:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_ip_bindings()
                matching = [
                    row
                    for row in rows
                    if isinstance(row, dict)
                    and _row_mac(row) == mac
                    and str(row.get("comment") or "").startswith(_COMMENT_PREFIX)
                ]
                if remove:
                    for row in matching:
                        row_id = row.get(".id") or row.get("id")
                        if row_id:
                            adapter.remove_ip_binding(str(row_id))
                            changed = True
                elif not matching:
                    adapter.add_ip_binding(
                        {
                            "mac-address": mac,
                            "type": "regular",
                            "comment": comment,
                        }
                    )
                    changed = True
            except Exception:  # noqa: BLE001 - router hook is best-effort
                logger.warning(
                    "RouterOS ip-binding %s failed for %s on router %s",
                    "remove" if remove else "add",
                    mac,
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return changed


def _row_mac(row: dict[str, Any]) -> str | None:
    raw = row.get("mac-address") or row.get("mac_address")
    if not raw:
        return None
    return str(raw).strip().upper()
