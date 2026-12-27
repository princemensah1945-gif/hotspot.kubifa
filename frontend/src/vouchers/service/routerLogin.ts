/**
 * Router-login handoff shared by the voucher card and the free-trial claim.
 *
 * The backend returns a short-lived credential pair plus a server-derived
 * allowlisted router login URL. The browser only ever submits to that returned
 * URL; it never trusts `?login=` from the portal query string, and never sends
 * the old 5-character username or a blank password.
 */

function isPrivateRouterHost(hostname: string): boolean {
  const host = hostname.replace(/^\[|\]$/g, '').toLowerCase()
  if (host.includes(':')) {
    return (
      host === '::1' ||
      host.startsWith('fc') ||
      host.startsWith('fd') ||
      host.startsWith('fe80')
    )
  }
  const parts = host.split('.')
  if (parts.length !== 4 || parts.some((part) => !/^\d{1,3}$/.test(part))) {
    return false
  }
  const octets = parts.map(Number)
  if (octets.some((value) => value < 0 || value > 255)) return false
  const [first, second] = octets
  if (first === undefined || second === undefined) return false
  return (
    first === 10 ||
    first === 127 ||
    (first === 192 && second === 168) ||
    (first === 172 && second >= 16 && second <= 31) ||
    (first === 169 && second === 254)
  )
}

export function parseAllowedRouterLoginUrl(raw: string): string {
  const url = new URL(raw)
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error('Router login endpoint must use HTTP(S)')
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new Error('Router login endpoint contains disallowed parts')
  }
  if (url.pathname !== '/login') {
    throw new Error('Router login endpoint path is not allowed')
  }
  if (!isPrivateRouterHost(url.hostname)) {
    throw new Error('Router login endpoint host is not a private hotspot address')
  }
  return url.toString()
}

/** Build the post-login /status URL, optionally carrying the handoff token. */
export function buildStatusDestination(token?: string | null): string {
  const url = new URL('/status', window.location.origin)
  if (token) url.searchParams.set('token', token)
  return url.toString()
}

/** Post the hotspot login form to the router and let it redirect to `dst`. */
export function submitToRouter(
  loginUrl: string,
  username: string,
  password: string,
  dst: string,
): void {
  const form = document.createElement('form')
  form.method = 'post'
  form.action = loginUrl
  const fields: Record<string, string> = {
    username,
    password,
    dst,
    popup: 'false',
  }
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement('input')
    input.type = 'hidden'
    input.name = name
    input.value = value
    form.appendChild(input)
  }
  document.body.appendChild(form)
  form.submit()
  form.remove()
}
