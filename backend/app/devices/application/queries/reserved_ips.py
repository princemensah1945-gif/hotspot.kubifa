"""Available static IPs from a branch's 20-IP reserved infrastructure pool."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.branches.domain.repositories.branch_repository import BranchRepository
from app.devices.application.dto import ReservedIpPoolDTO, ReservedSubnetPoolDTO
from app.devices.application.network_subnet import resolve_branch_hotspot_subnets
from app.devices.application.router_ip_usage import discover_router_occupied_ips
from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import InvalidDevice
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.infrastructure_device_repository import (
    InfrastructureDeviceRepository,
)
from app.devices.domain.services.reserved_ip_pool import (
    available_ips,
    build_reserved_pool,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class ReservedIpPoolQuery:
    branch_id: int
    router_id: int | None = None


class ReservedIpPoolHandler:
    def __init__(
        self,
        *,
        branch_repository: BranchRepository,
        device_repository: DeviceRepository,
        infrastructure_repository: InfrastructureDeviceRepository,
        adapter_factory: "AdapterFactory",
    ) -> None:
        self._branches = branch_repository
        self._devices = device_repository
        self._infrastructure = infrastructure_repository
        self._adapters = adapter_factory

    def handle(self, query: ReservedIpPoolQuery) -> ReservedIpPoolDTO:
        branch = self._branches.get(query.branch_id)
        if branch is None:
            raise InvalidDevice("Branch not found.")

        routers, _ = self._devices.list(
            branch_id=branch.id,
            status=None,
            search=None,
            offset=0,
            limit=50,
        )
        router: Device | None = None
        if query.router_id is not None:
            candidate = self._devices.get(query.router_id)
            if candidate is None or candidate.branch_id != branch.id:
                raise InvalidDevice(
                    "The selected router was not found for this branch."
                )
            router = candidate
        if router is None and routers:
            router = routers[0]

        if router is None:
            return ReservedIpPoolDTO(
                branch_id=branch.id or query.branch_id,
                branch_name=branch.name,
                router_id=None,
                router_configured=False,
                subnet=None,
                gateway=None,
                reserved_ips=[],
                assigned_ips=[],
                available_ips=[],
                pools=[],
                message="No router is configured",
            )

        hotspot_subnets = resolve_branch_hotspot_subnets(router, self._adapters)
        if not hotspot_subnets:
            return ReservedIpPoolDTO(
                branch_id=branch.id or query.branch_id,
                branch_name=branch.name,
                router_id=router.id,
                router_configured=True,
                subnet=None,
                gateway=None,
                reserved_ips=[],
                assigned_ips=[],
                available_ips=[],
                pools=[],
                message="No hotspot subnet is configured for this branch.",
            )

        router_usage = discover_router_occupied_ips(router, self._adapters)
        if router_usage.error is not None:
            raise InvalidDevice(
                "Could not verify the router's DHCP leases and ARP table "
                f"before calculating available IPs: {router_usage.error}"
            )

        infra_devices = self._infrastructure.list(branch_id=branch.id)
        used = {device.static_ip for device in infra_devices if device.static_ip}
        if router.host_ip:
            used.add(router.host_ip)
        used.update(router.discovered_lan_ips)
        used.update(router_usage.occupied)

        pools: list[ReservedSubnetPoolDTO] = []
        all_reserved: list[str] = []
        all_assigned: list[str] = []
        all_available: list[str] = []
        for entry in hotspot_subnets:
            try:
                pool = build_reserved_pool(
                    entry["subnet"], gateway=entry.get("gateway")
                )
            except InvalidDevice:
                continue
            assigned = [ip for ip in pool.reserved_ips if ip in used]
            available = available_ips(pool, used)
            pools.append(
                ReservedSubnetPoolDTO(
                    subnet=pool.subnet,
                    gateway=pool.gateway,
                    interface=entry.get("interface") or None,
                    server_name=entry.get("server_name") or None,
                    reserved_ips=list(pool.reserved_ips),
                    assigned_ips=assigned,
                    available_ips=available,
                )
            )
            all_reserved.extend(pool.reserved_ips)
            all_assigned.extend(assigned)
            all_available.extend(available)

        first = pools[0] if pools else None
        return ReservedIpPoolDTO(
            branch_id=branch.id or query.branch_id,
            branch_name=branch.name,
            router_id=router.id,
            router_configured=True,
            subnet=first.subnet if first else None,
            gateway=first.gateway if first else None,
            reserved_ips=all_reserved,
            assigned_ips=all_assigned,
            available_ips=all_available,
            pools=pools,
            message=None if pools else "No reserved IP pools available.",
        )
