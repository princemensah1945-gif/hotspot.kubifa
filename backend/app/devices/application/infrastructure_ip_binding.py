"""Keep MikroTik hotspot IP-bindings in sync with Infrastructure Topology.

Infrastructure hardware (APs, switches, PtP radios) must reach the internet
without a hotspot login. The router-side mechanism is an
`/ip/hotspot/ip-binding` entry with `type=bypassed`, keyed by the device's
static address. The binding is idempotent and updates an existing entry for
the same address in place instead of creating duplicates.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from app.devices.application.router_ip_usage import normalise_router_ip
from app.devices.domain.entities.device import Device

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory

logger = logging.getLogger(__name__)

INFRA_BINDING_PREFIX = "hotspot.kubifa-infra:"


def infra_binding_comment(device_id: int, device_name: str) -> str:
    return f"{INFRA_BINDING_PREFIX}{int(device_id)}:{str(device_name or '').strip()}".rstrip(":")


def _matches_device(comment: Any, device_id: int) -> bool:
    raw = str(comment or "").strip()
    prefix = f"{INFRA_BINDING_PREFIX}{int(device_id)}"
    return raw == prefix or raw.startswith(f"{prefix}:")


def _row_id(row: dict[str, Any]) -> str | None:
    value = str(row.get(".id") or row.get("id") or "").strip()
    return value or None


def sync_infrastructure_bypass(
    router: Device,
    adapter_factory: "AdapterFactory",
    *,
    device_id: int,
    device_name: str,
    address: str,
) -> bool:
    """Create or update the bypassed IP-binding for one infra device."""
    normalised = normalise_router_ip(address)
    if normalised is None:
        return False
    comment = infra_binding_comment(device_id, device_name)
    adapter = adapter_factory(router)
    try:
        adapter.open()
        rows = [
            row
            for row in adapter.list_ip_bindings()
            if isinstance(row, dict)
        ]
        by_address = [
            row
            for row in rows
            if normalise_router_ip(row.get("address")) == normalised
        ]
        by_comment = [
            row
            for row in rows
            if _matches_device(row.get("comment"), device_id)
        ]

        # Prefer the row already holding this address (e.g. an adopted device
        # configured directly on the router), otherwise move the device's
        # previous row to the new address.
        primary = by_address[0] if by_address else (
            by_comment[0] if by_comment else None
        )
        params = {
            "address": normalised,
            "type": "bypassed",
            "comment": comment,
        }
        if primary is not None:
            primary_id = _row_id(primary)
            if primary_id is None:
                return False
            adapter.set_ip_binding(primary_id, params)
        else:
            adapter.add_ip_binding(params)
            primary_id = None

        # Remove any duplicate rows for this device or address so the router
        # keeps exactly one bypassed entry per infrastructure device.
        kept_ids = {primary_id} if primary_id else set()
        for row in [*by_address[1:], *by_comment]:
            row_id = _row_id(row)
            if row_id is None or row_id in kept_ids:
                continue
            kept_ids.add(row_id)
            adapter.remove_ip_binding(row_id)
        return True
    except Exception:  # noqa: BLE001 - topology write must not fail on router hiccup
        logger.warning(
            "Infrastructure IP-binding sync failed for device %s (%s) on router %s",
            device_id,
            normalised,
            getattr(router, "host_ip", "?"),
            exc_info=True,
        )
        return False
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001
            pass


def remove_infrastructure_bypass(
    router: Device,
    adapter_factory: "AdapterFactory",
    *,
    device_id: int,
) -> bool:
    """Delete every bypassed IP-binding owned by one infrastructure device."""
    adapter = adapter_factory(router)
    try:
        adapter.open()
        removed = False
        for row in adapter.list_ip_bindings() or []:
            if not isinstance(row, dict):
                continue
            if not _matches_device(row.get("comment"), device_id):
                continue
            row_id = _row_id(row)
            if row_id is None:
                continue
            adapter.remove_ip_binding(row_id)
            removed = True
        return removed
    except Exception:  # noqa: BLE001 - cleanup is best effort
        logger.warning(
            "Infrastructure IP-binding removal failed for device %s on router %s",
            device_id,
            getattr(router, "host_ip", "?"),
            exc_info=True,
        )
        return False
    finally:
        try:
            adapter.close()
        except Exception:  # noqa: BLE001
            pass
