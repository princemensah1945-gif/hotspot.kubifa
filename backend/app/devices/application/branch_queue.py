"""Ensure the aggregate branch PCQ queue matches the real WAN capacity."""

from __future__ import annotations

from typing import Any

from app.branches.domain.entities.branch import Branch

PCQ_QUEUE_TYPE = "pcq-upload-default/pcq-download-default"


def aggregate_queue_name(branch_id: int) -> str:
    return "hotspot.kubifa"


def aggregate_queue_comment(branch_id: int) -> str:
    return f"hotspot.kubifa-branch-queue:{int(branch_id)}"


def branch_queue_target(branch: Branch) -> str | None:
    if branch.subnet:
        return branch.subnet
    subnets = [
        str(subnet).strip()
        for subnet in branch.hotspot_subnets
        if str(subnet or "").strip()
    ]
    # Combine every VLAN hotspot subnet so the aggregate queue shapes all of
    # them, not just the first one.
    return ",".join(subnets) if subnets else None


def branch_max_limit(branch: Branch) -> str | None:
    upload = branch.upload_capacity_mbps
    download = branch.download_capacity_mbps
    if upload is None or download is None:
        return None
    return f"{int(upload)}M/{int(download)}M"


class BranchQueueProvisioner:
    """Apply and verify the shared branch queue on every branch router."""

    def __init__(self, devices: Any, adapter_factory: Any) -> None:
        self._devices = devices
        self._adapters = adapter_factory

    def ensure_for_branch(self, branch: Branch) -> bool:
        if branch.id is None:
            return False
        target = branch_queue_target(branch)
        max_limit = branch_max_limit(branch)
        if not target or not max_limit:
            return False
        name = aggregate_queue_name(branch.id)
        comment = aggregate_queue_comment(branch.id)

        devices, _ = self._devices.list(
            branch_id=branch.id, status=None, search=None, offset=0, limit=50
        )
        verified = False
        for device in devices:
            adapter = self._adapters(device)
            try:
                adapter.open()
                ensure = getattr(adapter, "ensure_aggregate_queue", None)
                if not callable(ensure):
                    continue
                ensure(
                    name=name,
                    target=target,
                    max_limit=max_limit,
                    queue_type=PCQ_QUEUE_TYPE,
                    comment=comment,
                )
                rows = adapter.list_simple_queues()
                if any(
                    _queue_matches(
                        row,
                        name=name,
                        comment=comment,
                        target=target,
                        max_limit=max_limit,
                    )
                    for row in (rows or [])
                    if isinstance(row, dict)
                ):
                    verified = True
            except Exception:  # noqa: BLE001 - health task must continue
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return verified


def _queue_matches(
    row: dict[str, Any],
    *,
    name: str,
    comment: str,
    target: str,
    max_limit: str,
) -> bool:
    row_name = str(row.get("name") or "")
    row_comment = str(row.get("comment") or "")
    if not (row_name == name or row_comment == comment):
        return False
    row_target = str(row.get("target") or "").replace(" ", "")
    if not row_target or row_target != target.replace(" ", ""):
        return False
    row_limit = str(row.get("max-limit") or row.get("max_limit") or "")
    if not _limits_match(row_limit, max_limit):
        return False
    queue_value = str(
        row.get("queue")
        or row.get("queue-type")
        or row.get("queue_type")
        or ""
    ).lower()
    return "pcq" in queue_value or "cake" in queue_value


_LIMIT_UNITS = {"": 1, "K": 1_000, "M": 1_000_000, "G": 1_000_000_000}


def _limits_match(row_value: str, expected: str) -> bool:
    """Compare `28M/370M` with RouterOS' normalised `28000000/370000000`."""
    return _limit_tuple(row_value) == _limit_tuple(expected)


def _limit_tuple(value: str) -> tuple[int, ...] | None:
    parts = [part.strip().upper() for part in value.replace(" ", "").split("/")]
    if not parts or any(not part for part in parts):
        return None
    numbers: list[int] = []
    for part in parts:
        unit = part[-1] if part[-1] in _LIMIT_UNITS and not part[-1].isdigit() else ""
        number = part[:-1] if unit else part
        if not number.isdigit():
            return None
        numbers.append(int(number) * _LIMIT_UNITS[unit])
    return tuple(numbers)
