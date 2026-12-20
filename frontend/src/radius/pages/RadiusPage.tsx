/**
 * RADIUS configurations page (`/radius`).
 *
 * Status is polled by `useRadiusConfigs`; "Probe now" runs a Status-Server
 * check immediately. "Apply" pushes the config to the selected ACTIVE routers
 * and mirrors the secret into the FreeRADIUS `nas` row via the backend.
 */

import { Loader2 } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'

import { ApplyDevicesModal } from '@/core/component/ApplyDevicesModal'
import { styles } from '@/core/global_theme/styles'
import { RadiusTable } from '@/radius/component/RadiusTable'
import { RadiusTableMenu } from '@/radius/component/RadiusTableMenu'
import { useRadiusConfigs } from '@/radius/hook/useRadiusConfigs'
import {
  RadiusFormModal,
  type RadiusFormValues,
} from '@/radius/component/RadiusFormModal'
import {
  radiusErrorMessage,
  radiusService,
  type RadiusConfig,
} from '@/radius/service/radiusService'

type FormMode = { config: RadiusConfig | null; readOnly: boolean }

export function RadiusPage() {
  const { configs, isLoading, error, refresh } = useRadiusConfigs()

  const [form, setForm] = useState<FormMode | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const [applying, setApplying] = useState<RadiusConfig | null>(null)
  const [isApplying, setIsApplying] = useState(false)
  const [applyError, setApplyError] = useState<string | null>(null)

  const [deleting, setDeleting] = useState<RadiusConfig | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const [probingId, setProbingId] = useState<number | null>(null)
  const [banner, setBanner] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [search, setSearch] = useState('')

  const filteredConfigs = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return configs
    return configs.filter(
      (config) =>
        config.name.toLowerCase().includes(query) ||
        config.server_ip.toLowerCase().includes(query),
    )
  }, [configs, search])

  const openCreate = useCallback(() => {
    setSaveError(null)
    setForm({ config: null, readOnly: false })
  }, [])

  const openEdit = useCallback((config: RadiusConfig) => {
    setSaveError(null)
    setForm({ config, readOnly: false })
  }, [])

  const openView = useCallback((config: RadiusConfig) => {
    setSaveError(null)
    setForm({ config, readOnly: true })
  }, [])

  const closeForm = useCallback(() => {
    if (isSaving) return
    setForm(null)
    setSaveError(null)
  }, [isSaving])

  const handleSubmit = useCallback(
    async (values: RadiusFormValues) => {
      if (!form) return
      setIsSaving(true)
      setSaveError(null)
      try {
        if (form.config) {
          await radiusService.update(form.config.id, {
            name: values.name,
            server_ip: values.server_ip,
            secret: values.secret.trim() ? values.secret : undefined,
            auth_port: values.auth_port,
            acct_port: values.acct_port,
          })
          setBanner(`Saved "${values.name}".`)
        } else {
          await radiusService.create(values)
          setBanner(`Created "${values.name}".`)
        }
        setForm(null)
        refresh()
      } catch (caught: unknown) {
        setSaveError(radiusErrorMessage(caught))
      } finally {
        setIsSaving(false)
      }
    },
    [form, refresh],
  )

  const handleApply = useCallback(
    async (deviceIds: number[]) => {
      if (!applying) return
      setIsApplying(true)
      setApplyError(null)
      setActionError(null)
      try {
        const result = await radiusService.apply(applying.id, deviceIds)
        const failed = result.results.filter((item) => !item.ok)
        setBanner(
          failed.length === 0
            ? `Applied ${result.name} to ${result.applied} device(s); nas secret mirrored.`
            : `Applied to ${result.applied}/${result.results.length} device(s). ` +
                failed
                  .map((item) => `${item.host_ip}: ${item.error ?? 'failed'}`)
                  .join(' · '),
        )
        setApplying(null)
        refresh()
      } catch (caught: unknown) {
        setApplyError(radiusErrorMessage(caught))
      } finally {
        setIsApplying(false)
      }
    },
    [applying, refresh],
  )

  const handleDelete = useCallback(async () => {
    if (!deleting) return
    setIsDeleting(true)
    setDeleteError(null)
    setActionError(null)
    try {
      await radiusService.remove(deleting.id)
      setBanner(`Deleted "${deleting.name}".`)
      setDeleting(null)
      refresh()
    } catch (caught: unknown) {
      setDeleteError(radiusErrorMessage(caught))
    } finally {
      setIsDeleting(false)
    }
  }, [deleting, refresh])

  const handleProbe = useCallback(
    async (config: RadiusConfig) => {
      setProbingId(config.id)
      setActionError(null)
      try {
        const updated = await radiusService.check(config.id)
        setBanner(
          `Probe ${updated.server_ip}:${updated.auth_port} → ${updated.status}.`,
        )
        refresh()
      } catch (caught: unknown) {
        setActionError(radiusErrorMessage(caught))
      } finally {
        setProbingId(null)
      }
    },
    [refresh],
  )

  return (
    <div className="space-y-6">
      <header>
        <h1 className={`m-0 ${styles.text.h2}`}>Radius Configuration</h1>
        <p className={`m-0 ${styles.text.h5}`}>
          {configs.length} config(s) · status refreshed every 15s
        </p>
      </header>

      <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
        <RadiusTable
          configs={filteredConfigs}
          isLoading={isLoading}
          busyId={deleting?.id ?? (isApplying ? applying?.id ?? null : null)}
          probingId={probingId}
          onView={openView}
          onEdit={openEdit}
          onProbe={(config) => void handleProbe(config)}
          onApply={(config) => {
            setApplyError(null)
            setApplying(config)
          }}
          onDelete={(config) => {
            if (config.is_default) {
              setActionError(
                'The default RADIUS configuration cannot be deleted (403).',
              )
              return
            }
            setDeleteError(null)
            setDeleting(config)
          }}
          onAdd={openCreate}
          title="Radius Registry"
          actions={
            <RadiusTableMenu
              search={search}
              onSearchChange={setSearch}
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
              {banner ? (
                <p
                  role="status"
                  className="m-0 border-b border-[color-mix(in_srgb,var(--success)_30%,transparent)] bg-[color-mix(in_srgb,var(--success)_8%,white)] px-5 py-3 text-sm text-[color-mix(in_srgb,var(--success)_75%,black)]"
                >
                  {banner}
                </p>
              ) : null}
            </>
          }
        />
      </section>

      <RadiusFormModal
        open={form !== null}
        config={form?.config ?? null}
        readOnly={form?.readOnly ?? false}
        isSaving={isSaving}
        error={saveError}
        onClose={closeForm}
        onSubmit={(values) => void handleSubmit(values)}
      />

      <ApplyDevicesModal
        open={applying !== null}
        title={`Apply ${applying?.name ?? 'RADIUS config'}`}
        description="The backend posts /radius/add to each router, then mirrors the secret into the FreeRADIUS nas row."
        confirmLabel="Apply"
        isBusy={isApplying}
        error={applyError}
        onClose={() => {
          if (!isApplying) setApplying(null)
        }}
        onApply={(deviceIds) => void handleApply(deviceIds)}
      />

      {deleting ? (
        <div className={styles.modal.overlay} role="dialog" aria-modal="true">
          <div className={styles.modal.panel}>
            <div className={styles.modal.header}>
              <div>
                <h2 className={styles.modal.title}>Delete configuration?</h2>
                <p className={styles.modal.description}>
                  "{deleting.name}" will be removed. Routers already configured
                  with it keep their current RADIUS client.
                </p>
              </div>
            </div>
            {deleteError ? <p className={styles.modal.notice}>{deleteError}</p> : null}
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleting(null)}
                disabled={isDeleting}
                className={styles.button.secondary}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => void handleDelete()}
                disabled={isDeleting}
                className={styles.button.danger}
              >
                <span className="inline-flex items-center gap-2">
                  {isDeleting ? (
                    <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  ) : null}
                  Delete configuration
                </span>
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}

