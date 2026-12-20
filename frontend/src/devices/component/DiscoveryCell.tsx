/**
 * Discovery column readout.
 *
 * The cell is intentionally one short line - `LAN=<n> HOT=<m>` - because the
 * table already scrolls horizontally. The detail lives in a hover/focus card:
 * which RouterOS menu each count came from, every discovered address, and when
 * the snapshot was last written.
 *
 * The card is `position: fixed` on purpose: the table body sits inside an
 * `overflow-x-auto` wrapper, which also clips vertical overflow, so an
 * absolutely positioned tooltip would be cut off at the row boundary.
 */

import { useRef, useState } from 'react'

import type { Device } from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'

const CARD_WIDTH = 336
const VIEWPORT_GAP = 8
/** Rough card height used only to decide whether it opens up or down. */
const CARD_HEIGHT_ESTIMATE = 320

interface CardPosition {
  left: number
  top?: number
  bottom?: number
}

function probedLabel(value: string | null): string {
  if (!value) return 'Never probed'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return 'Never probed'
  return `Snapshot written ${parsed.toLocaleString()}`
}

function addressCount(count: number): string {
  return `${count} address${count === 1 ? '' : 'es'}`
}

function AddressList({
  addresses,
  empty,
}: {
  addresses: string[]
  empty: string
}) {
  if (addresses.length === 0) {
    return <p className={`m-0 mt-1 ${styles.table.cellMuted}`}>{empty}</p>
  }
  return (
    <ul className="m-0 mt-1 grid list-none gap-0.5 p-0">
      {addresses.map((address) => (
        <li
          key={address}
          className="font-mono text-[12.5px] font-semibold text-[var(--main-dark)]"
        >
          {address}
        </li>
      ))}
    </ul>
  )
}

export interface DiscoveryCellProps {
  device: Device
}

export function DiscoveryCell({ device }: DiscoveryCellProps) {
  const anchor = useRef<HTMLDivElement>(null)
  const [position, setPosition] = useState<CardPosition | null>(null)

  const lan = device.discovered_lan_ips
  const hotspot = device.discovered_hotspot_addresses
  const probed = lan.length > 0 || hotspot.length > 0

  const show = () => {
    const rect = anchor.current?.getBoundingClientRect()
    if (!rect) return
    const left = Math.max(
      VIEWPORT_GAP,
      Math.min(rect.left, window.innerWidth - CARD_WIDTH - VIEWPORT_GAP),
    )
    const openUpward =
      rect.bottom + CARD_HEIGHT_ESTIMATE > window.innerHeight &&
      rect.top > CARD_HEIGHT_ESTIMATE
    setPosition(
      openUpward
        ? { left, bottom: window.innerHeight - rect.top + VIEWPORT_GAP }
        : { left, top: rect.bottom + VIEWPORT_GAP },
    )
  }

  const hide = () => setPosition(null)

  return (
    <div
      ref={anchor}
      tabIndex={0}
      onMouseEnter={show}
      onMouseLeave={hide}
      onFocus={show}
      onBlur={hide}
      className="inline-flex cursor-help items-center rounded outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[var(--accent)]"
    >
      <span
        className={`font-mono text-[13px] font-semibold underline decoration-dotted underline-offset-4 ${
          probed
            ? 'text-[var(--main-dark)] decoration-[var(--muted)]'
            : 'text-[var(--muted)] decoration-[var(--muted)]'
        }`}
      >
        LAN={probed ? lan.length : '—'} HOT={probed ? hotspot.length : '—'}
      </span>

      {position ? (
        <div
          role="tooltip"
          style={{
            width: CARD_WIDTH,
            left: position.left,
            top: position.top,
            bottom: position.bottom,
          }}
          className="pointer-events-none fixed z-50 rounded-xl border border-[var(--text)] bg-[var(--bg-main)] p-4 text-left shadow-xl"
        >
          <div className="flex items-baseline justify-between gap-2">
            <p className="m-0 font-display text-sm font-bold text-[var(--main-dark)]">
              Auto-discovery
            </p>
            <span className={`${styles.table.cellMuted} font-mono`}>
              {device.host_ip}
            </span>
          </div>
          <p className={`m-0 mt-1 ${styles.table.cellMuted}`}>
            Snapshot written by the 7-step health gate on every probe. These are
            the addresses the router reports for itself, not the clients on it.
          </p>

          <div className="mt-3 rounded-lg bg-[var(--bg-soft)] p-3">
            <p className="m-0 flex items-baseline justify-between gap-2 text-[11px] font-bold uppercase tracking-[0.06em] text-[var(--main-dark)]">
              <span>LAN</span>
              <span className="font-mono normal-case tracking-normal">
                {probed ? addressCount(lan.length) : 'not probed yet'}
              </span>
            </p>
            <p className={`m-0 mt-1 ${styles.table.cellMuted}`}>
              Enabled addresses from <span className="font-mono">/ip/address</span>{' '}
              - the router's own gateways and the subnets it serves.
            </p>
            <AddressList
              addresses={lan}
              empty={
                probed
                  ? 'The router reported no enabled IP address.'
                  : 'No snapshot stored yet.'
              }
            />
          </div>

          <div className="mt-2 rounded-lg bg-[var(--bg-soft)] p-3">
            <p className="m-0 flex items-baseline justify-between gap-2 text-[11px] font-bold uppercase tracking-[0.06em] text-[var(--main-dark)]">
              <span>Hotspot</span>
              <span className="font-mono normal-case tracking-normal">
                {probed ? addressCount(hotspot.length) : 'not probed yet'}
              </span>
            </p>
            <p className={`m-0 mt-1 ${styles.table.cellMuted}`}>
              Server addresses from <span className="font-mono">/ip/hotspot</span>{' '}
              - taken from each server's interface, or its address-pool when the
              interface has none. No address means no voucher portal.
            </p>
            <AddressList
              addresses={hotspot}
              empty={
                probed
                  ? 'The router advertises no hotspot server address.'
                  : 'No snapshot stored yet.'
              }
            />
          </div>

          <p className="m-0 mt-3 border-t border-[var(--text)] pt-2 text-[11px] font-medium text-[var(--muted)]">
            {probed
              ? probedLabel(device.last_check)
              : device.last_check
                ? `${probedLabel(device.last_check)} without a LAN/HOT read - run Health Check & Discovery.`
                : 'Never probed - run Health Check & Discovery to fill LAN and HOT.'}
          </p>
        </div>
      ) : null}
    </div>
  )
}
