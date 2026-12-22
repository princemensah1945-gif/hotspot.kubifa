/** Topology polling hook for the Devices page. */

import { useCallback, useEffect, useRef, useState } from 'react'

import {
  deviceErrorMessage,
  deviceService,
  type TopologyEdge,
  type TopologyNode,
} from '@/devices/service/deviceService'

const POLL_INTERVAL_MS = 15_000

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseTopologyResult {
  nodes: TopologyNode[]
  edges: TopologyEdge[]
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function useTopology(): UseTopologyResult {
  const [nodes, setNodes] = useState<TopologyNode[]>([])
  const [edges, setEdges] = useState<TopologyEdge[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    deviceService
      .topology(undefined, controller.signal)
      .then((response) => {
        if (!active) return
        setNodes(response.nodes)
        setEdges(response.edges)
        setError(null)
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(deviceErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [reloadKey])

  useEffect(() => {
    const timer = window.setInterval(() => {
      setReloadKey((key) => key + 1)
    }, POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [])

  const refresh = useCallback(() => {
    setReloadKey((key) => key + 1)
  }, [])

  return { nodes, edges, isLoading, error, refresh }
}
