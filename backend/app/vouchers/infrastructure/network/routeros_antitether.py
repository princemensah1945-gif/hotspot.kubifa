"""RouterOS anti-tethering controls for voucher sessions.

The voucher is bound to its MAC at RADIUS (`Calling-Station-Id`) and
`/ip/hotspot/ip-binding`. On top of that this service installs:

  * a hotspot user profile with `shared-users=max_devices` and
    `parent-queue=hotspot.kubifa` - the RADIUS `Mikrotik-Rate-Limit` creates a
    dynamic queue for the user, and the parent queue nests it under the branch
    PCQ queue (no separate root-level per-device queue);
  * a forwarded-TTL drop rule to block NATed/tethered clients;
  * a per-MAC firewall connection limit;
  * a DHCP-forward guard.
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.devices.application.branch_queue import aggregate_queue_name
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
        parent_queue = aggregate_queue_name(branch_id)
        # Per-MAC keys for multi-device vouchers. Single-device vouchers keep
        # the legacy comment shape so existing rules/tests stay compatible,
        # while multi-device vouchers must never share a comment because one
        # device's unbind would otherwise remove another device's rule.
        if shared <= 1:
            ttl_comment = f"hotspot.kubifa-tether:{voucher_code}:ttl"
            conn_comment = f"hotspot.kubifa-tether:{voucher_code}:conn"
            dhcp_comment = f"hotspot.kubifa-tether:{voucher_code}:dhcp"
        else:
            ttl_comment = f"hotspot.kubifa-tether:{voucher_code}:{mac}:ttl"
            conn_comment = f"hotspot.kubifa-tether:{voucher_code}:{mac}:conn"
            dhcp_comment = f"hotspot.kubifa-tether:{voucher_code}:{mac}:dhcp"
        # `rate_limit` / `client_ip` stay accepted for the caller's sake but
        # are no longer turned into a root-level `device-*` queue: the RADIUS
        # Mikrotik-Rate-Limit already creates a dynamic per-user queue, and it
        # now nests under the branch queue via the profile's parent-queue.
        del rate_limit, client_ip

        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        applied = False
        for router in devices:
            adapter = self._adapters(router)
            try:
                adapter.open()
                adapter.ensure_hotspot_user_profile(
                    name=profile,
                    shared_users=shared,
                    parent_queue=parent_queue,
                )
                self._lower_interim_update(adapter)
                accept_rule_id = _find_hotspot_internet_accept_id(
                    adapter.list_firewall_filters()
                )
                for comment, params in (
                    (
                        ttl_comment,
                        {
                            "chain": "forward",
                            "src-mac-address": mac,
                            "ttl": "less-than:2",
                            "action": "drop",
                        },
                    ),
                    (
                        conn_comment,
                        {
                            "chain": "forward",
                            "src-mac-address": mac,
                            "connection-limit": f"{shared},32",
                            "action": "reject",
                        },
                    ),
                    (
                        dhcp_comment,
                        {
                            "chain": "forward",
                            "src-mac-address": mac,
                            "protocol": "udp",
                            "src-port": "68",
                            "dst-port": "67",
                            "action": "drop",
                        },
                    ),
                ):
                    _ensure_filter_before(
                        adapter,
                        comment=comment,
                        params=params,
                        place_before=accept_rule_id,
                    )
                if self._verify(
                    adapter,
                    profile=profile,
                    shared=shared,
                    parent_queue=parent_queue,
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

    @staticmethod
    def _lower_interim_update(adapter: Any) -> None:
        """Keep the hotspot server profile's interim accounting interval short."""
        setter = getattr(adapter, "set_hotspot_profile_interim_update", None)
        lister = getattr(adapter, "list_hotspot_profiles", None)
        if not callable(setter) or not callable(lister):
            return
        try:
            desired = max(
                1, int(get_settings().radius_interim_interval_seconds)
            )
            for row in lister() or []:
                if not isinstance(row, dict):
                    continue
                name = str(row.get("name") or "").strip()
                if not name:
                    continue
                setter(name=name, interval_seconds=desired)
        except Exception:  # noqa: BLE001 - accounting cadence is best-effort
            logger.warning(
                "Could not lower hotspot radius-interim-update",
                exc_info=True,
            )

    def remove(
        self, *, branch_id: int, voucher_code: str, mac_address: str
    ) -> bool:
        mac = str(mac_address or "").strip().upper()
        comments = (
            f"hotspot.kubifa-tether:{voucher_code}:{mac}:ttl",
            f"hotspot.kubifa-tether:{voucher_code}:{mac}:conn",
            f"hotspot.kubifa-tether:{voucher_code}:{mac}:dhcp",
            f"hotspot.kubifa-tether:{voucher_code}:ttl",
            f"hotspot.kubifa-tether:{voucher_code}:conn",
            f"hotspot.kubifa-tether:{voucher_code}:dhcp",
        )
        # Old single-device comment shape is also removed when present; for
        # multi-device vouchers only the per-MAC comments match exact rows.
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

    def remove_for_voucher(
        self, *, branch_id: int, voucher_code: str
    ) -> bool:
        """Remove every tether rule for one voucher, including orphan MACs."""
        prefix = f"hotspot.kubifa-tether:{voucher_code}"
        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        removed = False
        for router in devices:
            adapter = self._adapters(router)
            try:
                adapter.open()
                if _remove_comment_prefix(adapter, prefix) > 0:
                    removed = True
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Anti-tethering voucher cleanup failed for %s on router %s",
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

    def cleanup_orphaned(
        self,
        *,
        branch_id: int,
        active_codes: set[str] | frozenset[str],
    ) -> bool:
        """Delete tether rules whose voucher is expired/inactive/missing."""
        wanted = {str(code) for code in active_codes}
        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        removed = False
        for router in devices:
            adapter = self._adapters(router)
            try:
                adapter.open()
                rows = adapter.list_firewall_filters()
                for row in rows or []:
                    if not isinstance(row, dict):
                        continue
                    comment = str(row.get("comment") or "").strip()
                    code = _tether_voucher_code(comment)
                    if code is None or code in wanted:
                        continue
                    try:
                        if adapter.remove_firewall_filter(comment=comment) > 0:
                            removed = True
                    except Exception:  # noqa: BLE001
                        continue
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Orphan anti-tethering cleanup failed on router %s",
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
        parent_queue: str,
        comments: tuple[str, ...],
    ) -> bool:
        profiles = adapter.list_hotspot_user_profiles()
        profile_ok = any(
            isinstance(row, dict)
            and row.get("name") == profile
            and str(row.get("shared-users")) == str(shared)
            and str(row.get("parent-queue") or "").strip() == parent_queue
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


def _ensure_filter_before(
    adapter: Any,
    *,
    comment: str,
    params: dict[str, str],
    place_before: str | None,
) -> bool:
    try:
        return bool(
            adapter.ensure_firewall_filter(
                comment=comment, params=dict(params), place_before=place_before
            )
        )
    except TypeError:
        # Older adapter/test doubles accept only (comment, params); carry the
        # RouterOS `place-before` property inside params for them.
        effective = dict(params)
        if place_before:
            effective["place-before"] = str(place_before)
        return bool(adapter.ensure_firewall_filter(comment=comment, params=effective))


def _find_hotspot_internet_accept_id(rows: Any) -> str | None:
    """Find the general `forward` hotspot -> internet accept rule id."""
    fallback: str | None = None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("disabled") or "").strip().lower() in {"true", "yes", "1"}:
            continue
        chain = str(row.get("chain") or "").strip().lower()
        action = str(row.get("action") or "").strip().lower()
        if chain != "forward" or action != "accept":
            continue
        rule_id = str(row.get(".id") or row.get("id") or "").strip()
        if not rule_id:
            continue
        in_list = str(row.get("in-interface-list") or "").strip().lower()
        out_list = str(row.get("out-interface-list") or "").strip().lower()
        comment = str(row.get("comment") or "").strip().lower()
        if "hotspot" in comment and (
            "internet" in comment or "wan" in comment
        ):
            return rule_id
        if "hotspot" in in_list and (
            "wan" in out_list or not out_list
        ):
            fallback = fallback or rule_id
    return fallback


def _tether_voucher_code(comment: str) -> str | None:
    marker = "hotspot.kubifa-tether:"
    if not comment.startswith(marker):
        return None
    remainder = comment[len(marker) :]
    code = remainder.split(":", 1)[0].strip()
    return code or None


def _remove_comment_prefix(adapter: Any, prefix: str) -> int:
    method = getattr(adapter, "remove_firewall_filter_prefix", None)
    if callable(method):
        try:
            return int(method(prefix=prefix) or 0)
        except TypeError:
            return int(method(prefix) or 0)
    removed = 0
    try:
        rows = adapter.list_firewall_filters()
    except Exception:  # noqa: BLE001
        return 0
    seen: set[str] = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        comment = str(row.get("comment") or "").strip()
        if not comment.startswith(prefix) or comment in seen:
            continue
        seen.add(comment)
        try:
            if adapter.remove_firewall_filter(comment=comment) > 0:
                removed += 1
        except Exception:  # noqa: BLE001
            continue
    return removed
