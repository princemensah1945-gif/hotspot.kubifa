/** Remember the branch the customer came from so /status can link back. */

const LAST_BRANCH_KEY = 'kubifa:last-branch-id'

export function rememberPortalBranch(branchId: number): void {
  if (!Number.isInteger(branchId) || branchId <= 0) return
  try {
    window.sessionStorage.setItem(LAST_BRANCH_KEY, String(branchId))
  } catch {
    // Storage may be blocked in private browsing; the URL hint still works.
  }
}

export function readLastPortalBranch(): number | null {
  try {
    const raw = window.sessionStorage.getItem(LAST_BRANCH_KEY)
    const parsed = Number(raw)
    return Number.isInteger(parsed) && parsed > 0 ? parsed : null
  } catch {
    return null
  }
}
