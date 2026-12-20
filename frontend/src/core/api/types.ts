/**
 * HTTP contracts mirrored from the backend Pydantic schemas
 * (`backend/app/admin/schemas.py`). Keep these in sync with the API.
 */

export interface TokenResponse {
  access_token: string
  refresh_token: string
  token_type: string
  /** Access-token lifetime in seconds. */
  expires_in: number
  /** Refresh-token lifetime in seconds. */
  refresh_expires_in: number
}

export interface AdminProfile {
  id: number
  email: string
  phone: string | null
  is_active: boolean
}

export interface LoginPayload {
  identifier: string
  password: string
}
