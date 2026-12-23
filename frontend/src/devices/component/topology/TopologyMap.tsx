import { Eye, Pencil, Trash2 } from 'lucide-react'
import { useMemo } from 'react'

import type { TopologyEdge, TopologyNode } from '@/devices/service/deviceService'
import { hardwareFor } from '@/devices/component/topology/hardware'
import {
  topologyStatusLabel,
  topologyStatusTone,
} from '@/devices/component/topology/topologyStatus'
import { StatusBadge } from '@/core/ui/status'
import { ThreeDotMenu } from '@/core/ui/threedotmenu'

const NODE_WIDTH = 196
const NODE_HEIGHT = 148
const H_GAP = 104
const V_GAP = 30
const PADDING = 24

interface Point {
  x: number
  y: number
}

interface Layout {
  positions: Map<string, Point>
  width: number
  height: number
}

function computeLayout(nodes: TopologyNode[]): Layout {
  const byKey = new Map(nodes.map((node) => [node.key, node]))
  const children = new Map<string, string[]>()
  const roots: string[] = []

  for (const node of nodes) {
    if (node.parent_key && byKey.has(node.parent_key)) {
      const list = children.get(node.parent_key) ?? []
      list.push(node.key)
      children.set(node.parent_key, list)
    } else {
      roots.push(node.key)
    }
  }

  const sortKeys = (keys: string[]) =>
    [...keys].sort((left, right) => {
      const a = byKey.get(left)
      const b = byKey.get(right)
      if (!a || !b) return 0
      if (a.branch_id !== b.branch_id) return a.branch_id - b.branch_id
      return a.id - b.id
    })

  const positions = new Map<string, Point>()
  const placed = new Set<string>()
  let cursorY = PADDING

  const place = (key: string, depth: number, stack: Set<string>): number => {
    if (positions.has(key)) {
      const point = positions.get(key)
      return point ? point.y + NODE_HEIGHT / 2 : cursorY
    }
    if (stack.has(key)) {
      return cursorY + NODE_HEIGHT / 2
    }
    const nextStack = new Set(stack)
    nextStack.add(key)

    const childKeys = sortKeys(children.get(key) ?? []).filter(
      (child) => !nextStack.has(child),
    )
    let centerY: number
    if (childKeys.length === 0) {
      centerY = cursorY + NODE_HEIGHT / 2
      cursorY += NODE_HEIGHT + V_GAP
    } else {
      const childCenters = childKeys.map((child) =>
        place(child, depth + 1, nextStack),
      )
      const firstCenter = childCenters[0] ?? cursorY + NODE_HEIGHT / 2
      const lastCenter = childCenters[childCenters.length - 1] ?? firstCenter
      centerY = (firstCenter + lastCenter) / 2
    }

    const x = PADDING + depth * (NODE_WIDTH + H_GAP)
    positions.set(key, { x, y: centerY - NODE_HEIGHT / 2 })
    placed.add(key)
    return centerY
  }

  for (const root of sortKeys(roots)) {
    place(root, 0, new Set())
  }
  // Orphans / cycle survivors still render in a first column.
  for (const node of nodes) {
    if (!placed.has(node.key)) {
      place(node.key, 0, new Set())
    }
  }

  let maxX = 0
  let maxY = 0
  for (const point of positions.values()) {
    maxX = Math.max(maxX, point.x + NODE_WIDTH)
    maxY = Math.max(maxY, point.y + NODE_HEIGHT)
  }
  return {
    positions,
    width: Math.max(maxX + PADDING, 320),
    height: Math.max(maxY + PADDING, 220),
  }
}

function edgePath(source: Point, target: Point): string {
  const x1 = source.x + NODE_WIDTH
  const y1 = source.y + NODE_HEIGHT / 2
  const x2 = target.x
  const y2 = target.y + NODE_HEIGHT / 2
  const bend = Math.max(40, (x2 - x1) / 2)
  return `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`
}

export interface TopologyMapProps {
  nodes: TopologyNode[]
  edges: TopologyEdge[]
  selectedKey: string | null
  onSelect: (key: string) => void
  onView?: (node: TopologyNode) => void
  onEdit?: (node: TopologyNode) => void
  onDelete?: (node: TopologyNode) => void
}

export function TopologyMap({
  nodes,
  edges,
  selectedKey,
  onSelect,
  onView,
  onEdit,
  onDelete,
}: TopologyMapProps) {
  const layout = useMemo(() => computeLayout(nodes), [nodes])

  if (nodes.length === 0) {
    return (
      <div className="grid min-h-[260px] place-items-center px-6 py-10 text-center">
        <div>
          <p className="m-0 font-semibold text-[var(--main-dark)]">
            No topology nodes yet
          </p>
          <p className="m-0 mt-1 text-sm text-[var(--muted)]">
            Add a MikroTik router in the Device Registry, then add switches, APs
            and PtP radios here.
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="overflow-auto p-2">
      <div
        className="relative"
        style={{ width: layout.width, height: layout.height, minWidth: layout.width }}
      >
        <svg
          width={layout.width}
          height={layout.height}
          className="pointer-events-none absolute inset-0"
          aria-hidden="true"
        >
          {edges.map((edge) => {
            const source = layout.positions.get(edge.source)
            const target = layout.positions.get(edge.target)
            if (!source || !target) return null
            const tone = edge.online
              ? 'topology-edge topology-edge-online'
              : edge.status === 'UNKNOWN'
                ? 'topology-edge topology-edge-unknown'
                : 'topology-edge topology-edge-offline'
            return (
              <path
                key={`${edge.source}->${edge.target}`}
                d={edgePath(source, target)}
                className={tone}
              />
            )
          })}
        </svg>

        {nodes.map((node) => {
          const point = layout.positions.get(node.key)
          if (!point) return null
          const preset = hardwareFor(node.device_type)
          const selected = selectedKey === node.key
          const hasMenu =
            node.kind === 'infrastructure' &&
            Boolean(onView || onEdit || onDelete)
          return (
            <div
              key={node.key}
              className={`absolute flex flex-col bg-[var(--bg-soft)] p-2.5 shadow-sm transition hover:bg-[color-mix(in_srgb,var(--accent)_8%,var(--bg-soft))] ${
                selected ? 'ring-2 ring-[var(--accent)]' : ''
              }`}
              style={{
                left: point.x,
                top: point.y,
                width: NODE_WIDTH,
                height: NODE_HEIGHT,
              }}
            >
              <button
                type="button"
                onClick={() => onSelect(node.key)}
                aria-pressed={selected}
                className="flex flex-col text-left"
                title={`${node.device_type_label} · ${node.name}`}
              >
                <div className="flex items-start justify-between gap-1">
                  <span className="min-w-0 flex-1 truncate text-[10px] font-semibold uppercase tracking-[0.06em] text-[var(--muted)]">
                    {preset.kindLabel}
                  </span>
                  <StatusBadge
                    label={topologyStatusLabel(node)}
                    tone={topologyStatusTone(node)}
                  />
                </div>
                <img
                  src={preset.image}
                  alt={preset.label}
                  className="my-1 h-[58px] w-full object-contain"
                  loading="lazy"
                />
              </button>

              <div className="mt-auto flex items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => onSelect(node.key)}
                  aria-pressed={selected}
                  className="min-w-0 flex-1 text-left"
                >
                  <p className="m-0 truncate text-[12px] font-semibold text-[var(--main-dark)]">
                    {node.name}
                  </p>
                  <p className="m-0 truncate font-mono text-[10px] text-[var(--muted)]">
                    {node.ip ?? 'No IP'}
                  </p>
                </button>

                {hasMenu ? (
                  <div
                    className="shrink-0"
                    onClick={(event) => event.stopPropagation()}
                  >
                    <ThreeDotMenu
                      fixed
                      label={`Actions for ${node.name}`}
                      panelClassName="w-36 p-2"
                      triggerClassName="!h-6 !w-6 !rounded-md"
                    >
                      {(close) => (
                        <div className="grid gap-1">
                          {onView ? (
                            <button
                              type="button"
                              onClick={() => {
                                close()
                                onView(node)
                              }}
                              className="inline-flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs font-semibold text-[var(--main-dark)] transition hover:bg-[var(--bg-soft)]"
                            >
                              <Eye
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                              View
                            </button>
                          ) : null}
                          {onEdit ? (
                            <button
                              type="button"
                              onClick={() => {
                                close()
                                onEdit(node)
                              }}
                              className="inline-flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs font-semibold text-[var(--main-dark)] transition hover:bg-[var(--bg-soft)]"
                            >
                              <Pencil
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                              Edit
                            </button>
                          ) : null}
                          {onDelete ? (
                            <button
                              type="button"
                              onClick={() => {
                                close()
                                onDelete(node)
                              }}
                              className="inline-flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-xs font-semibold text-[var(--danger)] transition hover:bg-[color-mix(in_srgb,var(--danger)_8%,white)]"
                            >
                              <Trash2
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                              Delete
                            </button>
                          ) : null}
                        </div>
                      )}
                    </ThreeDotMenu>
                  </div>
                ) : null}
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
