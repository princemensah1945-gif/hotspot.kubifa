/**
 * Probe modal: runs the persisted 7-step gate (`POST /devices/{id}/probe`)
 * as soon as it opens, then shows the report and refreshes the list.
 */

import { Loader2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { DeviceProbeReport } from '@/devices/component/DeviceProbeReport'
import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type ProbeResult,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'

interface DeviceProbeModalProps {
  device: Device | null
  onClose: () => void
  /** Called once the probe has been persisted, so the page can refresh. */
  onProbed: () => void
}

export function DeviceProbeModal({ device, onClose, onProbed }: DeviceProbeModalProps) {
  const [result, setResult] = useState<ProbeResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [isRunning, setIsRunning] = useState(false)
  const onProbedRef = useRef(onProbed)
  onProbedRef.current = onProbed

  const deviceId = device?.id ?? null

  useEffect(() => {
    if (deviceId === null) {
      setResult(null)
      setError(null)
      return
    }

    let active = true
    setIsRunning(true)
    setError(null)
    setResult(null)

    deviceService
      .probe(deviceId)
      .then((response) => {
        if (!active) return
        setResult(response)
        onProbedRef.current()
      })
      .catch((caught: unknown) => {
        if (active) setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsRunning(false)
      })

    return () => {
      active = false
    }
  }, [deviceId])

  return (
    <ModelBase
      open={device !== null}
      title="Health Check & Discovery"
      description={
        device
          ? `${device.host_ip} · 7-step gate executed against the router`
          : undefined
      }
      titleId="device-probe-title"
      onClose={onClose}
      isBusy={isRunning}
      notice={
        error ? (
          <p role="alert" className={styles.modal.notice}>
            {error}
          </p>
        ) : null
      }
    >
      {isRunning ? (
        <div className="flex items-center gap-3 rounded-lg bg-[var(--bg-soft)] px-4 py-6">
          <Loader2 className="h-5 w-5 animate-spin text-[var(--accent)]" aria-hidden="true" />
          <p className="m-0 text-sm text-[var(--muted)]">
            Probing the router… this can take a few seconds.
          </p>
        </div>
      ) : null}

      {result ? <DeviceProbeReport report={result.report} /> : null}

      <div className="mt-4 flex justify-end">
        <button
          type="button"
          onClick={onClose}
          disabled={isRunning}
          className={styles.button.secondary}
        >
          Close
        </button>
      </div>
    </ModelBase>
  )
}
