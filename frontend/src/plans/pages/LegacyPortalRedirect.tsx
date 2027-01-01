import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router-dom'

import { publicBranchService } from '@/plans/service/publicBranchService'

/**
 * Temporary rollout shim for old `/b/<branch-id>` links.
 *
 * Resolves the non-guessable `/<branch-slug>/<portal-key>` identity from the
 * backend and replaces the URL while preserving any nested pay/session path
 * and query string (ExpressPay appends order-id/token query params).
 */
export function LegacyPortalRedirect() {
  const { branchId: rawBranchId } = useParams<{ branchId: string }>()
  const location = useLocation()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const branchId = Number(rawBranchId)
    if (!Number.isInteger(branchId) || branchId <= 0) {
      navigate('/', { replace: true })
      return
    }
    let cancelled = false
    const controller = new AbortController()
    publicBranchService
      .resolveLegacy(branchId, controller.signal)
      .then((branch) => {
        if (cancelled) return
        const nested = location.pathname.replace(/^\/b\/[^/]+/, '')
        navigate(
          `/${branch.branch_slug}/${branch.portal_key}${nested}${location.search}`,
          { replace: true },
        )
      })
      .catch(() => {
        if (cancelled) return
        setError('This hotspot portal link is no longer available.')
      })
    return () => {
      cancelled = true
      controller.abort()
    }
  }, [location.pathname, location.search, navigate, rawBranchId])

  if (error) {
    return (
      <p role="alert" className="m-0 text-sm text-white/80">
        {error}
      </p>
    )
  }
  return (
    <p role="status" className="m-0 text-sm text-white/70">
      Opening the hotspot portal...
    </p>
  )
}
