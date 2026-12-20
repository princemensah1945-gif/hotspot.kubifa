/**
 * Field validation shared by the login form and its hook.
 * Limits mirror `backend/app/admin/schemas.py`.
 */

export function validateIdentifier(raw: string): string | undefined {
  const value = raw.trim()
  if (value.length === 0) return 'Enter your email address or phone number.'
  if (value.length < 3) return 'Must be at least 3 characters.'
  if (value.length > 320) return 'Must be 320 characters or fewer.'
  return undefined
}

export function validatePassword(raw: string): string | undefined {
  if (raw.length === 0) return 'Enter your password.'
  if (raw.length > 256) return 'Must be 256 characters or fewer.'
  return undefined
}
