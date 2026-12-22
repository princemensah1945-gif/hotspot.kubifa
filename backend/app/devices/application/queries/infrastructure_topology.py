"""Build the combined router + infrastructure topology graph."""

from __future__ import annotations

from dataclasses import dataclass

from app.devices.application.dto import (
    TopologyDTO,
    TopologyEdgeDTO,
    TopologyNodeDTO,
)
from app.devices.domain.entities.device import ACTIVE, Device
from app.devices.domain.entities.infrastructure_device import (
    DEVICE_TYPE_MIKROTIK_HAP_AX3,
    DEVICE_TYPE_LABELS,
    OFFLINE,
    ONLINE,
    UNKNOWN,
    InfrastructureDevice,
)
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.devices.domain.repositories.infrastructure_device_repository import (
    InfrastructureDeviceRepository,
)


@dataclass(frozen=True, slots=True)
class GetTopologyQuery:
    branch_id: int | None = None


class GetTopologyHandler:
    def __init__(
        self,
        *,
        device_repository: DeviceRepository,
        infrastructure_repository: InfrastructureDeviceRepository,
    ) -> None:
        self._devices = device_repository
        self._infrastructure = infrastructure_repository

    def handle(self, query: GetTopologyQuery) -> TopologyDTO:
        routers, _ = self._devices.list(
            branch_id=query.branch_id,
            status=None,
            search=None,
            offset=0,
            limit=500,
        )
        infra = self._infrastructure.list(branch_id=query.branch_id)
        return build_topology(routers, infra)


def build_topology(
    routers: list[Device], infra: list[InfrastructureDevice]
) -> TopologyDTO:
    router_info: dict[int, tuple[str, str]] = {}
    infra_info: dict[int, tuple[str, str | None]] = {}
    for router in routers:
        if router.id is None:
            continue
        router_info[router.id] = (_router_name(router), router.host_ip)
    for device in infra:
        if device.id is None:
            continue
        infra_info[device.id] = (device.name, device.static_ip)

    nodes: list[TopologyNodeDTO] = []
    node_status: dict[str, str] = {}

    for router in routers:
        if router.id is None:
            continue
        status = ONLINE if router.status == ACTIVE else OFFLINE
        key = f"router:{router.id}"
        node = TopologyNodeDTO(
            key=key,
            kind="router",
            id=router.id,
            name=_router_name(router),
            device_type=DEVICE_TYPE_MIKROTIK_HAP_AX3,
            device_type_label=DEVICE_TYPE_LABELS[DEVICE_TYPE_MIKROTIK_HAP_AX3],
            branch_id=router.branch_id,
            branch_name=router.branch_name,
            ip=router.host_ip,
            status=status,
            latency_ms=router.latency_ms if status == ONLINE else None,
            last_check=router.last_check,
            parent_key=None,
            parent_name=None,
            parent_ip=None,
        )
        nodes.append(node)
        node_status[node.key] = node.status

    for device in infra:
        if device.id is None:
            continue
        parent_key = device.parent_key
        parent_name: str | None = None
        parent_ip: str | None = None
        if device.parent_router_id is not None:
            parent_name, parent_ip = router_info.get(
                device.parent_router_id, (None, None)
            )
        elif device.parent_infra_device_id is not None:
            parent_name, parent_ip = infra_info.get(
                device.parent_infra_device_id, (None, None)
            )
        if device.is_unmanaged:
            # An unmanaged switch has no IP/API, so it can never be verified
            # from the router. Never paint it as a healthy, verified device.
            status = UNKNOWN
            latency_ms = None
        else:
            status = (
                device.status
                if device.status in {ONLINE, OFFLINE, UNKNOWN}
                else UNKNOWN
            )
            latency_ms = device.latency_ms
        node = TopologyNodeDTO(
            key=device.key,
            kind="infrastructure",
            id=device.id,
            name=device.name,
            device_type=device.device_type,
            device_type_label=device.device_type_label,
            branch_id=device.branch_id,
            branch_name=device.branch_name,
            ip=device.static_ip,
            status=status,
            latency_ms=latency_ms,
            last_check=device.last_check,
            parent_key=parent_key,
            parent_name=parent_name,
            parent_ip=parent_ip,
        )
        nodes.append(node)
        node_status[node.key] = node.status

    edges: list[TopologyEdgeDTO] = []
    for node in nodes:
        if node.parent_key is None or node.parent_key not in node_status:
            continue
        parent_status = node_status[node.parent_key]
        online = node.status == ONLINE and parent_status == ONLINE
        if online:
            edge_status = ONLINE
        elif node.status == UNKNOWN or parent_status == UNKNOWN:
            edge_status = UNKNOWN
        else:
            edge_status = OFFLINE
        edges.append(
            TopologyEdgeDTO(
                source=node.parent_key,
                target=node.key,
                online=online,
                status=edge_status,
            )
        )

    return TopologyDTO(nodes=nodes, edges=edges)


def _router_name(router: Device) -> str:
    branch = (router.branch_name or "").strip()
    if branch:
        return f"{branch} Router"
    return f"Router {router.host_ip}"
