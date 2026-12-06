import type { Discovery, FeedResponse, PipelineRunResponse } from '../types/discovery'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    headers: {
      Accept: 'application/json',
      ...(init?.headers ?? {}),
    },
    ...init,
  })
  if (!response.ok) {
    const detail = await response.text()
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

export function fetchFeed(limit = 20): Promise<FeedResponse> {
  return request<FeedResponse>(`/api/v1/feed?limit=${limit}`)
}

export function fetchDiscovery(id: string): Promise<Discovery> {
  return request<Discovery>(`/api/v1/discoveries/${id}`)
}

export function runPipeline(): Promise<PipelineRunResponse> {
  return request<PipelineRunResponse>('/api/v1/pipeline/run', { method: 'POST' })
}
