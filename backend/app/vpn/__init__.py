"""VPN bounded context - WireGuard tunnels between MikroTik routers and the hub.

The hub is a dedicated container (wg-easy). This context never shells out to
`wg`: it talks HTTP to the container and REST to the routers.
"""
