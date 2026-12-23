import { styles } from '@/core/global_theme/styles'
import { ModelBase } from '@/core/ui/model_base'
import { StatusBadge } from '@/core/ui/status'
import type { TopologyNode } from '@/devices/service/deviceService'
import { hardwareFor } from '@/devices/component/topology/hardware'
import {
  formatLastCheck,
  topologyStatusLabel,
  topologyStatusTone,
} from '@/devices/component/topology/topologyStatus'

interface InfrastructureNodeViewModalProps {
  node: TopologyNode | null
  onClose: () => void
  onEdit?: (node: TopologyNode) => void
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="m-0 text-[var(--muted)]">{label}</dt>
      <dd className="m-0 text-right font-medium text-[var(--main-dark)]">
        {value}
      </dd>
    </div>
  )
}

export function InfrastructureNodeViewModal({
  node,
  onClose,
  onEdit,
}: InfrastructureNodeViewModalProps) {
  if (!node) return null
  const preset = hardwareFor(node.device_type)
  const parentLink = node.parent_name
    ? `${node.parent_name}${node.parent_ip ? ` (${node.parent_ip})` : ''}`
    : '—'

  return (
    <ModelBase
      open
      title={node.name}
      description={node.device_type_label}
      titleId="infrastructure-node-view-title"
      onClose={onClose}
      panelClassName="md:max-w-md"
    >
      <div className="grid gap-4">
        <div className="grid place-items-center bg-[var(--bg-soft)] p-4">
          <img
            src={preset.image}
            alt={preset.label}
            className="h-28 w-full object-contain"
          />
        </div>

        <div className="flex items-center justify-between gap-3">
          <span className="text-xs font-semibold uppercase tracking-[0.08em] text-[var(--muted)]">
            Status
          </span>
          <StatusBadge
            label={topologyStatusLabel(node)}
            tone={topologyStatusTone(node)}
          />
        </div>

        <dl className="m-0 grid gap-2 text-xs">
          <Row label="IP address" value={node.ip ?? 'No IP'} />
          <Row label="Device type" value={node.device_type_label} />
          <Row label="Parent link" value={parentLink} />
          <Row
            label="Branch"
            value={node.branch_name ?? `Branch #${node.branch_id}`}
          />
          <Row
            label="Latency"
            value={node.latency_ms === null ? '—' : `${node.latency_ms} ms`}
          />
          <Row label="Last checked" value={formatLastCheck(node.last_check)} />
        </dl>

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <button
            type="button"
            onClick={onClose}
            className={`${styles.button.secondary} !text-gray-500`}
          >
            Close
          </button>
          {onEdit ? (
            <button
              type="button"
              onClick={() => {
                onClose()
                onEdit(node)
              }}
              className={styles.button.primarySmall}
            >
              Edit device
            </button>
          ) : null}
        </div>
      </div>
    </ModelBase>
  )
}
