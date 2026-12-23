import { useEffect, useMemo, useState } from 'react'

import { styles } from '@/core/global_theme/styles'
import { StatusBadge } from '@/core/ui/status'
import { DeviceConfirmModel } from '@/devices/component/DeviceConfirmModel'
import { NodeDetail } from '@/devices/component/topology/DeviceTopologySection'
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
import { useDeviceBranches } from '@/devices/hook/useDeviceBranches'
import { useTopology } from '@/devices/hook/useTopology'
import {
  deviceErrorMessage,
  deviceService,
  type Device,
  type TopologyNode,
} from '@/devices/service/deviceService'

export interface TopologyTabProps {
  device: Device
}

export function TopologyTab({ device }: TopologyTabProps) {
  const { nodes, edges, isLoading, error, refresh } = useTopology()
  const { branches } = useDeviceBranches()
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

  const branchNodes = useMemo(
    () => nodes.filter((node) => node.branch_id === device.branch_id),
    [nodes, device.branch_id],
  )
  const branchKeys = useMemo(
    () => new Set(branchNodes.map((node) => node.key)),
    [branchNodes],
  )
  const branchEdges = useMemo(
    () =>
      edges.filter(
        (edge) => branchKeys.has(edge.source) && branchKeys.has(edge.target),
      ),
    [edges, branchKeys],
  )

  useEffect(() => {
    if (selectedKey && branchKeys.has(selectedKey)) return
    const routerNode = branchNodes.find(
      (node) => node.kind === 'router' && node.id === device.id,
    )
    setSelectedKey(routerNode?.key ?? branchNodes[0]?.key ?? null)
  }, [selectedKey, branchNodes, branchKeys, device.id])

  const selectedNode =
    branchNodes.find((node) => node.key === selectedKey) ?? null
  const latestCheck = useMemo(() => latestLastCheck(branchNodes), [branchNodes])

  return (
    <section className="bg-[var(--bg-main)] shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4">
        <div>
          <h2 className={`m-0 ${styles.text.h2}`}>Infrastructure Topology</h2>
          <p className="m-0 mt-0.5 text-xs text-[var(--muted)]">
            {device.branch_name ?? `Branch #${device.branch_id}`} · router → switch →
            AP / PtP
          </p>
          <p className="m-0 mt-0.5 text-[11px] text-[var(--muted)]">
            Status cached · last checked: {formatLastCheck(latestCheck)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setEditingNode(null)
              setIsModalOpen(true)
            }}
            className={styles.button.primarySmall}
          >
            Add device
          </button>
          <button
            type="button"
            onClick={refresh}
            disabled={isLoading}
            className={styles.button.secondary}
          >
            Refresh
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

      <div className="grid gap-0 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-h-[280px]">
          {isLoading && branchNodes.length === 0 ? (
            <div className="grid min-h-[280px] place-items-center text-sm text-[var(--muted)]">
              Loading topology…
            </div>
          ) : (
            <TopologyMap
              nodes={branchNodes}
              edges={branchEdges}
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
              No topology nodes for this branch yet.
            </div>
          )}

          <div>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="m-0 text-sm font-semibold text-[var(--main-dark)]">
                Hardware gallery
              </h3>
              <span className="text-xs text-[var(--muted)]">
                {branchNodes.length} device{branchNodes.length === 1 ? '' : 's'}
              </span>
            </div>
            <div className="flex max-h-[320px] flex-col gap-2 overflow-y-auto pr-1">
              {branchNodes.map((node) => {
                const preset = hardwareFor(node.device_type)
                return (
                  <button
                    key={node.key}
                    type="button"
                    onClick={() => setSelectedKey(node.key)}
                    className="flex items-center gap-3 bg-[var(--bg-soft)] p-2 text-left transition hover:bg-[color-mix(in_srgb,var(--accent)_8%,var(--bg-soft))]"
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
            </div>
          </div>
        </aside>
      </div>

      <InfrastructureDeviceFormModal
        key={editingNode ? `edit-${editingNode.key}` : 'add'}
        open={isModalOpen || editingNode !== null}
        branches={branches}
        nodes={nodes}
        defaultBranchId={device.branch_id}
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
