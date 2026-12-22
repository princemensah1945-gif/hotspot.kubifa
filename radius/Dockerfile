# =============================================================================
# FreeRADIUS image for hotspot.kubifa - configuration baked in.
#
# Development uses the stock image + bind mounts (hot config reload);
# production builds this image so docker-compose.prod.yml needs zero bind
# mounts.
#
# The base image is the upstream project image, pinned to an exact version.
# =============================================================================
FROM freeradius/freeradius-server:3.2.10

LABEL org.opencontainers.image.title="hotspot.kubifa-radius" \
      org.opencontainers.image.description="hotspot.kubifa FreeRADIUS 3 (SQL-backed)" \
      org.opencontainers.image.vendor="hotspot.kubifa"

# Clients (NAS) + SQL module + virtual servers.
COPY clients.conf /etc/freeradius/clients.conf
# The base image has mods-available/sql but no mods-enabled/sql symlink, so
# install the module straight into mods-enabled/ to guarantee it loads.
COPY mods-enabled/sql /etc/freeradius/mods-enabled/sql
COPY sites-enabled/default /etc/freeradius/sites-available/default
COPY sites-enabled/status /etc/freeradius/sites-enabled/status

# Accounting detail journal + logs survive container restarts.
RUN mkdir -p /var/log/freeradius/radacct \
 && chmod -R 0750 /var/log/freeradius

# No ports are EXPOSEd to the host by design; 1812/1813 are only reachable on
# the compose network. Uncomment for documentation purposes only.
# EXPOSE 1812/udp 1813/udp

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=10 \
  CMD printf 'Message-Authenticator = 0x00\n' | radclient -x -r 1 -t 3 127.0.0.1:18121 status "$RADIUS_SHARED_SECRET" > /dev/null 2>&1 || exit 1
