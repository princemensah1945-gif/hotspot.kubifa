/**
 * "Set up tunnel" modal - the VPN-first onboarding flow.
 *
 * The production router sits behind NAT, so the platform cannot log into it.
 * Instead the hub allocates the keypair + tunnel address, this dialog shows the
 * RouterOS script to paste on the router, and once the router answers on its
 * tunnel address the admin binds the device — no second provisioning call.
 *
 * Opened with `peer = null` it starts at step 1 (create). Opened with an
 * existing peer it goes straight to the script, so a factory-reset router can
 * be re-onboarded at any time.
 */

import { useEffect, useState } from 'react'
import { Check, Copy, X } from 'lucide-react'

import { branchService, type Branch } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import {
  vpnErrorMessage,
  vpnService,
  type VpnPeer,
  type VpnPeerConfig,
} from '@/vpn/service/vpnService'

export interface TunnelSetupModalProps {
  /** `null` starts a new tunnel, otherwise the config is re-fetched. */
  peer: VpnPeer | null
  onClose: () => void
  /** Called after create/bind so the table can refresh. */
  onChanged: () => void
}

type Snippet = 'routeros' | 'conf'

const SNIPPET_LABEL: Record<Snippet, string> = {
  routeros: 'RouterOS',
  conf: 'wg-quick',
}

export function TunnelSetupModal({ peer, onClose, onChanged }: TunnelSetupModalProps) {
  const [branches, setBranches] = useState<Branch[]>([])
  const [branchId, setBranchId] = useState('')
  const [isLoadingBranches, setIsLoadingBranches] = useState(peer === null)
  const [routerName, setRouterName] = useState('')
  const [current, setCurrent] = useState<VpnPeer | null>(peer)
  const [config, setConfig] = useState<VpnPeerConfig | null>(null)
  const [snippet, setSnippet] = useState<Snippet>('routeros')
  const [copied, setCopied] = useState(false)
  const [isBusy, setIsBusy] = useState(false)
  const [isLoadingConfig, setIsLoadingConfig] = useState(peer !== null)
  const [error, setError] = useState<string | null>(null)
  const [boundDevice, setBoundDevice] = useState<number | null>(null)

  // New tunnel: the branch always exists first (it owns the router), so the
  // client name is seeded from it instead of being typed from scratch.
  useEffect(() => {
    if (peer !== null) return
    const controller = new AbortController()
    branchService
      .list({ page: 1, pageSize: 200 }, controller.signal)
      .then((response) => {
        if (controller.signal.aborted) return
        setBranches(response.items)
        // Data arrived: drop a banner left by the aborted first pass.
        setError(null)
        const first = response.items[0]
        if (first) {
          setBranchId(String(first.id))
          setRouterName(first.name)
        }
      })
      .catch(() => {
        // React StrictMode mounts the effect twice: the first request is
        // aborted on cleanup, which must not surface as a load failure.
        if (controller.signal.aborted) return
        setError('Could not load the branches.')
      })
      .finally(() => {
        if (controller.signal.aborted) return
        setIsLoadingBranches(false)
      })
    return () => controller.abort()
  }, [peer])

  // Re-opening the dialog for an existing peer = "show me the script again".
  useEffect(() => {
    if (peer === null) return
    let active = true
    setIsLoadingConfig(true)
    vpnService
      .config(peer.id)
      .then((data) => {
        if (active) setConfig(data)
      })
      .catch((cause) => {
        if (active) setError(vpnErrorMessage(cause))
      })
      .finally(() => {
        if (active) setIsLoadingConfig(false)
      })
    return () => {
      active = false
    }
  }, [peer])

  async function createTunnel(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = routerName.trim()
    if (!name || isBusy) return

    setError(null)
    setIsBusy(true)
    try {
      const created = await vpnService.create(name)
      setCurrent(created)
      onChanged()
      // Pull the script while the dialog is open (private key comes from the hub).
      const data = await vpnService.config(created.id)
      setConfig(data)
    } catch (cause) {
      setError(vpnErrorMessage(cause))
    } finally {
      setIsBusy(false)
      setIsLoadingConfig(false)
    }
  }

  async function bindTunnel() {
    if (!current || isBusy) return
    setError(null)
    setIsBusy(true)
    try {
      const bound = await vpnService.bind(current.id)
      setCurrent(bound)
      setBoundDevice(bound.device_id)
      onChanged()
    } catch (cause) {
      setError(vpnErrorMessage(cause))
    } finally {
      setIsBusy(false)
    }
  }

  async function copySnippet() {
    if (!config) return
    const text = snippet === 'routeros' ? config.routeros_script : config.wireguard_conf
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard blocked (http origin, permissions): the textarea stays
      // selectable so the admin can copy by hand.
      setCopied(false)
    }
  }

  const isBound = current?.device_id != null || boundDevice != null
  const activeSnippet = config
    ? snippet === 'routeros'
      ? config.routeros_script
      : config.wireguard_conf
    : ''

  return (
    <div className={styles.modal.overlay} role="dialog" aria-modal="true">
      <div className={styles.modal.panel}>
        <div className={styles.modal.header}>
          <div>
            <h2 className={styles.modal.title}>
              {current ? `Tunnel · ${current.router_name}` : 'New tunnel (VPN first)'}
            </h2>
            <p className={styles.modal.description}>
              {current
                ? 'Paste this on the router, then bind the device registered on the tunnel address.'
                : 'The hub creates the keys and the address first; the router is configured on site.'}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className={styles.modal.close}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {error ? <p className={styles.form.notice}>{error}</p> : null}

        {current === null ? (
          <form className="grid gap-4" onSubmit={createTunnel}>
            <label className="grid gap-1.5">
              <span className={styles.form.label}>Branch</span>
              <select
                className={styles.form.input}
                value={branchId}
                onChange={(event) => {
                  setBranchId(event.target.value)
                  const branch = branches.find(
                    (item) => String(item.id) === event.target.value,
                  )
                  if (branch) setRouterName(branch.name)
                }}
                disabled={isLoadingBranches || isBusy}
                required
              >
                {branches.length === 0 ? (
                  <option value="">
                    {isLoadingBranches ? 'Loading…' : 'No branches yet'}
                  </option>
                ) : null}
                {branches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {branch.name} · {branch.location}
                  </option>
                ))}
              </select>
              <span className={styles.text.hint}>
                {branches.length === 0 && !isLoadingBranches
                  ? 'Create the branch first (Branches → New branch): it owns the router.'
                  : 'The tunnel is named after this branch - nothing is typed twice.'}
              </span>
            </label>

            <label className="grid gap-1.5">
              <span className={styles.form.label}>Router name</span>
              <input
                className={styles.form.input}
                value={routerName}
                onChange={(event) => setRouterName(event.target.value)}
                maxLength={120}
                placeholder="kubifa-elubo"
                disabled={isBusy}
                required
              />
              <span className={styles.text.hint}>
                This is the WireGuard client name on the hub; keep the branch name
                unless one branch has several routers.
              </span>
            </label>

            <div className="mt-2 flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={onClose}
                disabled={isBusy}
                className={styles.button.secondary}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={!branchId || !routerName.trim() || isBusy}
                className={styles.button.primarySmall}
              >
                {isBusy ? 'Creating…' : 'Create tunnel'}
              </button>
            </div>
          </form>
        ) : (
          <div className="grid gap-4">
            <div className="grid gap-2 rounded-xl border border-[var(--text)] bg-[var(--bg-soft)] p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[var(--muted)]">Tunnel address</span>
                <span className="font-mono font-semibold text-[var(--main-dark)]">
                  {current.vpn_ip}
                  {config ? `/${config.subnet.split('/')[1]}` : ''}
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[var(--muted)]">Device</span>
                <span className="font-mono text-[var(--main-dark)]">
                  {current.device_id ?? boundDevice ?? 'not bound yet'}
                </span>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[var(--muted)]">Router public key</span>
                <span
                  className="font-mono text-[11px] text-[var(--main-dark)]"
                  title="`/interface/wireguard/print` on the router must show exactly this key"
                >
                  {config?.router_public_key ?? current.public_key}
                </span>
              </div>
            </div>

            {isLoadingConfig ? (
              <p className={`m-0 ${styles.text.hint}`}>Loading the router config…</p>
            ) : config ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex gap-2">
                    {(Object.keys(SNIPPET_LABEL) as Snippet[]).map((key) => (
                      <button
                        key={key}
                        type="button"
                        onClick={() => setSnippet(key)}
                        className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                          snippet === key
                            ? 'bg-[var(--accent)] text-white'
                            : 'border border-[var(--text)] text-[var(--muted)] hover:border-[var(--accent)] hover:text-[var(--accent)]'
                        }`}
                      >
                        {SNIPPET_LABEL[key]}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => void copySnippet()}
                    className={styles.button.secondary}
                  >
                    {copied ? (
                      <Check className="mr-1 inline h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Copy className="mr-1 inline h-4 w-4" aria-hidden="true" />
                    )}
                    {copied ? 'Copied' : 'Copy'}
                  </button>
                </div>

                <textarea
                  readOnly
                  value={activeSnippet}
                  rows={12}
                  spellCheck={false}
                  aria-label={`${SNIPPET_LABEL[snippet]} configuration`}
                  className="w-full resize-y rounded-lg border border-[var(--text)] bg-[var(--bg-soft)] p-3 font-mono text-[11px] leading-relaxed text-[var(--main-dark)]"
                />

                <ol className={`m-0 grid list-decimal gap-1 pl-5 ${styles.text.hint}`}>
                  <li>Open WinBox → New Terminal on the router.</li>
                  <li>
                    Paste the script above — step 1 deletes any previous wg-cloud
                    (peers, address, firewall rule, interface), step 2 recreates it.
                  </li>
                  <li>
                    Check <span className="font-mono">/interface/wireguard/print</span>{' '}
                    shows the public key above (a different key = a stale interface).
                  </li>
                  <li>
                    Handshake arrives within ~30s; then register the device in Devices
                    with host IP {current.vpn_ip} and bind it here.
                  </li>
                </ol>

                <div className="flex flex-wrap items-center justify-end gap-3">
                  <button type="button" onClick={onClose} className={styles.button.secondary}>
                    {isBound ? 'Close' : 'Later'}
                  </button>
                  <button
                    type="button"
                    onClick={() => void bindTunnel()}
                    disabled={isBusy || isBound}
                    className={styles.button.primarySmall}
                  >
                    {isBound
                      ? 'Device bound'
                      : isBusy
                        ? 'Binding…'
                        : 'Bind device'}
                  </button>
                </div>
              </>
            ) : null}
          </div>
        )}
      </div>
    </div>
  )
}
