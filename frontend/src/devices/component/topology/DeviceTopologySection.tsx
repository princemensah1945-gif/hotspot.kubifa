import { Plus } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import type { Branch } from '@/branches/service/branchService'
import { styles } from '@/core/global_theme/styles'
import { StatusBadge } from '@/core/ui/status'
import { useTopology } from '@/devices/hook/useTopology'
import {
  deviceErrorMessage,
  deviceService,
  type TopologyNode,
} from '@/devices/service/deviceService'
import { DeviceConfirmModel } from '@/devices/component/DeviceConfirmModel'
import { hardwareFor } from '@/devices/component/topology/hardware'
import { InfrastructureDeviceFormModal } from '@/devices/component/topology/InfrastructureDeviceFormModal'
import { InfrastructureNodeViewModal } from '@/devices/component/topology/InfrastructureNodeViewModal'
import { TopologyMap } from '@/devices/component/topology/TopologyMap'
import {
  formatLastCheck,
  latestLastCheck,
  topologyStatusLabel,
  topologyStatusTone,
} from '@/devices/component/topology/topologyStatus'

function formatLatency(value: number | null): string {
  return value === null ? '—' : `${value} ms`
}

export interface DeviceTopologySectionProps {
  branches: Branch[]
}

export function DeviceTopologySection({ branches }: DeviceTopologySectionProps) {
  const { nodes, edges, isLoading, error, refresh } = useTopology()
  const [branchFilter, setBranchFilter] = useState<string>('')
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editingNode, setEditingNode] = useState<TopologyNode | null>(null)
  const [viewingNode, setViewingNode] = useState<TopologyNode | null>(null)
  const [deletingNode, setDeletingNode] = useState<TopologyNode | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  function handleViewNode(node: TopologyNode) {
    setSelectedKey(node.key)
    setViewingNode(node)
  }

  async function handleDeleteNode() {
    if (!deletingNode) return
    setIsDeleting(true)
    setDeleteError(null)
    try {
      await deviceService.removeInfrastructure(deletingNode.id)
      if (selectedKey === deletingNode.key) setSelectedKey(null)
      setDeletingNode(null)
      refresh()
    } catch (caught: unknown) {
      setDeleteError(deviceErrorMessage(caught))
    } finally {
      setIsDeleting(false)
    }
  }

  const visibleNodes = useMemo(() => {
    const branchId = Number(branchFilter)
    if (!branchId) return nodes
    return nodes.filter((node) => node.branch_id === branchId)
  }, [nodes, branchFilter])

  const visibleKeys = useMemo(
    () => new Set(visibleNodes.map((node) => node.key)),
    [visibleNodes],
  )

  const visibleEdges = useMemo(
    () =>
      edges.filter(
        (edge) => visibleKeys.has(edge.source) && visibleKeys.has(edge.target),
      ),
    [edges, visibleKeys],
  )

  useEffect(() => {
    if (selectedKey && visibleKeys.has(selectedKey)) return
    setSelectedKey(visibleNodes[0]?.key ?? null)
  }, [selectedKey, visibleKeys, visibleNodes])

  const selectedNode =
    visibleNodes.find((node) => node.key === selectedKey) ?? null
  const latestCheck = useMemo(() => latestLastCheck(visibleNodes), [visibleNodes])
  const selectedBranchId = Number(branchFilter) || undefined
  const branchHasRouter =
    !selectedBranchId ||
    visibleNodes.some(
      (node) => node.kind === 'router' && node.branch_id === selectedBranchId,
    )

  return (
    <section className="rounded-2xl border border-[var(--text)] bg-[var(--bg-main)] shadow-sm">
      <div className="flex flex-col gap-3 border-b border-[var(--text)] px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className={`m-0 ${styles.table.title}`}>Infrastructure Topology</h2>
          <p className="m-0 mt-0.5 text-xs text-[var(--muted)]">
            Router → switch → AP / PtP links · moving lines are online
          </p>
          <p className="m-0 mt-0.5 text-[11px] text-[var(--muted)]">
            Status cached · last checked: {formatLastCheck(latestCheck)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter topology by branch"
            className={`${styles.form.input} py-2 text-sm`}
            value={branchFilter}
            onChange={(event) => setBranchFilter(event.target.value)}
          >
            <option value="">All branches</option>
            {branches.map((branch) => (
              <option key={branch.id} value={String(branch.id)}>
                {branch.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => {
              setEditingNode(null)
              setIsModalOpen(true)
            }}
            className="inline-flex items-center gap-2 rounded-lg bg-[var(--accent)] px-3.5 py-2.5 text-sm font-semibold text-white transition hover:bg-[color-mix(in_srgb,var(--accent)_75%,transparent)]"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Infrastructure Device
          </button>
        </div>
      </div>

      {error ? (
        <p
          role="alert"
          className="m-0 border-b border-[color-mix(in_srgb,var(--danger)_30%,transparent)] bg-[color-mix(in_srgb,var(--danger)_8%,white)] px-5 py-3 text-sm text-[var(--danger)]"
        >
          {error}
        </p>
      ) : null}

      {!branchHasRouter ? (
        <p
          role="alert"
          className="m-0 border-b border-[color-mix(in_srgb,var(--pending)_35%,transparent)] bg-[color-mix(in_srgb,var(--pending)_10%,white)] px-5 py-3 text-sm font-semibold text-[color-mix(in_srgb,var(--pending)_65%,black)]"
        >
          No router is configured
        </p>
      ) : null}

      <div className="grid gap-0 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-h-[280px] border-b border-[var(--text)] xl:border-b-0 xl:border-r">
          {isLoading && nodes.length === 0 ? (
            <div className="grid min-h-[280px] place-items-center text-sm text-[var(--muted)]">
              Loading topology…
            </div>
          ) : (
            <TopologyMap
              nodes={visibleNodes}
              edges={visibleEdges}
              selectedKey={selectedKey}
              onSelect={setSelectedKey}
              onView={handleViewNode}
              onEdit={(node) => setEditingNode(node)}
              onDelete={(node) => {
                setDeleteError(null)
                setDeletingNode(node)
              }}
            />
          )}
        </div>

        <aside id="topology-node-detail" className="flex flex-col gap-4 p-4">
          {selectedNode ? (
            <NodeDetail node={selectedNode} />
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--text)] p-4 text-center text-sm text-[var(--muted)]">
              Select or add a device to inspect its hardware details.
            </div>
          )}

          <div>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="m-0 text-sm font-semibold text-[var(--main-dark)]">
                Hardware gallery
              </h3>
              <span className="text-xs text-[var(--muted)]">
                {visibleNodes.length} device{visibleNodes.length === 1 ? '' : 's'}
              </span>
            </div>
            <div className="flex max-h-[320px] flex-col gap-2 overflow-y-auto pr-1">
              {visibleNodes.map((node) => {
                const preset = hardwareFor(node.device_type)
                const selected = node.key === selectedKey
                return (
                  <button
                    key={node.key}
                    type="button"
                    onClick={() => setSelectedKey(node.key)}
                    className={`flex items-center gap-3 rounded-xl border p-2 text-left transition hover:border-[var(--accent)] ${
                      selected
                        ? 'border-[var(--accent)] bg-[color-mix(in_srgb,var(--accent)_6%,white)]'
                        : 'border-[var(--text)]'
                    }`}
                  >
                    <img
                      src={preset.image}
                      alt={preset.label}
                      className="h-10 w-14 shrink-0 object-contain"
                      loading="lazy"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-xs font-semibold text-[var(--main-dark)]">
                        {node.name}
                      </span>
                      <span className="block truncate font-mono text-[10px] text-[var(--muted)]">
                        {node.ip ?? 'No IP'}
                      </span>
                    </span>
                    <StatusBadge
                      label={topologyStatusLabel(node)}
                      tone={topologyStatusTone(node)}
                    />
                  </button>
                )
              })}
              {visibleNodes.length === 0 && !isLoading ? (
                <p className="m-0 text-xs text-[var(--muted)]">
                  No infrastructure hardware listed yet.
                </p>
              ) : null}
            </div>
          </div>
        </aside>
      </div>

      <InfrastructureDeviceFormModal
        key={editingNode ? `edit-${editingNode.key}` : 'add'}
        open={isModalOpen || editingNode !== null}
        branches={branches}
        nodes={nodes}
        defaultBranchId={selectedBranchId}
        editingNode={editingNode}
        onClose={() => {
          setIsModalOpen(false)
          setEditingNode(null)
        }}
        onCreated={refresh}
      />

      <InfrastructureNodeViewModal
        node={viewingNode}
        onClose={() => setViewingNode(null)}
        onEdit={(node) => setEditingNode(node)}
      />

      <DeviceConfirmModel
        open={deletingNode !== null}
        title="Delete infrastructure device?"
        description={
          deletingNode
            ? `"${deletingNode.name}" and its static-IP reservation will be removed. This cannot be undone.`
            : undefined
        }
        confirmLabel="Delete device"
        isBusy={isDeleting}
        error={deleteError}
        onClose={() => {
          if (isDeleting) return
          setDeletingNode(null)
          setDeleteError(null)
        }}
        onConfirm={() => void handleDeleteNode()}
      />
    </section>
  )
}

export function NodeDetail({ node }: { node: TopologyNode }) {
  const preset = hardwareFor(node.device_type)
  const parentLink = node.parent_name
    ? `${node.parent_name}${node.parent_ip ? ` (${node.parent_ip})` : ''}`
    : '— (root router)'

  return (
    <div className="p-3">
      <div className="bg-[var(--bg-soft)] p-3">
        <img
          src={preset.image}
          alt={preset.label}
          className="h-32 w-full object-contain"
        />
      </div>
      <div className="mt-3 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="m-0 truncate text-sm font-semibold text-[var(--main-dark)]">
            {node.name}
          </p>
          <p className="m-0 truncate text-xs text-[var(--muted)]">
            {node.device_type_label}
          </p>
        </div>
        <StatusBadge
          label={topologyStatusLabel(node)}
          tone={topologyStatusTone(node)}
        />
      </div>

      <dl className="m-0 mt-3 grid gap-2 text-xs">
        <DetailRow label="IP address" value={node.ip ?? 'No IP'} mono />
        <DetailRow label="Parent link" value={parentLink} />
        <DetailRow label="Latency" value={formatLatency(node.latency_ms)} mono />
        <DetailRow label="Branch" value={node.branch_name ?? `Branch #${node.branch_id}`} />
        <DetailRow label="Last checked" value={formatLastCheck(node.last_check)} />
      </dl>
    </div>
  )
}

function DetailRow({
  label,
  value,
  mono = false,
}: {
  label: string
  value: string
  mono?: boolean
}) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="m-0 text-[var(--muted)]">{label}</dt>
      <dd
        className={`m-0 text-right text-[var(--main-dark)] ${mono ? 'font-mono' : ''}`}
      >
        {value}
      </dd>
    </div>
  )
}
