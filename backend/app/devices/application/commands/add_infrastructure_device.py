"""Register downstream infrastructure hardware under a branch's router."""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, ip_address
from typing import TYPE_CHECKING

from app.branches.domain.repositories.branch_repository import BranchRepository
from app.devices.application.dto import InfrastructureDeviceDTO
from app.devices.application.infrastructure_ip_binding import (
    sync_infrastructure_bypass,
)
from app.devices.application.network_subnet import resolve_branch_hotspot_subnets
from app.devices.application.router_ip_reservation import (
    reserve_router_static_ip,
)
from app.devices.application.router_ip_usage import discover_router_occupied_ips
from app.devices.domain.entities.device import Device
from app.devices.domain.entities.infrastructure_device import (
    DEVICE_TYPES,
    PARENT_KIND_INFRASTRUCTURE,
    PARENT_KIND_ROUTER,
    UNKNOWN,
    InfrastructureDevice,
)
from app.devices.domain.exceptions import (
    InvalidDevice,
    NoRouterConfigured,
    StaticIpAlreadyAssigned,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.infrastructure_device_repository import (
    InfrastructureDeviceRepository,
)
from app.devices.domain.services.reserved_ip_pool import build_reserved_pool

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.devices.infrastructure.network.mikrotik_adapter import AdapterFactory


@dataclass(frozen=True, slots=True)
class AddInfrastructureDeviceCommand:
    name: str
    branch_id: int
    device_type: str
    parent_kind: str
    parent_id: int
    static_ip: str | None = None
    adopt_existing: bool = False


class AddInfrastructureDeviceHandler:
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

    def handle(self, command: AddInfrastructureDeviceCommand) -> InfrastructureDeviceDTO:
        branch = self._branches.get(command.branch_id)
        if branch is None:
            raise InvalidDevice("Branch not found.")

        routers, _ = self._devices.list(
            branch_id=command.branch_id,
            status=None,
            search=None,
            offset=0,
            limit=50,
        )
        if not routers:
            raise NoRouterConfigured()

        if command.device_type not in DEVICE_TYPES:
            raise InvalidDevice("Unknown infrastructure device type.")

        parent_router_id: int | None = None
        parent_infra_id: int | None = None
        parent_name: str | None = None
        parent_ip: str | None = None
        parent_router_for_pool: Device | None = None

        if command.parent_kind == PARENT_KIND_ROUTER:
            parent_router = self._devices.get(command.parent_id)
            if parent_router is None or parent_router.branch_id != branch.id:
                raise InvalidDevice("Parent router was not found for this branch.")
            parent_router_id = parent_router.id
            parent_router_for_pool = parent_router
            parent_name = (
                f"{parent_router.branch_name or branch.name} Router"
                if parent_router.branch_name
                else f"Router {parent_router.host_ip}"
            )
            parent_ip = parent_router.host_ip
        elif command.parent_kind == PARENT_KIND_INFRASTRUCTURE:
            parent_infra = self._infrastructure.get(command.parent_id)
            if parent_infra is None or parent_infra.branch_id != branch.id:
                raise InvalidDevice(
                    "Parent infrastructure device was not found for this branch."
                )
            parent_infra_id = parent_infra.id
            parent_name = parent_infra.name
            parent_ip = parent_infra.static_ip
            parent_router_for_pool = self._find_root_router(
                parent_infra, branch.id or command.branch_id
            )
            if parent_router_for_pool is None:
                raise InvalidDevice(
                    "The parent router for this infrastructure device was not "
                    "found in this branch."
                )
        else:
            raise InvalidDevice("Select a valid parent device.")

        is_unmanaged = command.device_type == "unmanaged_switch"
        static_ip = (command.static_ip or "").strip() or None
        if not is_unmanaged and static_ip is None:
            raise InvalidDevice(
                "Static IP is required for this device type."
            )

        root_router_for_pool: Device | None = None
        matched_interface: str | None = None
        if static_ip is not None:
            try:
                parsed_ip = ip_address(static_ip)
            except ValueError as exc:
                raise InvalidDevice(
                    "Static IP must be a valid IPv4 address."
                ) from exc
            if parsed_ip.version != 4:
                raise InvalidDevice("Static IP must be a valid IPv4 address.")
            static_ip = str(parsed_ip)

            existing = self._infrastructure.find_by_static_ip(
                branch.id or command.branch_id, static_ip
            )
            if existing is not None:
                raise StaticIpAlreadyAssigned()

            if command.adopt_existing:
                # Device is already configured on the router with this IP.
                # Skip the fresh-reservation checks (pool membership, ARP /
                # DHCP occupancy, synthetic DHCP lease); keep the duplicate
                # DB and router-interface guards.
                self._validate_adopted_ip(
                    parsed_ip, root_router=parent_router_for_pool or routers[0]
                )

            if not command.adopt_existing:
                root_router = parent_router_for_pool or routers[0]
                root_router_for_pool = root_router
                hotspot_subnets = resolve_branch_hotspot_subnets(
                    root_router, self._adapters
                )
                if not hotspot_subnets:
                    raise InvalidDevice(
                        "No hotspot subnet is configured on the selected router; "
                        "a reserved static IP cannot be assigned."
                    )
                pools = []
                for entry in hotspot_subnets:
                    try:
                        pool = build_reserved_pool(
                            entry["subnet"], gateway=entry.get("gateway")
                        )
                    except InvalidDevice:
                        continue
                    pools.append(pool)
                    if static_ip in pool.reserved_ips and matched_interface is None:
                        matched_interface = entry.get("interface") or None
                reserved_all = {ip for pool in pools for ip in pool.reserved_ips}
                if not pools or static_ip not in reserved_all:
                    ranges = ", ".join(
                        f"{pool.reserved_ips[0]}–{pool.reserved_ips[-1]}"
                        for pool in pools
                    )
                    raise InvalidDevice(
                        "Static IP must be chosen from one of the reserved "
                        f"infrastructure pools ({ranges or 'none available'})."
                    )

                used = {
                    device.static_ip
                    for device in self._infrastructure.list(branch_id=branch.id)
                    if device.static_ip
                }
                used.add(root_router.host_ip)
                used.update(root_router.discovered_lan_ips)
                if static_ip in used:
                    raise StaticIpAlreadyAssigned()

                # The UI's available-IP list is only a hint. Re-check the
                # router's actual DHCP leases and ARP table immediately before
                # the write so two clients/operators cannot race an unverified
                # address in.
                router_usage = discover_router_occupied_ips(
                    root_router, self._adapters
                )
                if router_usage.error is not None:
                    raise InvalidDevice(
                        "Could not verify the router's DHCP leases and ARP table "
                        f"before assigning this static IP: {router_usage.error}"
                    )
                if static_ip in router_usage.occupied:
                    raise StaticIpAlreadyAssigned(
                        "That static IP is already in use by a DHCP lease or ARP "
                        "entry on the router."
                    )
                if (
                    self._infrastructure.find_by_static_ip(
                        branch.id or command.branch_id, static_ip
                    )
                    is not None
                ):
                    raise StaticIpAlreadyAssigned()

        if static_ip is not None and not command.adopt_existing:
            assert root_router_for_pool is not None
            reservation = reserve_router_static_ip(
                root_router_for_pool,
                self._adapters,
                address=static_ip,
                comment=f"hotspot.kubifa-infra:{static_ip}",
                interface=matched_interface,
            )
            if not reservation.ok:
                if reservation.conflict:
                    raise StaticIpAlreadyAssigned(
                        reservation.error
                        or "That static IP is already in use on the router."
                    )
                raise InvalidDevice(
                    "Could not reserve the static IP on the router: "
                    f"{reservation.error or 'router write failed'}"
                )

        device = InfrastructureDevice(
            id=None,
            branch_id=branch.id or command.branch_id,
            name=command.name,
            device_type=command.device_type,
            static_ip=static_ip,
            parent_router_id=parent_router_id,
            parent_infra_device_id=parent_infra_id,
            status=UNKNOWN,
            branch_name=branch.name,
        )
        stored = self._infrastructure.add(device)
        if stored.static_ip is not None and stored.id is not None:
            sync_router = parent_router_for_pool or routers[0]
            sync_infrastructure_bypass(
                sync_router,
                self._adapters,
                device_id=stored.id,
                device_name=stored.name,
                address=stored.static_ip,
            )
        return InfrastructureDeviceDTO.from_entity(
            stored, parent_name=parent_name, parent_ip=parent_ip
        )

    def _validate_adopted_ip(
        self, parsed_ip: IPv4Address, *, root_router: Device
    ) -> None:
        if (
            parsed_ip.is_unspecified
            or parsed_ip.is_loopback
            or parsed_ip.is_multicast
            or parsed_ip.is_link_local
            or parsed_ip.is_reserved
            or parsed_ip == IPv4Address("255.255.255.255")
        ):
            raise InvalidDevice(
                "Enter a valid LAN IPv4 address for the existing device."
            )
        router_ips = {
            ip for ip in (root_router.host_ip, *root_router.discovered_lan_ips) if ip
        }
        if str(parsed_ip) in router_ips:
            raise StaticIpAlreadyAssigned(
                "That IP belongs to a router interface; enter the existing "
                "device's own address."
            )

    def _find_root_router(
        self, parent: InfrastructureDevice, branch_id: int
    ) -> Device | None:
        seen: set[int] = set()
        current: InfrastructureDevice | None = parent
        while current is not None:
            if current.id is not None:
                if current.id in seen:
                    return None
                seen.add(current.id)
            if current.parent_router_id is not None:
                router = self._devices.get(current.parent_router_id)
                if router is not None and router.branch_id == branch_id:
                    return router
                return None
            if current.parent_infra_device_id is None:
                return None
            current = self._infrastructure.get(current.parent_infra_device_id)
        return None
