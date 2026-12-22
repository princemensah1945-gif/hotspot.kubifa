# FreeRADIUS layer (hotspot.kubifa)

FreeRADIUS 3 runs in its own container and talks to **the same MySQL database
as the backend** (`MYSQL_DATABASE`, default `hotspot.kubifa`). This is the shared-database
pattern that makes voucher redemption + RADIUS writes transactional.

## What is mounted where

| Repo path | Container path | Why |
| --- | --- | --- |
| `clients.conf` | `/etc/freeradius/clients.conf` | NAS (MikroTik) list + loopback client |
| `mods-enabled/sql` | `/etc/freeradius/mods-available/sql` | SQL module pointing at the shared MySQL |
| `sites-enabled/default` | `/etc/freeradius/sites-available/default` | auth/acct virtual server wired to SQL |
| `sites-enabled/status` | `/etc/freeradius/sites-enabled/status` | loopback-only Status-Server for healthchecks |

The SQL module and the default site are mounted onto `mods-available/` and
`sites-available/` because the image's `mods-enabled/` and `sites-enabled/`
entries are **symlinks** into those directories. The repo keeps the familiar
`enabled` naming for readability; the mount target is the symlink's target.

Everything else (dictionary, policy.d, certs, mods-config queries) comes
unmodified from the pinned image `freeradius/freeradius-server:3.2.10`.

## Secrets

* `RADIUS_SHARED_SECRET` **must** come from the environment. It is read with
  FreeRADIUS' `$ENV{RADIUS_SHARED_SECRET}` expansion in `clients.conf` and in
  the status site - it is never written into a committed file. (FreeRADIUS 3
  config files use `$ENV{VAR}`; `${env:VAR}` is unlang xlat syntax and fails
  to parse in `radiusd.conf`.)
* `RADIUS_DB_USER` / `RADIUS_DB_PASSWORD` likewise come from the environment.
  That account can read/write the RADIUS tables only (never the hotspot.kubifa business
  tables, never root).
* In production, inject these from Docker secrets or a vault rather than a
  plain `.env` file. See `docker-compose.prod.yml`.

## Operational checks

```bash
# Status probe (exactly what the container healthcheck runs). radclient reads
# attributes from stdin - without an input line it sends nothing.
docker compose exec freeradius sh -c 'printf "Message-Authenticator = 0x00\n" | radclient -x -r 1 -t 3 127.0.0.1:18121 status "$RADIUS_SHARED_SECRET"'

# Authenticate a test user (acceptance criterion c)
docker compose exec freeradius sh -c 'echo "User-Name=hotspot.kubifatest,User-Password=hotspot.kubifapass" | radclient -x 127.0.0.1:1812 auth "$RADIUS_SHARED_SECRET"'

# Config sanity check without starting the server
docker compose run --rm --entrypoint freeradius freeradius -XC -d /etc/freeradius

# Verbose debug run (stops the service first)
make radius-debug
```

Expected successful auth output starts with
`Received Access-Accept Id ...`.

## Deliberate omissions (documented, not forgotten)

* **No `ports:` in any compose file.** The RADIUS container is reachable only
  on the internal `hotspot.kubifa_net` bridge. MikroTik devices must reach it through the
  PaaS reverse proxy or a site-to-site tunnel - never by publishing
  1812/1813 to the host.
* **EAP / MSCHAPv2** is not wired up. Enable the `eap` module and the
  `inner-tunnel` site when the hotspot auth method is confirmed.
* **`read_clients`** is `no`. Flip to `yes` when hotspot.kubifa starts writing the `nas`
  table, then delete the placeholder client.
* **No business logic**: no voucher, expiry-extension or bandwidth policies.
