import { request } from '../api/client'
import type { AuthUser } from './types'

let refreshInFlight: Promise<AuthUser> | null = null

/** Coalesce concurrent refresh calls so two tabs or a 401 retry share one rotation. */
export function refreshSession(): Promise<AuthUser> {
  if (!refreshInFlight) {
    refreshInFlight = request<AuthUser>('/api/v1/auth/refresh', { method: 'POST' }).finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}
