/**
 * VPN API (`/api/v1/vpn`).
 *
 * Admin-only. The hub container is invisible from here: the API exposes only
 * the router's public key, its tunnel address and the observed handshake.
 *
 * Two onboarding paths share this module:
 *   * VPN-first  - `create()` then `config()` then `bind()` (production: the
 *                  router is behind NAT, so it is configured from a script).
 *   * device-first - `provision()` (lab / public IP: the router is reachable).
 */

import { ApiError, apiFetch } from '@/core/api/client'

export type VpnStatus = 'CONNECTED' | 'DISCONNECTED' | 'UNKNOWN' | 'PENDING'

export interface VpnPeer {
  id: number
  /** `null` while the tunnel is PENDING and no device owns it. */
  device_id: number | null
  router_name: string
  vpn_ip: string
  public_key: string
  hub_client_id: string
  status: VpnStatus
  last_handshake: string | null
  created_at: string | null
  updated_at: string | null
}

/** Everything an installer needs to configure the spoke router. */
export interface VpnPeerConfig {
  peer_id: number
  router_name: string
  vpn_ip: string
  subnet: string
  listen_port: number
  hub_endpoint_host: string
  hub_endpoint_port: number
  /** Key the router must present; a different one means a stale wg-cloud. */
  router_public_key: string
  routeros_script: string
  wireguard_conf: string
}

export interface ProvisionVpnInput {
  device_id: number
  router_name?: string
}

export const vpnService = {
  list(signal?: AbortSignal): Promise<VpnPeer[]> {
    return apiFetch<VpnPeer[]>('/vpn/peers', { signal })
  },

  /** VPN-first: hub allocates the keys/address, the router is untouched. */
  create(routerName: string): Promise<VpnPeer> {
    return apiFetch<VpnPeer>('/vpn/peers', {
      method: 'POST',
      body: { router_name: routerName },
    })
  },

  /** Device-first: the router is reachable now, so it is configured directly. */
  provision(input: ProvisionVpnInput): Promise<VpnPeer> {
    return apiFetch<VpnPeer>('/vpn/peers', { method: 'POST', body: input })
  },

  /** Router script / wg-quick conf (contains the tunnel's private key). */
  config(peerId: number): Promise<VpnPeerConfig> {
    return apiFetch<VpnPeerConfig>(`/vpn/peers/${peerId}/config`)
  },

  /** Attach the device registered on the peer's VPN IP (or an explicit one). */
  bind(peerId: number, deviceId?: number): Promise<VpnPeer> {
    return apiFetch<VpnPeer>(`/vpn/peers/${peerId}/bind`, {
      method: 'POST',
      body: deviceId === undefined ? {} : { device_id: deviceId },
    })
  },

  remove(peerId: number): Promise<null> {
    return apiFetch<null>(`/vpn/peers/${peerId}`, { method: 'DELETE' })
  },
}

/** Human-friendly error text for banners and the modal. */
export function vpnErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'The VPN request failed. Please try again.'
}

/** `AbCd…WxYz` - enough to identify a key without filling the row. */
export function truncateKey(publicKey: string): string {
  const key = (publicKey || '').trim()
  if (key.length <= 18) return key || '—'
  return `${key.slice(0, 10)}…${key.slice(-6)}`
}

/** `2 min ago` / `Never`, with the exact timestamp kept for the tooltip. */
export function relativeHandshake(value: string | null): string {
  if (!value) return 'Never'
  const stamp = new Date(value).getTime()
  if (Number.isNaN(stamp)) return 'Never'
  const seconds = Math.max(0, Math.floor((Date.now() - stamp) / 1000))
  if (seconds < 60) return `${seconds}s ago`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  return `${Math.floor(hours / 24)} d ago`
}
