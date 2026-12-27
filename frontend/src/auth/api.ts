import { ApiError, request } from '../api/client'
import type { AuthUser } from './types'

export interface AuthPolicy {
  password_min_length: number
}

function fetchMe(): Promise<AuthUser> {
  return request<AuthUser>('/api/v1/me')
}

let refreshInFlight: Promise<AuthUser> | null = null

export function refreshSession(): Promise<AuthUser> {
  if (!refreshInFlight) {
    refreshInFlight = request<AuthUser>('/api/v1/auth/refresh', { method: 'POST' }).finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

export function fetchAuthPolicy(): Promise<AuthPolicy> {
  return request<AuthPolicy>('/api/v1/auth/policy')
}

export function register(
  email: string,
  password: string,
  displayName: string,
): Promise<AuthUser> {
  return request<AuthUser>('/api/v1/auth/register', {
    method: 'POST',
    body: JSON.stringify({
      email,
      password,
      display_name: displayName,
    }),
  })
}

export function login(email: string, password: string): Promise<AuthUser> {
  return request<AuthUser>('/api/v1/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function logout(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>('/api/v1/auth/logout', { method: 'POST' })
}

/** Load the current user. On 401, try one silent refresh, then retry /me once. */
export async function fetchMeOrNull(): Promise<AuthUser | null> {
  try {
    return await fetchMe()
  } catch (err) {
    if (!(err instanceof ApiError) || err.status !== 401) throw err
  }
  try {
    await refreshSession()
    return await fetchMe()
  } catch (err) {
    if (err instanceof ApiError && err.status === 401) return null
    throw err
  }
}
