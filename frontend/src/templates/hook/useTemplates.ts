/** Template list state: load, refresh, and action error text. */

import { useCallback, useEffect, useState } from 'react'

import {
  templateErrorMessage,
  templateService,
  type Template,
} from '@/templates/service/templateService'

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export interface UseTemplatesResult {
  templates: Template[]
  isLoading: boolean
  error: string | null
  refresh: () => void
}

export function useTemplates(): UseTemplatesResult {
  const [templates, setTemplates] = useState<Template[]>([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setIsLoading(true)
    templateService
      .list(controller.signal)
      .then((rows) => {
        if (active) {
          setTemplates(rows)
          setError(null)
        }
      })
      .catch((caught: unknown) => {
        if (!active || isAbortError(caught)) return
        setError(templateErrorMessage(caught))
      })
      .finally(() => {
        if (active) setIsLoading(false)
      })

    return () => {
      active = false
      controller.abort()
    }
  }, [reloadKey])

  const refresh = useCallback(() => setReloadKey((value) => value + 1), [])

  return { templates, isLoading, error, refresh }
}
