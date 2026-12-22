"""Device Management bounded context (hotspot.kubifa / KubifaHub).

A device is one MikroTik router registered to a branch. It owns its API
credentials, its RADIUS shared secret and the data the health gate discovers
about it. The RADIUS side of the device lives in the `nas` table (see
`domain.entities.nas_client`).
"""
