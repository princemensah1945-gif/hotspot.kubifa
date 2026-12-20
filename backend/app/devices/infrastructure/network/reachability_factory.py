"""Reachability-aware adapter factory.

Centralises the rule "a live call decides the device status": every handler that
opens a MikroTik session gets its adapter from this factory, so a connect
failure anywhere (overview, interfaces, sessions, logs, backups, templates)
writes `UNREACHABLE` + `last_check`, and a successful connect writes `ACTIVE`.

Without this, a router that is powered off kept showing the `ACTIVE` verdict of a
probe that ran hours earlier.
"""

from __future__ import annotations

from typing import Any, Callable

from app.devices.domain.entities.device import Device
from app.devices.domain.exceptions import DeviceError
from app.devices.domain.services.device_status_writer import DeviceStatusWriter
from app.devices.infrastructure.network.mikrotik_adapter import (
    MikroTikAdapterFactory,
    MikroTikPort,
)
from app.shared.clock import utcnow


class ReachabilityAwareAdapter:
    """Delegating adapter that reports the outcome of `open()`.

    Reads are forwarded untouched (`__getattr__`); only connecting is a
    reachability signal, because a router that drops mid-session already raises
    `DeviceConnectError` from those same forwards.
    """

    def __init__(
        self,
        inner: Any,
        *,
        device_id: int,
        recorder: DeviceStatusWriter,
        clock: Callable[[], Any] = utcnow,
    ) -> None:
        self._inner = inner
        self._device_id = device_id
        self._recorder = recorder
        self._clock = clock

    def open(self) -> None:
        try:
            self._inner.open()
        except DeviceError:
            self._safe(lambda: self._recorder.mark_unreachable(self._device_id, self._clock()))
            raise
        self._safe(lambda: self._recorder.mark_reachable(self._device_id, self._clock()))

    def close(self) -> None:
        self._inner.close()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @staticmethod
    def _safe(action: Callable[[], None]) -> None:
        # Telemetry must never turn a working call into a failure.
        try:
            action()
        except Exception:  # noqa: BLE001 - status write is best effort
            pass


class ReachabilityAwareFactory(MikroTikAdapterFactory):
    """A `MikroTikAdapterFactory` whose sessions report reachability."""

    def __init__(
        self,
        inner: MikroTikAdapterFactory,
        recorder: DeviceStatusWriter,
        *,
        clock: Callable[[], Any] = utcnow,
    ) -> None:
        self._inner = inner
        self._recorder = recorder
        self._clock = clock

    def __call__(self, device: Device) -> MikroTikPort:
        adapter = self._inner(device)
        if device.id is None:
            # Dry-run (test-connection): nothing to record yet.
            return adapter
        return ReachabilityAwareAdapter(
            adapter,
            device_id=device.id,
            recorder=self._recorder,
            clock=self._clock,
        )
