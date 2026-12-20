/**
 * Templates API (`/api/v1/templates`).
 *
 * Mirrors `branches/service/branchService.ts`: one `apiFetch` wrapper call per
 * endpoint and typed payloads that match the backend DTOs exactly.
 */

import { ApiError, apiFetch } from '@/core/api/client'

export interface Template {
  id: number
  name: string
  filename: string
  /** Raw stored HTML, still containing `{{PORTAL_BASE_URL}}`. */
  content: string
  /** Same HTML with PORTAL_BASE_URL injected. */
  rendered: string
  is_default: boolean
  hash: string
  md5: string
  byte_size: number
  line_count: number
  placeholder_count: number
  created_at: string | null
  updated_at: string | null
}

export interface TemplateCreateInput {
  name: string
  filename: string
  content: string
}

export interface TemplateUpdateInput {
  name?: string
  content?: string
}

export interface TemplateApplyTarget {
  device_id: number
  host_ip: string
  ok: boolean
  bytes_written: number
  error: string | null
}

export interface TemplateApplyResult {
  template_id: number
  filename: string
  portal_base_url: string
  applied: number
  results: TemplateApplyTarget[]
}

export const templateService = {
  list(signal?: AbortSignal): Promise<Template[]> {
    return apiFetch<Template[]>('/templates', { signal })
  },

  get(id: number, signal?: AbortSignal): Promise<Template> {
    return apiFetch<Template>(`/templates/${id}`, { signal })
  },

  create(input: TemplateCreateInput): Promise<Template> {
    return apiFetch<Template>('/templates', { method: 'POST', body: input })
  },

  update(id: number, input: TemplateUpdateInput): Promise<Template> {
    return apiFetch<Template>(`/templates/${id}`, { method: 'PUT', body: input })
  },

  remove(id: number): Promise<null> {
    return apiFetch<null>(`/templates/${id}`, { method: 'DELETE' })
  },

  /** Injects PORTAL_BASE_URL server-side and pushes to the selected devices. */
  apply(id: number, deviceIds: number[]): Promise<TemplateApplyResult> {
    return apiFetch<TemplateApplyResult>(`/templates/${id}/apply`, {
      method: 'POST',
      body: { device_ids: deviceIds },
    })
  },
}

/** Human-friendly error text for banners and modal alerts. */
export function templateErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Something went wrong. Please try again.'
}
