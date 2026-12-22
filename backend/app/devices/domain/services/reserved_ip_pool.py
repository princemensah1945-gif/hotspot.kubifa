"""Reserved infrastructure static-IP pool.

For a branch/hotspot subnet the gateway is the first usable host (`.1` in a
`/24`). The next 20 usable hosts (`.2`–`.21`) are reserved for infrastructure
hardware so DHCP does not hand them to hotspot clients.
"""

from __future__ import annotations

from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network, ip_address, ip_network

from app.devices.domain.exceptions import InvalidDevice

RESERVED_IP_COUNT = 20


@dataclass(frozen=True, slots=True)
class ReservedIpPool:
    subnet: str
    gateway: str
    reserved_ips: tuple[str, ...]

    @property
    def available_ips(self) -> tuple[str, ...]:
        return self.reserved_ips


def normalize_subnet(value: str | None) -> IPv4Network:
    """Parse and normalise the branch IPv4 CIDR."""
    raw = (value or "").strip()
    if not raw:
        raise InvalidDevice("No hotspot subnet is configured for this branch.")
    try:
        network = ip_network(raw, strict=False)
    except ValueError as exc:
        raise InvalidDevice(
            "Subnet must be a valid IPv4 CIDR (e.g. 192.168.88.0/24)."
        ) from exc
    if not isinstance(network, IPv4Network):
        raise InvalidDevice("Subnet must be a valid IPv4 CIDR.")
    return network


def build_reserved_pool(
    subnet: str,
    count: int = RESERVED_IP_COUNT,
    gateway: str | None = None,
) -> ReservedIpPool:
    network = normalize_subnet(subnet)
    usable_hosts = max(0, network.num_addresses - 2)
    if usable_hosts < count + 1:
        raise InvalidDevice(
            f"The subnet is too small for a {count}-IP reserved infrastructure pool."
        )

    gateway_address = _resolve_gateway(network, gateway)
    reserved: list[str] = []
    for offset in range(1, count + 1):
        candidate = gateway_address + offset
        if candidate >= network.broadcast_address:
            raise InvalidDevice(
                f"The subnet is too small for a {count}-IP reserved "
                "infrastructure pool after the gateway."
            )
        reserved.append(str(candidate))
    return ReservedIpPool(
        subnet=str(network),
        gateway=str(gateway_address),
        reserved_ips=tuple(reserved),
    )


def _resolve_gateway(network: IPv4Network, gateway: str | None) -> IPv4Address:
    if gateway:
        try:
            parsed = ip_address(gateway.strip())
        except ValueError:
            parsed = None
        if (
            isinstance(parsed, IPv4Address)
            and parsed in network
            and parsed != network.network_address
            and parsed != network.broadcast_address
        ):
            return parsed
    return network.network_address + 1


def available_ips(
    pool: ReservedIpPool, used_ips: set[str] | frozenset[str]
) -> list[str]:
    return [ip for ip in pool.reserved_ips if ip not in used_ips]
