import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { DeviceConfirmModel } from '@/devices/component/DeviceConfirmModel'
import { DeviceFormModal, type DeviceFormSubmit } from '@/devices/component/DeviceFormModal'
import { DeviceProbeModal } from '@/devices/component/DeviceProbeModal'
import { DeviceSessionsModal } from '@/devices/component/DeviceSessionsModal'
import { DeviceStats } from '@/devices/component/DeviceStats'
import { DeviceTable } from '@/devices/component/DeviceTable'
import { DeviceTableMenu } from '@/devices/component/DeviceTableMenu'
import { useDeviceBranches } from '@/devices/hook/useDeviceBranches'
import { useDevices } from '@/devices/hook/useDevices'
import { useRadiusServerStatus } from '@/radius/hook/useRadiusServerStatus'
import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type DeviceUpdateInput,
} from '@/devices/service/deviceService'
import { styles } from '@/core/global_theme/styles'

export function DevicesPage() {
  const {
    devices,
    summary,
    total,
    page,
    pageSize,
    isLoading,
    error,
    search,
    statusFilter,
    setSearch,
    setStatusFilter,
    setPage,
    refresh,
  } = useDevices()
  const { branches } = useDeviceBranches()
  // RADIUS Registry health is mirrored into the Device Registry RADIUS column.
  const radiusServerStatus = useRadiusServerStatus()
  const navigate = useNavigate()

  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editing, setEditing] = useState<Device | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [probeTarget, setProbeTarget] = useState<Device | null>(null)
  const [sessionsTarget, setSessionsTarget] = useState<Device | null>(null)
  const [confirming, setConfirming] = useState<{
    device: Device
    action: 'delete' | 'deactivate'
  } | null>(null)
  const [confirmError, setConfirmError] = useState<string | null>(null)

  const openCreate = useCallback(() => {
    setEditing(null)
    setSaveError(null)
    setIsModalOpen(true)
  }, [])

  const openEdit = useCallback((device: Device) => {
    setEditing(device)
    setSaveError(null)
    setIsModalOpen(true)
  }, [])

  const closeModal = useCallback(() => {
    if (isSaving) return
    setIsModalOpen(false)
    setEditing(null)
    setSaveError(null)
  }, [isSaving])

  const handleSave = useCallback(
    async (input: DeviceFormSubmit) => {
      setIsSaving(true)
      setSaveError(null)
      try {
        if (editing) {
          const payload: DeviceUpdateInput = {
            branch_id: input.branch_id,
            host_ip: input.host_ip,
            username: input.username,
            protocol: input.protocol,
            api_port: input.api_port,
            capacity: input.capacity,
            probe: input.probe,
          }
          if (input.password) payload.password = input.password
          if (input.nas_secret) payload.nas_secret = input.nas_secret
          await deviceService.update(editing.id, payload)
        } else {
          await deviceService.create({
            branch_id: input.branch_id,
            host_ip: input.host_ip,
            username: input.username,
            password: input.password ?? '',
            protocol: input.protocol,
            api_port: input.api_port,
            capacity: input.capacity,
            nas_secret: input.nas_secret,
            probe: input.probe,
          })
        }
        setIsModalOpen(false)
        setEditing(null)
        refresh()
      } catch (caught: unknown) {
        setSaveError(deviceErrorMessage(caught))
      } finally {
        setIsSaving(false)
      }
    },
    [editing, refresh],
  )

  const openConfirm = useCallback((device: Device, action: 'delete' | 'deactivate') => {
    setConfirmError(null)
    setConfirming({ device, action })
  }, [])

  const closeConfirm = useCallback(() => {
    if (busyId !== null) return
    setConfirming(null)
    setConfirmError(null)
  }, [busyId])

  const handleConfirm = useCallback(async () => {
    if (!confirming) return
    const { device, action } = confirming

    setBusyId(device.id)
    setConfirmError(null)
    setActionError(null)
    try {
      if (action === 'delete') {
        await deviceService.remove(device.id)
      } else {
        await deviceService.deactivate(device.id)
      }
      setConfirming(null)
      refresh()
    } catch (caught: unknown) {
      setConfirmError(deviceErrorMessage(caught))
    } finally {
      setBusyId(null)
    }
  }, [confirming, refresh])

  // An inactive device has no "enable" endpoint: re-running the 7-step gate is
  // what brings it back to ACTIVE, so the toggle turns into a probe.
  const handleToggle = useCallback(
    (device: Device) => {
      if (device.status === 'INACTIVE') {
        setProbeTarget(device)
        return
      }
      openConfirm(device, 'deactivate')
    },
    [openConfirm],
  )

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  const isDeleteConfirm = confirming?.action === 'delete'
  const confirmTitle = isDeleteConfirm ? 'Delete device?' : 'Deactivate device?'
  const confirmDescription = isDeleteConfirm
    ? `"${confirming?.device.host_ip ?? ''}" will be removed from the dashboard and from the FreeRADIUS nas table. Hotspot clients on that router will stop authenticating.`
    : `"${confirming?.device.host_ip ?? ''}" is marked INACTIVE. Its nas entry is kept so RADIUS accounting keeps working while you reconfigure it.`
  const confirmLabel = isDeleteConfirm ? 'Delete device' : 'Deactivate device'

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Device Management</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          MikroTik routers · {summary.total} registered
        </p>
      </header>

      <DeviceStats summary={summary} />

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <DeviceTable
          devices={devices}
          isLoading={isLoading}
          busyId={busyId}
          radiusServerStatus={radiusServerStatus}
          onView={(device) => navigate(`/devices/${device.public_id}`)}
          onEdit={openEdit}
          onProbe={(device) => setProbeTarget(device)}
          onSessions={(device) => setSessionsTarget(device)}
          onToggle={handleToggle}
          onDelete={(device) => openConfirm(device, 'delete')}
          onAdd={openCreate}
          title="Device Registry"
          actions={
            <DeviceTableMenu
              search={search}
              onSearchChange={setSearch}
              statusFilter={statusFilter}
              onStatusFilterChange={setStatusFilter}
              onAdd={openCreate}
              onRefresh={refresh}
              isRefreshing={isLoading}
            />
          }
          notice={
            <>
              {error ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {error}
                </p>
              ) : null}
              {actionError ? (
                <p
                  role="alert"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
                >
                  {actionError}
                </p>
              ) : null}
            </>
          }
        />

        <div className="flex flex-col items-center gap-3 border-t border-[var(--text)] px-5 py-4 text-[var(--muted)] sm:flex-row sm:items-center sm:justify-between">
          <p className={`m-0 ${styles.table.Showing}`}>
            Showing {start} to {end} of {total} entries
          </p>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setPage(page - 1)}
              disabled={page <= 1 || isLoading}
              aria-label="Previous page"
              className={styles.table.nextforPrev}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            </button>
            <span className={styles.table.Showing}>
              Page {page} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage(page + 1)}
              disabled={page >= totalPages || isLoading}
              aria-label="Next page"
              className={styles.table.nextforPrev}
            >
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </section>

      <DeviceFormModal
        open={isModalOpen}
        device={editing}
        branches={branches}
        isSaving={isSaving}
        error={saveError}
        onClose={closeModal}
        onSubmit={(input) => void handleSave(input)}
      />

      <DeviceProbeModal
        device={probeTarget}
        onClose={() => setProbeTarget(null)}
        onProbed={refresh}
      />

      <DeviceSessionsModal
        device={sessionsTarget}
        onClose={() => setSessionsTarget(null)}
      />

      <DeviceConfirmModel
        open={confirming !== null}
        title={confirmTitle}
        description={confirmDescription}
        confirmLabel={confirmLabel}
        tone="danger"
        isBusy={busyId !== null}
        error={confirmError}
        onClose={closeConfirm}
        onConfirm={() => void handleConfirm()}
      />
    </div>
  )
}
