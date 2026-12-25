"""Ensure the branch PCQ queue types and aggregate queue match the branch.

Every branch gets its own pair of `/queue/type` PCQ types plus one aggregate
`/queue/simple` entry:

* `kubifa-pcq-down-<id>` - classifier `dst-address` (download), `pcq-rate` =
  `branch.pcq_download_rate` (0 = no per-user PCQ cap);
* `kubifa-pcq-up-<id>`   - classifier `src-address` (upload), `pcq-rate` =
  `branch.pcq_upload_rate`;
* `hotspot.kubifa`       - `queue=kubifa-pcq-up-<id>/kubifa-pcq-down-<id>`,
  `max-limit=<upload>M/<download>M`, `target=<hotspot subnets>`,
  `comment=hotspot.kubifa-branch-queue:<id>`.

`pcq-limit` is 50 KiB per subqueue (constant); `pcq-total-limit` is the
branch's `pcq_total_limit_kib` (50 KiB x expected concurrent users).

Per-user dynamic queues (created by RouterOS from RADIUS
`Mikrotik-Rate-Limit`) are nested under `hotspot.kubifa` through the
`parent-queue` property of the `hotspot.kubifa-devices-*` hotspot user
profiles, so the branch queue caps the aggregate while the PCQ types cap and
fair-share each user.
"""

from __future__ import annotations

from typing import Any

from app.branches.domain.entities.branch import Branch

#: Per-subqueue PCQ limit (KiB) - fixed by design.
PCQ_LIMIT_KIB = 50
#: Name of the aggregate simple queue + the parent of every user queue.
QUEUE_NAME = "hotspot.kubifa"
#: Prefix of the hotspot user profiles that must nest under the branch queue.
HOTSPOT_PROFILE_PREFIX = "hotspot.kubifa-devices-"
_PCQ_CLASSIFIER_DOWN = "dst-address"
_PCQ_CLASSIFIER_UP = "src-address"


def aggregate_queue_name(branch_id: int) -> str:
    return QUEUE_NAME


def aggregate_queue_comment(branch_id: int) -> str:
    return f"hotspot.kubifa-branch-queue:{int(branch_id)}"


def pcq_down_type_name(branch_id: int) -> str:
    """Download PCQ queue type (`pcq-classifier=dst-address`)."""
    return f"kubifa-pcq-down-{int(branch_id)}"


def pcq_up_type_name(branch_id: int) -> str:
    """Upload PCQ queue type (`pcq-classifier=src-address`)."""
    return f"kubifa-pcq-up-{int(branch_id)}"


def branch_queue_type(branch_id: int) -> str:
    """Value of the simple queue `queue=` property (upload/download pair)."""
    return f"{pcq_up_type_name(branch_id)}/{pcq_down_type_name(branch_id)}"


def branch_queue_target(branch: Branch) -> str | None:
    """Every hotspot subnet of the branch, joined for the queue target.

    `hotspot_subnets` (auto-detected from the router) wins over the legacy
    `branches.subnet` column so clients on every VLAN/address pool are shaped.
    """
    subnets = [
        str(subnet).strip()
        for subnet in branch.hotspot_subnets
        if str(subnet or "").strip()
    ]
    if subnets:
        return ",".join(subnets)
    if branch.subnet:
        return branch.subnet
    return None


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
        branch_id = int(branch.id)
        name = aggregate_queue_name(branch_id)
        comment = aggregate_queue_comment(branch_id)
        queue_type = branch_queue_type(branch_id)
        down_type = pcq_down_type_name(branch_id)
        up_type = pcq_up_type_name(branch_id)

        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        verified = False
        for device in devices:
            adapter = self._adapters(device)
            try:
                adapter.open()
                # Queue types first: the simple queue may not reference a type
                # that does not exist yet.
                down_ok = adapter.ensure_pcq_queue_type(
                    name=down_type,
                    classifier=_PCQ_CLASSIFIER_DOWN,
                    rate_mbps=int(branch.pcq_download_rate),
                    limit_kib=PCQ_LIMIT_KIB,
                    total_limit_kib=int(branch.pcq_total_limit_kib),
                    comment=f"hotspot.kubifa-pcq:{branch_id}:down",
                )
                up_ok = adapter.ensure_pcq_queue_type(
                    name=up_type,
                    classifier=_PCQ_CLASSIFIER_UP,
                    rate_mbps=int(branch.pcq_upload_rate),
                    limit_kib=PCQ_LIMIT_KIB,
                    total_limit_kib=int(branch.pcq_total_limit_kib),
                    comment=f"hotspot.kubifa-pcq:{branch_id}:up",
                )
                if not (down_ok and up_ok):
                    continue

                adapter.ensure_aggregate_queue(
                    name=name,
                    target=target,
                    max_limit=max_limit,
                    queue_type=queue_type,
                    comment=comment,
                )
                rows = adapter.list_simple_queues()
                queue_ok = any(
                    _queue_matches(
                        row,
                        name=name,
                        comment=comment,
                        target=target,
                        max_limit=max_limit,
                        queue_type=queue_type,
                    )
                    for row in (rows or [])
                    if isinstance(row, dict)
                )
                # Nest the per-user dynamic queues (RADIUS Mikrotik-Rate-Limit)
                # under the branch queue by fixing the hotspot profiles.
                self._sync_profile_parents(adapter, name=name)
                if queue_ok:
                    verified = True
            except Exception:  # noqa: BLE001 - health task must continue
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return verified

    def remove_for_branch(self, branch_id: int) -> bool:
        """Best-effort cleanup of the branch queue + PCQ types on its routers."""
        branch_id = int(branch_id)
        if branch_id <= 0:
            return False
        comment = aggregate_queue_comment(branch_id)
        devices, _ = self._devices.list(
            branch_id=branch_id, status=None, search=None, offset=0, limit=50
        )
        removed = False
        for device in devices:
            adapter = self._adapters(device)
            try:
                adapter.open()
                if adapter.remove_simple_queue(
                    name=aggregate_queue_name(branch_id), comment=comment
                ):
                    removed = True
                for type_name in (
                    pcq_up_type_name(branch_id),
                    pcq_down_type_name(branch_id),
                ):
                    if adapter.remove_queue_type(name=type_name):
                        removed = True
            except Exception:  # noqa: BLE001 - deleting a branch must not fail
                continue
            finally:
                try:
                    adapter.close()
                except Exception:  # noqa: BLE001
                    pass
        return removed

    @staticmethod
    def _sync_profile_parents(adapter: Any, *, name: str) -> None:
        """Point every `hotspot.kubifa-devices-*` profile at the branch queue."""
        ensure = getattr(adapter, "ensure_hotspot_user_profile", None)
        list_profiles = getattr(adapter, "list_hotspot_user_profiles", None)
        if not callable(ensure) or not callable(list_profiles):
            return
        for row in list_profiles() or []:
            if not isinstance(row, dict):
                continue
            profile_name = str(row.get("name") or "")
            if not profile_name.startswith(HOTSPOT_PROFILE_PREFIX):
                continue
            if str(row.get("parent-queue") or "").strip() == name:
                continue
            try:
                shared = int(str(row.get("shared-users") or "1").strip())
            except ValueError:
                shared = 1
            ensure(
                name=profile_name,
                shared_users=max(1, shared),
                parent_queue=name,
            )


def _queue_matches(
    row: dict[str, Any],
    *,
    name: str,
    comment: str,
    target: str,
    max_limit: str,
    queue_type: str,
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
    # Exact per-branch queue tuple, not merely "some PCQ": the types must be
    # this branch's own `kubifa-pcq-up-<id>/kubifa-pcq-down-<id>` pair.
    queue_value = (
        str(
            row.get("queue")
            or row.get("queue-type")
            or row.get("queue_type")
            or ""
        )
        .replace(" ", "")
        .lower()
    )
    return queue_value == queue_type.replace(" ", "").lower()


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
