"""Live session aggregation and authoritative connection actions.

The router is the source of truth. Every action in this service is issued to
the router, then **re-read** from the router before success is reported. A
command that the router accepts but that does not change the observable state
raises `SessionActionNotConfirmed` instead of silently succeeding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Final, Protocol, Sequence

from app.devices.domain.entities.device import ACTIVE as DEVICE_ACTIVE
from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import DeviceError
from app.devices.domain.repositories.device_repository import DeviceRepository
from app.sessions.domain.entities.live_session import (
    ACTIVE,
    BANNED,
    BINDING_BLOCKED,
    BINDING_BYPASSED,
    BYPASSED,
    CONNECTED,
    IDLE,
    LiveSession,
    normalise_mac,
)
from app.sessions.domain.exceptions import (
    InvalidMac,
    NoActiveSession,
    SessionActionFailed,
    SessionActionNotConfirmed,
    SessionNotFound,
)
from app.sessions.domain.repositories.session_repository import (
    SessionRepository,
    VoucherLookup,
)
from app.sessions.domain.services.usage import (
    current_session_bytes,
    usage_totals,
)
from app.shared.clock import utcnow

_DEVICE_PAGE_LIMIT: Final = 500
_LOGGED_IN: Final = frozenset({ACTIVE, IDLE})


# --------------------------------------------------------------------------- #
# Router port (implemented in `infrastructure/network`)
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class RouterSnapshot:
    """One router's active sessions, DHCP leases and ip-bindings."""

    active_sessions: list[dict[str, Any]]
    leases: list[dict[str, Any]]
    bindings: list[dict[str, Any]]


class SessionRouterPort(Protocol):
    """What the service needs from a router connection."""

    def open(self) -> None: ...

    def close(self) -> None: ...

    def snapshot(self) -> RouterSnapshot: ...

    def kick(self, active_id: str) -> None: ...

    def set_binding(self, mac: str, binding_type: str) -> None: ...


SessionAdapterFactory = Callable[[Device], SessionRouterPort]


# --------------------------------------------------------------------------- #
# Results
# --------------------------------------------------------------------------- #
@dataclass(frozen=True, slots=True)
class RouterError:
    device_id: int
    host_ip: str
    message: str


@dataclass(frozen=True, slots=True)
class SessionSummary:
    total_online: int
    active: int
    idle: int
    no_login: int
    bypassed: int
    banned: int
    overloaded_routers: int


@dataclass(frozen=True, slots=True)
class SessionOverview:
    sessions: list[LiveSession]
    summary: SessionSummary
    errors: list[RouterError]
    fetched_at: datetime


@dataclass(frozen=True, slots=True)
class SessionActionResult:
    action: str
    mac: str
    device_id: int
    host_ip: str
    state: str
    message: str
    kicked: bool = False
    radius_rows_deleted: int = 0


# --------------------------------------------------------------------------- #
# Internal draft used while merging the three router menus
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class _Draft:
    mac: str
    ip: str | None = None
    hostname: str | None = None
    username: str | None = None
    connected: str | None = None
    bytes_in: int = 0
    bytes_out: int = 0
    state: str = CONNECTED
    active_id: str | None = None
    binding_id: str | None = None
    comment: str | None = None


class SessionService:
    """Reads all ACTIVE routers and executes the four admin actions."""

    def __init__(
        self,
        *,
        devices: DeviceRepository,
        vouchers: SessionRepository,
        adapters: SessionAdapterFactory,
        max_idle_seconds: int = 300,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._devices = devices
        self._vouchers = vouchers
        self._adapters = adapters
        # A DHCP lease keeps status=bound long after the device leaves, so a
        # lease only counts as "present" while its `last-seen` age is below
        # this. Same budget the UI uses for idle users.
        self._max_idle_seconds = max(0, int(max_idle_seconds))
        self._clock = clock

    # ---------------------------------------------------------------- reads --
    def list(self) -> SessionOverview:
        devices = self._active_devices()
        sessions: list[LiveSession] = []
        errors: list[RouterError] = []

        for device in devices:
            adapter = self._adapters(device)
            try:
                adapter.open()
                snapshot = adapter.snapshot()
            except DeviceError as exc:
                errors.append(
                    RouterError(
                        device_id=_device_id(device),
                        host_ip=device.host_ip,
                        message=str(exc),
                    )
                )
                continue
            finally:
                adapter.close()

            sessions.extend(self._build(device, snapshot))

        sessions.sort(key=lambda item: item.sort_key)
        return SessionOverview(
            sessions=sessions,
            summary=_summarise(sessions, devices),
            errors=errors,
            fetched_at=self._clock(),
        )

    # -------------------------------------------------------------- actions --
    def kick(self, mac: str, device_id: int | None = None) -> SessionActionResult:
        canonical = self._canonical(mac)

        def action(
            device: Device, adapter: SessionRouterPort, session: LiveSession
        ) -> SessionActionResult:
            if not session.active_id:
                raise NoActiveSession(
                    "That device is connected but has no hotspot login to kick."
                )
            adapter.kick(session.active_id)
            if _active_row(adapter.snapshot(), canonical) is not None:
                raise SessionActionNotConfirmed(
                    "The router still lists the session after the kick out."
                )
            return SessionActionResult(
                action="kickout",
                mac=canonical,
                device_id=_device_id(device),
                host_ip=device.host_ip,
                state=CONNECTED,
                message="Session disconnected on the router.",
                kicked=True,
            )

        return self._act(canonical, device_id, action)

    def reset(self, mac: str, device_id: int | None = None) -> SessionActionResult:
        canonical = self._canonical(mac)

        def action(
            device: Device, adapter: SessionRouterPort, session: LiveSession
        ) -> SessionActionResult:
            voucher = self._vouchers.find_voucher_by_mac(canonical)
            deleted = 0
            if voucher is not None:
                deleted = self._vouchers.delete_radius_credentials(
                    voucher.hidden_username
                )

            kicked = False
            if session.active_id:
                adapter.kick(session.active_id)
                if _active_row(adapter.snapshot(), canonical) is not None:
                    raise SessionActionNotConfirmed(
                        "The router still lists the session after the reset."
                    )
                kicked = True

            return SessionActionResult(
                action="reset",
                mac=canonical,
                device_id=_device_id(device),
                host_ip=device.host_ip,
                state=CONNECTED,
                message=(
                    "RADIUS credentials cleared; the device must redeem a new "
                    "voucher."
                ),
                kicked=kicked,
                radius_rows_deleted=deleted,
            )

        return self._act(canonical, device_id, action)

    def bypass(self, mac: str, device_id: int | None = None) -> SessionActionResult:
        return self._set_binding(mac, BINDING_BYPASSED, BYPASSED, device_id)

    def ban(self, mac: str, device_id: int | None = None) -> SessionActionResult:
        return self._set_binding(mac, BINDING_BLOCKED, BANNED, device_id)

    # ---------------------------------------------------------------- helper --
    def _set_binding(
        self,
        mac: str,
        binding_type: str,
        state: str,
        device_id: int | None,
    ) -> SessionActionResult:
        canonical = self._canonical(mac)

        def action(
            device: Device, adapter: SessionRouterPort, session: LiveSession
        ) -> SessionActionResult:
            adapter.set_binding(canonical, binding_type)
            snapshot = adapter.snapshot()
            binding = _binding_row(snapshot, canonical)
            actual = _text(binding.get("type")).lower() if binding else None
            if actual != binding_type:
                raise SessionActionNotConfirmed(
                    "The router did not keep the requested ip-binding."
                )

            kicked = False
            if state == BANNED and session.active_id:
                # A ban has to bite immediately: drop the live login too.
                adapter.kick(session.active_id)
                if _active_row(adapter.snapshot(), canonical) is not None:
                    raise SessionActionNotConfirmed(
                        "The device was banned but its live session survived."
                    )
                kicked = True

            return SessionActionResult(
                action="bypass" if state == BYPASSED else "ban",
                mac=canonical,
                device_id=_device_id(device),
                host_ip=device.host_ip,
                state=state,
                message=(
                    "Device is now bypassed on the router."
                    if state == BYPASSED
                    else "Device is now blocked on the router and was disconnected."
                ),
                kicked=kicked,
            )

        return self._act(canonical, device_id, action)

    def _act(
        self,
        canonical: str,
        device_id: int | None,
        action: Callable[
            [Device, SessionRouterPort, LiveSession], SessionActionResult
        ],
    ) -> SessionActionResult:
        errors: list[str] = []
        for device in self._candidate_devices(device_id):
            adapter = self._adapters(device)
            try:
                adapter.open()
                snapshot = adapter.snapshot()
                session = _find(self._build(device, snapshot), canonical)
                if session is None:
                    continue
                return action(device, adapter, session)
            except DeviceError as exc:
                errors.append(f"{device.host_ip}: {exc}")
                if device_id is not None:
                    break
            finally:
                adapter.close()

        if errors:
            raise SessionActionFailed("; ".join(errors))
        raise SessionNotFound()

    def _candidate_devices(self, device_id: int | None) -> list[Device]:
        # Never search every router in the fleet for a MAC: callers must name
        # the router they observed the session on. This blocks global
        # cross-branch kicks by MAC alone.
        if device_id is None:
            raise SessionNotFound(
                "A specific router device_id is required for session actions."
            )
        device = self._devices.get(device_id)
        if device is None:
            raise SessionNotFound("That router is not registered.")
        return [device]

    def _active_devices(self) -> list[Device]:
        items, _ = self._devices.list(
            branch_id=None,
            status=DEVICE_ACTIVE,
            search=None,
            offset=0,
            limit=_DEVICE_PAGE_LIMIT,
        )
        return items

    def _build(
        self, device: Device, snapshot: RouterSnapshot
    ) -> list[LiveSession]:
        drafts: dict[str, _Draft] = {}

        # 1) ip-bindings: bypassed entries are real visible devices, including
        #    address-only infrastructure rules (no MAC). Blocked bindings only
        #    decorate a device that is physically present.
        bindings_by_mac: dict[str, _Draft] = {}
        address_bypasses: list[_Draft] = []
        for row in snapshot.bindings:
            mac = normalise_mac(_text(row.get("mac-address")))
            binding_type = (_text(row.get("type")) or "").lower()
            if binding_type not in (BINDING_BYPASSED, BINDING_BLOCKED):
                continue
            ip = _text(row.get("address")) or None
            comment = _text(row.get("comment")) or None
            state = BYPASSED if binding_type == BINDING_BYPASSED else BANNED
            binding_id = _text(row.get(".id")) or None
            if mac is not None:
                bindings_by_mac[mac] = _Draft(
                    mac=mac,
                    ip=ip,
                    state=state,
                    binding_id=binding_id,
                    comment=comment,
                )
            elif binding_type == BINDING_BYPASSED and ip:
                address_bypasses.append(
                    _Draft(
                        mac="",
                        ip=ip,
                        state=BYPASSED,
                        binding_id=binding_id,
                        comment=comment,
                        hostname=_infra_device_name(comment),
                    )
                )

        # 2) active hotspot sessions: logged in.
        for row in snapshot.active_sessions:
            mac = normalise_mac(_text(row.get("mac-address")))
            if mac is None:
                continue
            bytes_in = _as_int(row.get("bytes-in"))
            bytes_out = _as_int(row.get("bytes-out"))
            draft = drafts.setdefault(mac, _Draft(mac=mac))
            draft.active_id = _text(row.get(".id")) or draft.active_id
            draft.username = _text(row.get("user")) or draft.username
            draft.connected = _text(row.get("uptime")) or draft.connected
            draft.bytes_in = bytes_in
            draft.bytes_out = bytes_out
            draft.ip = _text(row.get("address")) or draft.ip
            if draft.state not in (BYPASSED, BANNED):
                draft.state = ACTIVE if (bytes_in + bytes_out) > 0 else IDLE

        # 3) DHCP leases: physically connected, no hotspot login yet.
        for row in snapshot.leases:
            mac = normalise_mac(_text(row.get("mac-address")))
            if mac is None:
                continue
            status = (_text(row.get("status")) or "bound").lower()
            if status != "bound":
                continue
            # `bound` survives the device leaving (until the lease expires), so
            # it is not evidence of presence. `last-seen` is the age of the
            # last contact - the only honest signal RouterOS gives us here.
            age = _duration_seconds(_text(row.get("last-seen")))
            if age is None or age > self._max_idle_seconds:
                continue
            draft = drafts.setdefault(mac, _Draft(mac=mac))
            if draft.ip is None:
                draft.ip = _text(row.get("address"))
            if draft.hostname is None:
                draft.hostname = _text(row.get("host-name"))
            if draft.connected is None:
                draft.connected = _text(row.get("last-seen"))

        # 4) Overlay bypassed/blocked MAC bindings. A bypassed binding is
        #    itself a visible device; a blocked binding still needs presence.
        for mac, binding in bindings_by_mac.items():
            draft = drafts.get(mac)
            if draft is None:
                if binding.state != BYPASSED:
                    continue
                draft = _Draft(mac=mac)
                drafts[mac] = draft
            draft.state = binding.state
            draft.binding_id = binding.binding_id
            if draft.ip is None:
                draft.ip = binding.ip
            if binding.comment:
                draft.comment = binding.comment
                name = _infra_device_name(binding.comment)
                if name and draft.hostname is None:
                    draft.hostname = name

        # 5) Address-only bypassed bindings (infrastructure hardware). Merge
        #    with a live/lease draft on the same IP, otherwise emit a row.
        for binding in address_bypasses:
            target = next(
                (
                    draft
                    for draft in drafts.values()
                    if draft.ip and draft.ip == binding.ip
                ),
                None,
            )
            if target is not None:
                target.state = BYPASSED
                target.binding_id = binding.binding_id
                if binding.comment:
                    target.comment = binding.comment
                if target.hostname is None and binding.hostname:
                    target.hostname = binding.hostname
                continue
            key = f"ip:{binding.ip}"
            if key not in drafts:
                drafts[key] = binding

        if not drafts:
            return []

        lookup_macs = [draft.mac for draft in drafts.values() if draft.mac]
        lookups = (
            self._vouchers.find_vouchers_by_macs(lookup_macs)
            if lookup_macs
            else {}
        )
        now = self._clock()
        sessions: list[LiveSession] = []
        for _key, draft in drafts.items():
            mac = draft.mac
            lookup = lookups.get(mac) if mac else None
            allowance = _allowance_seconds(
                lookup.duration if lookup else None,
                lookup.billing_cycle if lookup else None,
            )
            used_seconds = (lookup.used_seconds if lookup else 0) or 0
            if draft.state in (ACTIVE, IDLE):
                used_seconds += _duration_seconds(_text(draft.connected)) or 0
            # One voucher usage calculation for every surface (Live Sessions
            # table, Session Details modal, FUP/expiry sweeps).
            data_used_in, data_used_out = _data_used_bytes(lookup, draft)
            # Single remaining-time calculation for every surface: the smaller
            # of the usage allowance left and the hard-expiry deadline left.
            remaining = _remaining_seconds(
                allowance=allowance,
                used_seconds=used_seconds,
                expires_at=lookup.expires_at if lookup else None,
                now=now,
            )
            sessions.append(
                LiveSession(
                    mac=mac,
                    device_id=_device_id(device),
                    host_ip=device.host_ip,
                    branch_name=device.branch_name,
                    branch_id=device.branch_id,
                    ip=draft.ip,
                    hostname=draft.hostname,
                    username=draft.username,
                    comment=draft.comment,
                    connected=draft.connected,
                    bytes_in=draft.bytes_in,
                    bytes_out=draft.bytes_out,
                    state=draft.state,
                    plan_id=lookup.plan_id if lookup else None,
                    plan_name=lookup.plan_name if lookup else None,
                    voucher_code=lookup.code if lookup else None,
                    expires_at=lookup.expires_at if lookup else None,
                    active_id=draft.active_id,
                    binding_id=draft.binding_id,
                    duration=lookup.duration if lookup else None,
                    billing_cycle=lookup.billing_cycle if lookup else None,
                    expiry_days=lookup.expiry_days if lookup else None,
                    allowance_seconds=allowance,
                    remaining_seconds=remaining,
                    total_bytes_in=data_used_in,
                    total_bytes_out=data_used_out,
                    data_limit_gb=(
                        lookup.data_limit_gb if lookup else None
                    ),
                    fup_enabled=lookup.fup_enabled if lookup else False,
                    fup_throttled_at=(
                        lookup.fup_throttled_at if lookup else None
                    ),
                )
            )
        sessions.sort(key=lambda item: item.sort_key)
        return sessions

    @staticmethod
    def _canonical(mac: str) -> str:
        canonical = normalise_mac(mac)
        if canonical is None:
            raise InvalidMac()
        return canonical


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def _summarise(
    sessions: Sequence[LiveSession], devices: Sequence[Device]
) -> SessionSummary:
    active = sum(1 for item in sessions if item.state == ACTIVE)
    idle = sum(1 for item in sessions if item.state == IDLE)
    no_login = sum(1 for item in sessions if item.state == CONNECTED)
    bypassed = sum(1 for item in sessions if item.state == BYPASSED)
    banned = sum(1 for item in sessions if item.state == BANNED)

    logged_in: dict[int, int] = {}
    for item in sessions:
        if item.state in _LOGGED_IN:
            logged_in[item.device_id] = logged_in.get(item.device_id, 0) + 1

    capacities = {_device_id(device): device.capacity for device in devices}
    overloaded = 0
    for device_id, count in logged_in.items():
        capacity = capacities.get(device_id)
        if capacity is not None and capacity > 0 and count >= capacity:
            overloaded += 1

    return SessionSummary(
        total_online=active + idle + no_login + bypassed,
        active=active,
        idle=idle,
        no_login=no_login,
        bypassed=bypassed,
        banned=banned,
        overloaded_routers=overloaded,
    )


def _allowance_seconds(
    duration: int | None, billing_cycle: str | None
) -> int | None:
    if not duration:
        return None
    unit = 1 if str(billing_cycle or "HOURS").upper() == "HOURS" else 24
    return int(duration) * unit * 3600


def _data_used_bytes(
    lookup: VoucherLookup | None, draft: _Draft
) -> tuple[int, int]:
    """The voucher's data usage as (upload, download) bytes.

    Single source of truth for every byte figure the UI shows (Live Sessions
    table, Session Details modal) and for the sweeps that compare against the
    data cap:

    * completed sessions come from RADIUS accounting - `VoucherLookup` already
      sums only `radacct` rows with `acctstoptime IS NOT NULL`, so the row of
      the connection that is still open is never included;
    * the current connection comes from the router's `/ip/hotspot/active`
      counters (`bytes-in` = received from the client = upload,
      `bytes-out` = sent to the client = download).

    The two sets are disjoint, so adding them can not double count a byte, and
    it works when the device is offline too (the live counters are then zero).
    """
    if lookup is None:
        return 0, 0
    snapshot = lookup.usage_snapshot
    if snapshot is not None:
        live_by_mac: dict[str, tuple[int, int]] = {}
        if draft.state in (ACTIVE, IDLE):
            live_by_mac[draft.mac] = (
                max(0, int(draft.bytes_in or 0)),
                max(0, int(draft.bytes_out or 0)),
            )
        totals = usage_totals(
            snapshot,
            current_mac=draft.mac,
            live_by_mac=live_by_mac,
        )
        return totals.bytes_in, totals.bytes_out
    # Legacy fallback for lookups built without a canonical snapshot.
    closed_in = int(lookup.used_bytes_in or 0)
    closed_out = int(lookup.used_bytes_out or 0)
    open_in = int(lookup.open_bytes_in or 0)
    open_out = int(lookup.open_bytes_out or 0)
    live_in = 0
    live_out = 0
    if draft.state in (ACTIVE, IDLE):
        live_in = max(0, int(draft.bytes_in or 0))
        live_out = max(0, int(draft.bytes_out or 0))
    # Same formula as the customer /status page: the router counters and the
    # open interim row describe the same session, so never sum them - take the
    # max per direction so neither source's lag under-reports usage.
    add_in, add_out = current_session_bytes(
        open_in=open_in,
        open_out=open_out,
        live_in=live_in,
        live_out=live_out,
    )
    return closed_in + add_in, closed_out + add_out


def _remaining_seconds(
    *,
    allowance: int | None,
    used_seconds: int,
    expires_at: datetime | None,
    now: datetime,
) -> int | None:
    """Seconds left on a voucher, clamped at zero.

    A voucher dies at whichever limit is reached first: its connected-time
    allowance or its hard expiry timestamp. Both the Live Sessions table and
    the Session Details modal read this value.
    """
    limits: list[int] = []
    if allowance:
        limits.append(max(0, int(allowance) - int(used_seconds)))
    if expires_at is not None:
        limits.append(max(0, int((expires_at - now).total_seconds())))
    return min(limits) if limits else None


def _find(sessions: Sequence[LiveSession], mac: str) -> LiveSession | None:
    for item in sessions:
        if item.mac == mac:
            return item
    return None


def _active_row(snapshot: RouterSnapshot, mac: str) -> dict[str, Any] | None:
    for row in snapshot.active_sessions:
        if normalise_mac(_text(row.get("mac-address"))) == mac:
            return row
    return None


def _binding_row(snapshot: RouterSnapshot, mac: str) -> dict[str, Any] | None:
    for row in snapshot.bindings:
        if normalise_mac(_text(row.get("mac-address"))) == mac:
            return row
    return None


def _device_id(device: Device) -> int:
    return int(device.id or 0)


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _infra_device_name(comment: str | None) -> str | None:
    raw = str(comment or "").strip()
    prefix = "hotspot.kubifa-infra:"
    if not raw.startswith(prefix):
        return None
    parts = raw[len(prefix) :].split(":", 1)
    if len(parts) != 2:
        return None
    name = parts[1].strip()
    return name or None


def _as_int(value: Any) -> int:
    if value is None:
        return 0
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        try:
            return max(0, int(float(str(value).strip())))
        except (TypeError, ValueError):
            return 0


# RouterOS durations: "42s ago", "1h22m2s ago", "2d3h", "1w2d03:04:05",
# "never". Returns None when the value carries no usable age.
_DURATION_PARTS: Final = (
    (re.compile(r"(\d+)w"), 7 * 24 * 3600),
    (re.compile(r"(\d+)d"), 24 * 3600),
    (re.compile(r"(\d+)h"), 3600),
    (re.compile(r"(\d+)m(?!s)"), 60),
    (re.compile(r"(\d+)s"), 1),
)
_HHMMSS = re.compile(r"(\d+):(\d{2}):(\d{2})")


def _duration_seconds(value: str) -> int | None:
    """Age encoded in a RouterOS duration string, in seconds.

    `last-seen` is exactly this: how long ago the router last saw the device.
    "never" / empty / unparsable all mean "unknown", which is treated as
    "not present" by the caller.
    """
    text = (value or "").strip().lower()
    if text.endswith("ago"):
        text = text[: -len("ago")].strip()
    if not text or text in {"never", "-", "unknown"}:
        return None

    total = 0
    matched = False
    for pattern, factor in _DURATION_PARTS:
        found = pattern.search(text)
        if found is not None:
            total += int(found.group(1)) * factor
            matched = True

    clock = _HHMMSS.search(text)
    if clock is not None:
        total += (
            int(clock.group(1)) * 3600
            + int(clock.group(2)) * 60
            + int(clock.group(3))
        )
        matched = True

    return total if matched else None
