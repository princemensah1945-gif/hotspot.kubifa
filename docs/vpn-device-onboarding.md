# VPN → Device onboarding (production runbook)

Production routers sit behind CGNAT, so the platform cannot reach them until a
WireGuard tunnel exists. The order is therefore **VPN first, device second**:

```
VPN peer (hub allocates 10.100.0.x)  →  router configured on site  →  handshake
        →  device registered on that tunnel IP  →  bind  →  RADIUS / health
```

The lab (router on the LAN) can still use the old order — see
[Device-first (lab)](#device-first-lab).

---

## 1. Prerequisites (once per deployment)

| Setting | Production value |
|---|---|
| `WG_HUB_ENDPOINT_HOST` / `WG_HOST` | VPS public IP or DNS (not `192.168.x.x`) |
| `WG_HUB_ENDPOINT_PORT` | `51820` — must be open **UDP** on the VPS firewall |
| `WG_HUB_PUBLIC_KEY` | Hub key from wg-easy (copied into every spoke) |
| `WG_VPN_SUBNET` | `10.100.0.0/24` (hub = `.1`, routers from `.2`) |
| `RADIUS_SERVER_IP` | `10.100.0.1` — the hub address on the tunnel |
| `RADIUS_SECRET` | Same value the NAS row will use |

Cloudflare Tunnel only proxies HTTP; it cannot carry WireGuard. Routers dial the
VPS directly.

---

## 2. VPN-first flow (the production path)

### Step 1 — Create the tunnel (no router needed yet)

The **branch always exists first** — it owns the router — so the dialog is
seeded from it: pick the branch, and the router name is filled in for you.

**Admin UI:** Branches → *(the branch must already be there: New branch)*, then
VPN → ⋮ (table menu) → **New tunnel (VPN first)** → choose the **Branch** →
**Create tunnel**.

| Field | Value | Notes |
|---|---|---|
| Branch | `kubifa-elubo` | dropdown of existing branches (required) |
| Router name | `kubifa-elubo` | auto-filled from the branch, editable when one branch has several routers |

Example result shown immediately in the dialog:

```
Tunnel address     10.100.0.17/24
Device             not bound yet
Router public key  0hbV8I/E8e+D1lD9ydLHDI3ifc5qLxap6DvVGWP7OQ4=
```

API equivalent (the name is the only input the API needs):

```http
POST /api/v1/vpn/peers
{ "router_name": "kubifa-elubo" }
→ 201 { "id": 12, "device_id": null, "status": "PENDING", "vpn_ip": "10.100.0.17", ... }
```

Nothing is sent to the router: there is nothing to send it to yet.

### Step 2 — Configure the router on site

In the same dialog pick the **RouterOS** tab → **Copy**, then in WinBox open
**New Terminal** on the router and paste. The script always contains the
cleanup block first, because a router that was onboarded before (or whose hub
was re-created) still holds an **old** `wg-cloud` whose private key the hub no
longer knows — that is the classic “waited 30s, still Never”.

1. Remove whatever is already on the router (safe when nothing exists). Each
   line uses an **absolute** menu path for both `find` and `remove` — a bare
   `[find …]` inside `do={ }` is evaluated in the terminal's current menu (root
   when pasting) and would silently remove nothing:

```
:foreach p in=[/interface/wireguard/peers/find where comment="hotspot.kubifa-vpn"] do={ /interface/wireguard/peers/remove $p }
:foreach p in=[/interface/wireguard/peers/find where interface="wg-cloud"] do={ /interface/wireguard/peers/remove $p }
:foreach a in=[/ip/address/find where interface="wg-cloud"] do={ /ip/address/remove $a }
:foreach r in=[/ip/firewall/filter/find where comment="hotspot.kubifa-vpn"] do={ /ip/firewall/filter/remove $r }
:foreach i in=[/interface/wireguard/find where name="wg-cloud"] do={ /interface/wireguard/remove $i }
```

2. Add the interface, the hub as peer, the tunnel address and the forward rule:

```
/interface/wireguard/add name=wg-cloud listen-port=13231 private-key="…"
/interface/wireguard/peers/add interface=wg-cloud public-key="<hub>" endpoint-address=<VPS> \
    endpoint-port=51820 allowed-address=10.100.0.0/24 persistent-keepalive=25s \
    preshared-key="…" comment=hotspot.kubifa-vpn
/ip/address/add address=10.100.0.17/24 interface=wg-cloud
/ip/firewall/filter/add chain=forward action=accept in-interface=wg-cloud comment=hotspot.kubifa-vpn
```

3. Verify — the public key must match the one shown in the dialog:

```
/interface/wireguard/print        # public-key == "Router public key" from the dialog
/interface/wireguard/peers/print  # last-handshake within ~25s
/ip/address/print                 # 10.100.0.17/24 on wg-cloud
```

The script is **self-cleaning**: it deletes an existing `wg-cloud` (and its
addresses + `hotspot.kubifa-vpn` firewall rules) before adding the new one, so pasting it
again always converges on the keys shown in the dialog. Other platforms: switch
to the **wg-quick** tab for a `.conf` file.

> The script can be reopened at any time (VPN → 🔧 on the row): the private key
> is read back from the hub, never stored by us. A factory-reset router can be
> re-onboarded without deleting the peer.

### Step 3 — Wait for the handshake

The VPN table polls every 15 s. Expected row:

```
kubifa-elubo   device: not bound   10.100.0.17   CONNECTED   8s ago
```

Still `PENDING`/no handshake? See [Troubleshooting](#troubleshooting).

### Step 4 — Register the device **with the tunnel address**

**Admin UI:** Devices → **Add device**.

| Field | Value | Why |
|---|---|---|
| Host IP | `10.100.0.17` | the peer's tunnel address — the only reachable one |
| API user / password | the router's API user | needs `address=10.100.0.0/24` ACL |
| API port | `8728` (binary) or `80` (REST) | matches the protocol selected |
| Branch / capacity | as usual | drives dashboards and plan stock |

The 7-step health gate should pass during creation, because the tunnel is up.

### Step 5 — Bind the tunnel to the device

**Admin UI:** VPN → 🔧 (**Set up**) on the row → **Bind device**.

The backend looks for the device registered on `10.100.0.17` and attaches it:

```http
POST /api/v1/vpn/peers/12/bind
{}                     # device_id optional: auto-matched on the VPN IP
→ 200 { "id": 12, "device_id": 34, "status": "CONNECTED", ... }
```

After this the row shows `device #34` and the tunnel stops being `PENDING`.

Why it matters:

- VPN health alerts are only raised for **bound** tunnels (a pending peer is
  not an incident — the installer may still be on site).
- Deleting the tunnel later also removes `wg-cloud` from that device.
- The dashboard reconciles VPN peers with devices by `device_id`.

### Step 6 — RADIUS + hotspot

RADIUS → pick the device → **Apply** (writes `radcheck`/`nas` for
`10.100.0.17`), then confirm a client authenticates and appears in Sessions.

---

## 3. Device-first (lab)

When the router is reachable **before** the tunnel (LAN testing, port-forward,
public IP), keep the old order:

1. Devices → Add device with the LAN/public IP.
2. VPN → ⋮ → **Provision now** → choose the router → the platform logs in over
   REST and configures `wg-cloud` itself.
3. Update the device's host IP to the assigned `vpn_ip` afterwards (or keep using
   the reachable address if the tunnel is only for management).

Same endpoint, different body:

```http
POST /api/v1/vpn/peers
{ "device_id": 34, "router_name": "kubifa-elubo" }
```

---

## 4. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Status stays `UNKNOWN`, handshake "Never" | Router never dialled: check `endpoint-address`/port, UDP 51820 open, PSK copied exactly |
| Handshake "Never" although the router shows the peer | **Stale `wg-cloud`**: the interface still holds an OLD private key, so the hub sees a public key it does not know and drops every packet. See below |
| Handshake ok, API fails | API user missing `address=10.100.0.0/24`, or the firewall rule for `wg-cloud` was skipped |
| Router says **"RADIUS server is not responding"** after a voucher is accepted | FreeRADIUS refuses the router as an *unknown client* (silence = timeout). `read_clients = yes` loads the `nas` table only at startup, so a device registered later is unknown until a reload. Fixed by the `hotspot.kubifa_vpn_routers` client (10.100.0.0/24) in `radius/clients.conf`. Verify with `docker compose exec freeradius tail /var/log/freeradius/radius.log` — it must not show `Ignoring request … from unknown client 10.100.0.x` |
| Bind → "No device is registered on 10.100.0.17" | Step 4 skipped, or the host IP was typed differently (`10.100.0.17` ≠ `10.100.0.017`) |
| Bind → "… already bound to another device" | Tunnel is already attached; remove the duplicate instead of re-binding |
| Create → "Set WG_HUB_PUBLIC_KEY and WG_HUB_ENDPOINT_HOST" | Env not filled — the script would be unusable |
| Create → "The WireGuard hub is unreachable" | `WG_HUB_URL` / `WG_HUB_PASSWORD` wrong, or wg-easy is not running (`--profile vpn`) |
| Config → "The hub did not expose the private key" | wg-easy build hides secrets: delete the tunnel and create it again |
| `vpn_peers.device_id` NOT NULL error | Old database: run `ALTER TABLE vpn_peers MODIFY device_id BIGINT NULL;` |

Removing a tunnel is best-effort on both sides: the hub client is deleted, and
the router is cleaned only if it is reachable (otherwise remove `wg-cloud` by
hand).

---

## 5. Re-onboarding a router that already has `wg-cloud`

This is the classic "waited 30s, still Never" case — it happens whenever the hub
is re-created (`docker compose down -v`) or a second tunnel is created for the
same router while an older one is still configured on it.

What you see:

```
# Router
/interface/wireguard/peers/print
0 wg-cloud  <hub public key>  192.168.0.129  51820     # looks fine

# Hub (server side)
wg show wg0
peer: 0hbV8I/E8e+D1lD9ydLHDI3ifc5qLxap6DvVGWP7OQ4=     # the NEW client
  allowed ips: 10.100.0.3/32
  (no endpoint, no handshake)                          # never received a packet
```

The router's *peer* row is correct, but the router's **interface private key**
is the old one, so the public key the hub receives is unknown to it.

Confirm it in one command:

```
/interface/wireguard/print
# public-key here  !=  "Router public key" shown in the VPN dialog  →  stale key
```

Fix — paste the script again (it now cleans up first), or by hand:

```
:foreach p in=[/interface/wireguard/peers/find where comment="hotspot.kubifa-vpn"] do={ /interface/wireguard/peers/remove $p }
:foreach p in=[/interface/wireguard/peers/find where interface="wg-cloud"] do={ /interface/wireguard/peers/remove $p }
:foreach a in=[/ip/address/find where interface="wg-cloud"] do={ /ip/address/remove $a }
:foreach r in=[/ip/firewall/filter/find where comment="hotspot.kubifa-vpn"] do={ /ip/firewall/filter/remove $r }
:foreach i in=[/interface/wireguard/find where name="wg-cloud"] do={ /interface/wireguard/remove $i }
```

Then re-paste the script and wait ~30 s. Sanity checks:

```
/interface/wireguard/print         # public-key matches the dialog
/interface/wireguard/peers/print   # last-handshake fills in
```

If the key matches but there is still no handshake, the problem is reachability:
`/ping <endpoint-address>` from the router, UDP 51820 open on the hub host, and
the endpoint must be an address the router can actually route to (a LAN IP only
works in the lab).
