"""Shared byte-usage math for every surface that shows customer data usage.

Both the customer `/status` page (`GetCustomerSessionHandler`) and the admin
Live Sessions table (`_data_used_bytes`) must agree byte-for-byte:

* completed sessions come from RADIUS accounting (`acctstoptime NOT NULL`);
* the current connection's bytes come from the router's live counters *and*
  its still-open accounting row — the router counters can lag behind the last
  interim accounting update, so take the larger of the two per direction.
"""

from __future__ import annotations


def current_session_bytes(
    *,
    open_in: int = 0,
    open_out: int = 0,
    live_in: int = 0,
    live_out: int = 0,
) -> tuple[int, int]:
    """(upload, download) bytes for the current connection.

    RouterOS `/ip/hotspot/active` counters and the open `radacct` interim row
    describe the *same* session, so they must never be summed - take the max
    per direction so neither source's lag can under-report usage.
    """
    upload = max(max(0, int(open_in or 0)), max(0, int(live_in or 0)))
    download = max(max(0, int(open_out or 0)), max(0, int(live_out or 0)))
    return upload, download


def total_usage_bytes(
    *,
    closed_in: int = 0,
    closed_out: int = 0,
    open_in: int = 0,
    open_out: int = 0,
    live_in: int = 0,
    live_out: int = 0,
    other_open_in: int = 0,
    other_open_out: int = 0,
) -> tuple[int, int]:
    """Total (upload, download) for a voucher.

    completed accounting + other devices' open accounting + the current
    connection's max(open row, router counters).
    """
    current_in, current_out = current_session_bytes(
        open_in=open_in,
        open_out=open_out,
        live_in=live_in,
        live_out=live_out,
    )
    upload = max(0, int(closed_in or 0)) + current_in + max(
        0, int(other_open_in or 0)
    )
    download = max(0, int(closed_out or 0)) + current_out + max(
        0, int(other_open_out or 0)
    )
    return upload, download
