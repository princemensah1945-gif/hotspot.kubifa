"""RouterOS anti-tethering controls for voucher sessions.

The voucher is bound to its MAC at RADIUS (`Calling-Station-Id`) and
`/ip/hotspot/ip-binding`. On top of that this service installs:

  * a hotspot user profile with `shared-users=max_devices`;
  * a forwarded-TTL drop rule to block NATed/tethered clients;
  * a per-MAC firewall connection limit;
  * a DHCP-forward guard and, when the client IP is known, a per-device
    simple queue using the voucher's rate limit.
"""

from __future__ import annotations

import logging
from typing import Any

from app.vouchers.domain.services.radius_limits import hotspot_profile_name

logger = logging.getLogger(__name__)


class RouteroSAntiTethering:
    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def apply(
        self,
        *,
        branch_id: int,
        voucher_code: str,
        mac_address: str,
        max_devices: int,
        rate_limit: str | None = None,
        client_ip: str | None = None,
    ) -> bool:
        mac = str(mac_address).strip().upper()
        shared = max(1, int(max_devices))
        profile = hotspot_profile_name(shared)
        ttl_comment = f"hotspot.kubifa-tether:{voucher_code}:ttl"
        conn_comment = f"hotspot.kubifa-tether:{voucher_code}:conn"
        dhcp_comment = f"hotspot.kubifa-tether:{voucher_code}:dhcp"
        queue_comment = f"hotspot.kubifa-device:{voucher_code}"

        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        applied = False
        for router in devices:
            adapter = self._adapters(router)
            try:
                adapter.open()
                adapter.ensure_hotspot_user_profile(
                    name=profile, shared_users=shared
                )
                adapter.ensure_firewall_filter(
                    comment=ttl_comment,
                    params={
                        "chain": "forward",
                        "src-mac-address": mac,
                        "ttl": "less-than:2",
                        "action": "drop",
                    },
                )
                adapter.ensure_firewall_filter(
                    comment=conn_comment,
                    params={
                        "chain": "forward",
                        "src-mac-address": mac,
                        "connection-limit": f"{shared},32",
                        "action": "reject",
                    },
                )
                adapter.ensure_firewall_filter(
                    comment=dhcp_comment,
                    params={
                        "chain": "forward",
                        "src-mac-address": mac,
                        "protocol": "udp",
                        "src-port": "68",
                        "dst-port": "67",
                        "action": "drop",
                    },
                )
                if client_ip and rate_limit:
                    adapter.ensure_simple_queue_limit(
                        name=f"device-{voucher_code}",
                        target=client_ip,
                        max_limit=rate_limit,
                        comment=queue_comment,
                    )
                if self._verify(
                    adapter,
                    profile=profile,
                    shared=shared,
                    comments=(ttl_comment, conn_comment, dhcp_comment),
                ):
                    applied = True
            except Exception:  # noqa: BLE001 - router hooks are best-effort
                logger.warning(
                    "Anti-tethering setup failed for %s on router %s",
                    voucher_code,
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return applied

    def remove(
        self, *, branch_id: int, voucher_code: str, mac_address: str
    ) -> bool:
        del mac_address  # rules are keyed by voucher comment
        comments = (
            f"hotspot.kubifa-tether:{voucher_code}:ttl",
            f"hotspot.kubifa-tether:{voucher_code}:conn",
            f"hotspot.kubifa-tether:{voucher_code}:dhcp",
        )
        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        removed = False
        for router in devices:
            adapter = self._adapters(router)
            try:
                adapter.open()
                for comment in comments:
                    if adapter.remove_firewall_filter(comment=comment) > 0:
                        removed = True
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Anti-tethering cleanup failed for %s on router %s",
                    voucher_code,
                    getattr(router, "host_ip", "?"),
                    exc_info=True,
                )
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return removed

    @staticmethod
    def _verify(
        adapter: Any,
        *,
        profile: str,
        shared: int,
        comments: tuple[str, ...],
    ) -> bool:
        profiles = adapter.list_hotspot_user_profiles()
        profile_ok = any(
            isinstance(row, dict)
            and row.get("name") == profile
            and str(row.get("shared-users")) == str(shared)
            for row in profile_ok_rows(profiles)
        )
        rules = adapter.list_firewall_filters()
        present = {
            str(row.get("comment"))
            for row in (rules or [])
            if isinstance(row, dict)
        }
        return profile_ok and all(comment in present for comment in comments)


def profile_ok_rows(rows: Any) -> list[Any]:
    return list(rows or [])
