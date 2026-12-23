import { useEffect, useMemo, useState, type FormEvent } from 'react'

import type { Branch } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import {
  deviceErrorMessage,
  deviceService,
  type InfrastructureDeviceType,
  type ReservedIpPool,
  type TopologyNode,
} from '@/devices/service/deviceService'
import {
  HARDWARE_PRESETS,
  hardwareFor,
} from '@/devices/component/topology/hardware'

const FIELD_CLASS = `${styles.form.input} w-full`

interface FormValues {
  name: string
  branch_id: string
  parent_key: string
  device_type: InfrastructureDeviceType
  static_ip: string
  adopt_existing: boolean
}

const IPV4_RE = /^(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(\.(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}$/

function isValidIpv4(value: string): boolean {
  return IPV4_RE.test(value.trim())
}

function emptyValues(defaultBranchId?: number): FormValues {
  return {
    name: '',
    branch_id: defaultBranchId ? String(defaultBranchId) : '',
    parent_key: '',
    device_type: 'cudy_8port_managed_switch',
    static_ip: '',
    adopt_existing: false,
  }
}

function valuesFromNode(node: TopologyNode): FormValues {
  return {
    name: node.name,
    branch_id: String(node.branch_id),
    parent_key: node.parent_key ?? '',
    device_type: node.device_type,
    static_ip: node.ip ?? '',
    // Preserve an existing card's IP even when it sits outside the currently
    // available pool list (for example an adopted or manually corrected IP).
    adopt_existing: node.kind === 'infrastructure' && node.ip !== null,
  }
}

function rootRouterIdFor(
  parent: TopologyNode | undefined,
  nodes: TopologyNode[],
): number | undefined {
  if (!parent) return undefined
  const byKey = new Map(nodes.map((node) => [node.key, node]))
  let current: TopologyNode | undefined = parent
  const seen = new Set<string>()
  while (current && !seen.has(current.key)) {
    seen.add(current.key)
    if (current.kind === 'router') return current.id
    current = current.parent_key ? byKey.get(current.parent_key) : undefined
  }
  return undefined
}

function FieldError({ message, id }: { message?: string; id: string }) {
  if (!message) return null
  return (
    <p className="m-0 text-xs text-[var(--danger)]" id={id}>
      {message}
    </p>
  )
}

export interface InfrastructureDeviceFormModalProps {
  open: boolean
  branches: Branch[]
  nodes: TopologyNode[]
  defaultBranchId?: number
  editingNode?: TopologyNode | null
  onClose: () => void
  onCreated: () => void
}

export function InfrastructureDeviceFormModal({
  open,
  branches,
  nodes,
  defaultBranchId,
  editingNode = null,
  onClose,
  onCreated,
}: InfrastructureDeviceFormModalProps) {
  const isEditing = editingNode !== null
  const [values, setValues] = useState<FormValues>(() =>
    editingNode ? valuesFromNode(editingNode) : emptyValues(defaultBranchId),
  )
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [pool, setPool] = useState<ReservedIpPool | null>(null)
  const [poolLoading, setPoolLoading] = useState(false)
  const [poolError, setPoolError] = useState<string | null>(null)
  const [isSaving, setIsSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  const preset = hardwareFor(values.device_type)
  const requiresIp = preset.requiresIp

  const branchNodes = useMemo(() => {
    const branchId = Number(values.branch_id)
    if (!branchId) return []
    return nodes
      .filter(
        (node) =>
          node.branch_id === branchId && node.key !== editingNode?.key,
      )
      .sort((left, right) => {
        if (left.kind !== right.kind) return left.kind === 'router' ? -1 : 1
        return left.id - right.id
      })
  }, [nodes, values.branch_id, editingNode?.key])

  const selectedParent = branchNodes.find((node) => node.key === values.parent_key)
  const selectedRouterId = useMemo(
    () => rootRouterIdFor(selectedParent, nodes),
    [selectedParent, nodes],
  )

  useEffect(() => {
    if (!open) return
    setValues(
      editingNode ? valuesFromNode(editingNode) : emptyValues(defaultBranchId),
    )
    setFieldErrors({})
    setPool(null)
    setPoolError(null)
    setSaveError(null)
    setIsSaving(false)
  }, [open, defaultBranchId, editingNode])

  useEffect(() => {
    if (!open) return
    const branchId = Number(values.branch_id)
    setPool(null)
    setPoolError(null)
    if (!branchId) {
      setPoolLoading(false)
      return
    }
    const controller = new AbortController()
    let active = true
    setPoolLoading(true)
    deviceService
      .reservedIps(branchId, selectedRouterId, controller.signal)
      .then((response) => {
        if (!active) return
        setPool(response)
        setPoolError(null)
      })
      .catch((caught: unknown) => {
        if (!active || (caught instanceof DOMException && caught.name === 'AbortError')) {
          return
        }
        setPoolError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setPoolLoading(false)
      })
    return () => {
      active = false
      controller.abort()
    }
  }, [open, values.branch_id, selectedRouterId])

  useEffect(() => {
    if (!open) return
    if (
      values.parent_key &&
      branchNodes.some((node) => node.key === values.parent_key)
    ) {
      return
    }
    const preferred =
      branchNodes.find((node) => node.kind === 'router') ?? branchNodes[0]
    setValues((current) => ({
      ...current,
      parent_key: preferred?.key ?? '',
    }))
  }, [open, branchNodes, values.parent_key])

  useEffect(() => {
    if (!open) return
    if (!requiresIp) {
      if (values.static_ip) {
        setValues((current) => ({ ...current, static_ip: '' }))
      }
      return
    }
    if (values.adopt_existing) return
    const available = pool?.available_ips ?? []
    if (values.static_ip && available.includes(values.static_ip)) return
    setValues((current) => ({
      ...current,
      static_ip: available[0] ?? '',
    }))
  }, [open, pool, requiresIp, values.adopt_existing, values.static_ip])

  if (!open) return null

  const adoptExisting = requiresIp && values.adopt_existing
  const routerConfigured = pool?.router_configured !== false
  const noRouter = pool !== null && !pool.router_configured
  const blockedMessage = noRouter
    ? pool.message || 'No router is configured'
    : null
  const availableIps = pool?.available_ips ?? []

  const setField = <K extends keyof FormValues>(field: K, value: FormValues[K]) => {
    setValues((current) => ({ ...current, [field]: value }))
    setSaveError(null)
    setFieldErrors((current) => {
      if (!current[field as string]) return current
      const next = { ...current }
      delete next[field as string]
      return next
    })
  }

  const validate = (): Record<string, string> => {
    const errors: Record<string, string> = {}
    if (!values.name.trim()) errors.name = 'Custom device name is required.'
    if (!values.branch_id) errors.branch_id = 'Select a branch.'
    if (blockedMessage && !adoptExisting) errors.branch_id = blockedMessage
    if (!selectedParent) errors.parent_key = 'Select a parent device.'
    if (requiresIp) {
      const ip = values.static_ip.trim()
      if (!ip) {
        errors.static_ip = adoptExisting
          ? "Enter the device's existing IP."
          : 'Select a static IP.'
      } else if (adoptExisting) {
        if (!isValidIpv4(ip)) {
          errors.static_ip = 'Enter a valid IPv4 address.'
        }
      } else if (pool && !pool.available_ips.includes(ip)) {
        errors.static_ip = 'That IP is no longer available in the reserved pool.'
      }
    }
    return errors
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return
    const errors = validate()
    setFieldErrors(errors)
    if (Object.keys(errors).length > 0 || !selectedParent) return

    setIsSaving(true)
    setSaveError(null)
    try {
      const payload = {
        name: values.name.trim(),
        parent_kind:
          selectedParent.kind === 'router'
            ? ('router' as const)
            : ('infrastructure' as const),
        parent_id: selectedParent.id,
        device_type: values.device_type,
        static_ip: requiresIp ? values.static_ip.trim() : null,
        adopt_existing: adoptExisting,
      }
      if (editingNode) {
        await deviceService.updateInfrastructure(editingNode.id, payload)
      } else {
        await deviceService.createInfrastructure({
          ...payload,
          branch_id: Number(values.branch_id),
        })
      }
      onCreated()
      onClose()
    } catch (caught: unknown) {
      setSaveError(deviceErrorMessage(caught))
    } finally {
      setIsSaving(false)
    }
  }

  const subnetPools = pool?.pools ?? []
  const branchSubnetHint =
    subnetPools.length > 0
      ? `${subnetPools.length} VLAN subnet${subnetPools.length === 1 ? '' : 's'} · ${subnetPools
          .map((item) => item.subnet)
          .join(', ')} · ${pool?.reserved_ips.length ?? 0} reserved IPs`
      : pool?.subnet
        ? `Subnet ${pool.subnet} · gateway ${pool.gateway ?? '—'} · reserved ${pool.reserved_ips.length} IPs`
        : null

  return (
    <ModelBase
      open={open}
      title={isEditing ? 'Edit Infrastructure Device' : 'Add Infrastructure Device'}
      description={
        isEditing
          ? 'Correct the hardware details or static IP and save the changes.'
          : "Register hardware chained under the branch's MikroTik router."
      }
      titleId="infrastructure-device-form-title"
      onClose={onClose}
      isBusy={isSaving}
      panelClassName="md:max-w-3xl"
      notice={
        saveError ? (
          <p role="alert" className={styles.form.notice}>
            {saveError}
          </p>
        ) : null
      }
    >
      <form className="grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit} noValidate>
        <div className="grid gap-1.5 sm:col-span-2">
          <label className={styles.form.label} htmlFor="infra-name">
            Custom device name
          </label>
          <input
            id="infra-name"
            className={FIELD_CLASS}
            value={values.name}
            placeholder="e.g. Main Mast Cudy AP"
            autoFocus
            disabled={isSaving}
            aria-invalid={Boolean(fieldErrors.name)}
            aria-describedby={fieldErrors.name ? 'infra-name-error' : undefined}
            onChange={(event) => setField('name', event.target.value)}
          />
          <FieldError message={fieldErrors.name} id="infra-name-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="infra-branch">
            Branch
          </label>
          <select
            id="infra-branch"
            className={FIELD_CLASS}
            value={values.branch_id}
            disabled={isSaving || isEditing}
            aria-invalid={Boolean(fieldErrors.branch_id)}
            aria-describedby={fieldErrors.branch_id ? 'infra-branch-error' : undefined}
            onChange={(event) => {
              setField('branch_id', event.target.value)
              setField('parent_key', '')
              setField('static_ip', '')
            }}
          >
            <option value="">Select a branch…</option>
            {branches.map((branch) => (
              <option key={branch.id} value={String(branch.id)}>
                {branch.name} — {branch.location}
              </option>
            ))}
          </select>
          <FieldError message={fieldErrors.branch_id} id="infra-branch-error" />
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="infra-parent">
            Parent device
          </label>
          <select
            id="infra-parent"
            className={FIELD_CLASS}
            value={values.parent_key}
            disabled={isSaving || !values.branch_id || blockedMessage !== null}
            aria-invalid={Boolean(fieldErrors.parent_key)}
            aria-describedby={
              fieldErrors.parent_key ? 'infra-parent-error' : undefined
            }
            onChange={(event) => setField('parent_key', event.target.value)}
          >
            <option value="">
              {!values.branch_id
                ? 'Select a branch first'
                : blockedMessage
                  ? 'No router is configured'
                  : branchNodes.length === 0
                    ? 'No parent devices available'
                    : 'Select a parent device…'}
            </option>
            {branchNodes.map((node) => (
              <option key={node.key} value={node.key}>
                {node.kind === 'router' ? 'Router' : node.device_type_label} ·{' '}
                {node.name}
                {node.ip ? ` (${node.ip})` : ''}
              </option>
            ))}
          </select>
          <FieldError message={fieldErrors.parent_key} id="infra-parent-error" />
        </div>

        {blockedMessage ? (
          <p
            role="alert"
            className="m-0 rounded-lg border border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_7%,white)] px-3.5 py-2.5 text-sm font-semibold text-[var(--danger)] sm:col-span-2"
          >
            {blockedMessage}
          </p>
        ) : null}

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="infra-type">
            Device type
          </label>
          <select
            id="infra-type"
            className={FIELD_CLASS}
            value={values.device_type}
            disabled={isSaving}
            onChange={(event) =>
              setField(
                'device_type',
                event.target.value as InfrastructureDeviceType,
              )
            }
          >
            {HARDWARE_PRESETS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label} ({option.kindLabel})
              </option>
            ))}
          </select>
        </div>

        <div className="grid gap-1.5">
          <label className={styles.form.label} htmlFor="infra-ip">
            {adoptExisting ? 'Static IP (existing device)' : 'Static IP (reserved pool)'}
          </label>
          {requiresIp ? (
            <>
              {adoptExisting ? (
                <input
                  id="infra-ip"
                  className={`${FIELD_CLASS} font-mono`}
                  value={values.static_ip}
                  placeholder="e.g. 10.20.0.2"
                  disabled={isSaving}
                  aria-invalid={Boolean(fieldErrors.static_ip)}
                  aria-describedby={
                    fieldErrors.static_ip ? 'infra-ip-error' : 'infra-ip-hint'
                  }
                  onChange={(event) => setField('static_ip', event.target.value)}
                />
              ) : (
                <select
                  id="infra-ip"
                  className={`${FIELD_CLASS} font-mono`}
                  value={values.static_ip}
                  disabled={
                    isSaving ||
                    poolLoading ||
                    !values.branch_id ||
                    blockedMessage !== null ||
                    availableIps.length === 0
                  }
                  aria-invalid={Boolean(fieldErrors.static_ip)}
                  aria-describedby={
                    fieldErrors.static_ip ? 'infra-ip-error' : 'infra-ip-hint'
                  }
                  onChange={(event) => setField('static_ip', event.target.value)}
                >
                  <option value="">
                    {!values.branch_id
                      ? 'Select a branch first'
                      : poolLoading
                        ? 'Loading reserved IPs…'
                        : blockedMessage
                          ? 'No router is configured'
                          : availableIps.length === 0
                            ? 'No available reserved IPs'
                            : 'Select an available IP…'}
                  </option>
                  {subnetPools.length > 0
                    ? subnetPools
                        .filter((item) => item.available_ips.length > 0)
                        .map((item) => (
                          <optgroup
                            key={item.subnet}
                            label={`${item.server_name || item.interface || 'Hotspot'} · ${item.subnet} (gw ${item.gateway})`}
                          >
                            {item.available_ips.map((ip) => (
                              <option key={ip} value={ip}>
                                {ip}
                              </option>
                            ))}
                          </optgroup>
                        ))
                    : availableIps.map((ip) => (
                        <option key={ip} value={ip}>
                          {ip}
                        </option>
                      ))}
                </select>
              )}
              <p className="m-0 text-xs text-[var(--muted)]" id="infra-ip-hint">
                {adoptExisting
                  ? 'Uses the IP already configured on the device. Reserved-pool availability and the DHCP reservation write are skipped.'
                  : (branchSubnetHint ??
                    'Available IPs come from the first 20 hosts after the gateway.')}
              </p>
              <FieldError message={fieldErrors.static_ip} id="infra-ip-error" />
            </>
          ) : (
            <div
              id="infra-ip"
              className="rounded-lg border border-dashed border-[var(--text)] bg-[var(--bg-soft)] px-3.5 py-2.5 text-sm text-[var(--muted)]"
            >
              No IP required — this switch inherits its online status from its
              parent device.
            </div>
          )}
          {poolError && !adoptExisting ? (
            <p className="m-0 text-xs text-[var(--danger)]">{poolError}</p>
          ) : null}
        </div>

        {requiresIp ? (
          <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-[var(--text)] bg-[var(--bg-soft)] px-3.5 py-2.5 text-sm sm:col-span-2">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={values.adopt_existing}
              disabled={isSaving}
              onChange={(event) =>
                setField('adopt_existing', event.target.checked)
              }
            />
            <span>
              <span className="block font-semibold text-[var(--main-dark)]">
                Device is already configured on the router
              </span>
              <span className="block text-xs text-[var(--muted)]">
                Adopt it with the IP it already uses (e.g. 10.20.0.2 or a
                management IP). Skips the reserved-pool and DHCP-reservation
                checks.
              </span>
            </span>
          </label>
        ) : null}

        <div className="flex items-center gap-3 rounded-xl border border-[var(--text)] bg-[var(--bg-soft)] p-3 sm:col-span-2">
          <img
            src={preset.image}
            alt={preset.label}
            className="h-16 w-28 shrink-0 object-contain"
          />
          <div>
            <p className="m-0 text-sm font-semibold text-[var(--main-dark)]">
              {preset.label}
            </p>
            <p className="m-0 text-xs text-[var(--muted)]">
              {preset.kindLabel}
              {selectedParent
                ? ` → connected under ${selectedParent.name}`
                : ' → choose a parent device above'}
            </p>
          </div>
        </div>

        <div className="mt-2 flex flex-col-reverse gap-2 sm:col-span-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={isSaving}
            className={`${styles.button.secondary} !text-gray-500`}
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={
              isSaving ||
              (!adoptExisting && blockedMessage !== null) ||
              (!adoptExisting && !routerConfigured) ||
              (requiresIp && !adoptExisting && availableIps.length === 0)
            }
            className={styles.button.primarySmall}
          >
            {isSaving
              ? isEditing
                ? 'Saving…'
                : 'Adding…'
              : isEditing
                ? 'Save changes'
                : 'Add device'}
          </button>
        </div>
      </form>
    </ModelBase>
  )
}
