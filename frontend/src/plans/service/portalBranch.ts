/** Remember the branch portal the customer came from so /status can link back. */

const LAST_BRANCH_KEY = 'kubifa:last-branch-portal'
const LAST_PORTAL_MAC_KEY = 'kubifa:last-portal-mac'
const LEGACY_BRANCH_KEY = 'kubifa:last-branch-id'

export interface PortalBranchIdentity {
  branchId?: number
  branchSlug: string
  portalKey: string
}

export function portalPath(identity: PortalBranchIdentity): string {
  return `/${identity.branchSlug}/${identity.portalKey}`
}

export function rememberPortalMac(mac: string | null | undefined): void {
  const value = String(mac ?? '').trim()
  if (!value) return
  try {
    window.sessionStorage.setItem(LAST_PORTAL_MAC_KEY, value)
  } catch {
    // Storage may be blocked in private browsing; the session cookie fallback
    // still lets the portal identify the device.
  }
}

export function readLastPortalMac(): string {
  try {
    return (window.sessionStorage.getItem(LAST_PORTAL_MAC_KEY) ?? '').trim()
  } catch {
    return ''
  }
}

export function rememberPortalBranch(
  identity: PortalBranchIdentity | string,
  portalKey?: string,
): void {
  const value: PortalBranchIdentity =
    typeof identity === 'string'
      ? { branchSlug: identity, portalKey: portalKey ?? '' }
      : identity
  if (!value.branchSlug || !value.portalKey) return
  try {
    window.sessionStorage.setItem(LAST_BRANCH_KEY, JSON.stringify(value))
  } catch {
    // Storage may be blocked in private browsing; the URL hint still works.
  }
}

export function readLastPortalBranch(): PortalBranchIdentity | null {
  try {
    const raw = window.sessionStorage.getItem(LAST_BRANCH_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<PortalBranchIdentity>
    if (
      typeof parsed.branchSlug !== 'string' ||
      typeof parsed.portalKey !== 'string' ||
      !parsed.branchSlug ||
      !parsed.portalKey
    ) {
      return null
    }
    return {
      branchId:
        typeof parsed.branchId === 'number' && parsed.branchId > 0
          ? parsed.branchId
          : undefined,
      branchSlug: parsed.branchSlug,
      portalKey: parsed.portalKey,
    }
  } catch {
    return null
  }
}

export function readLegacyPortalBranchId(): number | null {
  try {
    const parsed = Number(window.sessionStorage.getItem(LEGACY_BRANCH_KEY))
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null
  } catch {
    return null
  }
}
