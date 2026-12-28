"""Compatibility helper for calling a voucher provisioner.

`remaining_bytes` was added to the provisioner contract so reconnects and
switches advertise the bytes still owed instead of the full plan cap. Legacy
provisioners (and test doubles) that predate the keyword keep working.
"""

from __future__ import annotations

import inspect
from typing import Any


def call_provision(provisioner: Any, /, **kwargs: Any) -> Any:
    if "remaining_bytes" in kwargs and not _accepts_keyword(
        provisioner.provision, "remaining_bytes"
    ):
        kwargs.pop("remaining_bytes", None)
    return provisioner.provision(**kwargs)


def _accepts_keyword(func: Any, name: str) -> bool:
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        # Builtins / opaque callables: let the call decide.
        return True
    for parameter in signature.parameters.values():
        if parameter.name == name:
            return True
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            return True
    return False
