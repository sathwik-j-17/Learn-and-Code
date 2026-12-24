import type {
  ChatMessage,
  ChatResponse,
  DeepDiveResponse,
  FeedFilter,
  FeedResponse,
  ItemDetail,
  PipelineRunResponse,
  RelatedPapersResponse,
  SearchResponse,
  SummarizeResponse,
  WebQuota,
} from '../types/discovery'

// Dev (`npm run dev`): the API runs separately on :8000. Production build: the API serves
// this app, so default to same-origin relative URLs. VITE_API_URL overrides both; an
// explicit empty string also means same-origin. Trailing slashes are dropped.
const API_URL = (
  import.meta.env.VITE_API_URL ?? (import.meta.env.PROD ? '' : 'http://localhost:8000')
).replace(/\/+$/, '')

export class ApiError extends Error {
  status: number
  /** Seconds the server asked us to wait before retrying (Retry-After), if it sent one. */
  retryAfter?: number

  constructor(status: number, message: string, retryAfter?: number) {
    super(message)
    this.status = status
    this.retryAfter = retryAfter
  }
}

const DEFAULT_TIMEOUT_MS = 30_000

function formatDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const parts = detail
      .map((entry) => {
        if (typeof entry === 'string') return entry
        if (entry && typeof entry === 'object' && 'msg' in entry) {
          return String((entry as { msg: unknown }).msg)
        }
        return ''
      })
      .filter(Boolean)
    if (parts.length) return parts.join('; ')
  }
  return fallback
}

function withTimeout(signal: AbortSignal | undefined, timeoutMs: number): AbortSignal {
  const timeout = AbortSignal.timeout(timeoutMs)
  if (!signal) return timeout
  if (typeof AbortSignal.any === 'function') return AbortSignal.any([signal, timeout])
  return signal
}

async function request<T>(path: string, init?: RequestInit, timeoutMs = DEFAULT_TIMEOUT_MS): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    signal: withTimeout(init?.signal ?? undefined, timeoutMs),
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (!response.ok) {
    const text = await response.text()
    let detail = text
    try {
      const parsed = JSON.parse(text) as { detail?: unknown }
      detail = formatDetail(parsed.detail, text)
    } catch {
      // not JSON; keep raw text
    }
    const retryHeader = Number(response.headers.get('Retry-After'))
    throw new ApiError(
      response.status,
      detail || `Request failed (${response.status})`,
      Number.isFinite(retryHeader) && retryHeader > 0 ? retryHeader : undefined,
    )
  }
  return response.json() as Promise<T>
}

const FEED_QUERY: Record<FeedFilter, string> = {
  all: 'section=news',
  paper: 'kind=paper',
  model: 'kind=model',
  repo: 'kind=repo',
  news: 'kind=news,discussion',
}

/** The ranked feed for one of the type chips ("all" = the main feed). */
export function fetchFeed(
  filter: FeedFilter = 'all',
  limit = 20,
  signal?: AbortSignal,
): Promise<FeedResponse> {
  return request<FeedResponse>(`/api/v1/feed?limit=${limit}&${FEED_QUERY[filter]}`, { signal })
}

export interface SearchOptions {
  limit?: number
  /** A type chip: the search only returns that type ("all" = no filter). */
  kind?: FeedFilter
  /** Only posts from the last N days. */
  sinceDays?: number | null
}

const SEARCH_KINDS: Record<FeedFilter, string | null> = {
  all: null,
  paper: 'paper',
  model: 'model',
  repo: 'repo',
  news: 'news,discussion',
}

/** Search saved items (no external calls). */
export function searchLocal(
  q: string,
  options: SearchOptions = {},
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const params = new URLSearchParams({ q, limit: String(options.limit ?? 20) })
  const kind = SEARCH_KINDS[options.kind ?? 'all']
  if (kind) params.set('kind', kind)
  if (options.sinceDays) params.set('since_days', String(options.sinceDays))
  return request<SearchResponse>('/api/v1/search?' + params.toString(), { signal })
}

/** "Search the web": fetch fresh results from HF, arXiv, HN, GitHub and Tavily if on (explicit only). */
export function searchWeb(q: string, signal?: AbortSignal): Promise<SearchResponse> {
  return request<SearchResponse>(
    '/api/v1/search/web?q=' + encodeURIComponent(q),
    { method: 'POST', signal },
    45_000,
  )
}

/** Used and cap of each metered free-tier web source (empty when none is configured). */
export function fetchWebQuota(): Promise<{ quotas: WebQuota[] }> {
  return request<{ quotas: WebQuota[] }>('/api/v1/search/web/quota')
}

/** Related papers for an arXiv paper item (status "off" when the server has no key). */
export function fetchRelatedPapers(id: string): Promise<RelatedPapersResponse> {
  return request<RelatedPapersResponse>(`/api/v1/items/${encodeURIComponent(id)}/related`)
}

export function fetchItem(id: string): Promise<ItemDetail> {
  return request<ItemDetail>(`/api/v1/items/${encodeURIComponent(id)}`)
}

/** Generates the summary on first open; later calls return the cached one. */
export function summarizeItem(id: string, signal?: AbortSignal): Promise<SummarizeResponse> {
  return request<SummarizeResponse>(
    `/api/v1/items/${encodeURIComponent(id)}/summarize`,
    { method: 'POST', signal },
    90_000,
  )
}

/** Tier 2: the longer explanation, written only when asked (needs an existing summary). */
export function deepDiveItem(id: string): Promise<DeepDiveResponse> {
  return request<DeepDiveResponse>(`/api/v1/items/${encodeURIComponent(id)}/deep-dive`, {
    method: 'POST',
  })
}

/** Ask a question about one post: grounded in the post, with labelled general knowledge. */
export function chatWithItem(id: string, messages: ChatMessage[]): Promise<ChatResponse> {
  return request<ChatResponse>(`/api/v1/items/${encodeURIComponent(id)}/chat`, {
    method: 'POST',
    body: JSON.stringify({ messages }),
  })
}

/** Study chat (library scope): any AI / ML / data / programming question, cited sources. */
export function studyChat(messages: ChatMessage[]): Promise<ChatResponse> {
  return request<ChatResponse>('/api/v1/chat', {
    method: 'POST',
    body: JSON.stringify({ messages }),
  })
}

export function runPipeline(): Promise<PipelineRunResponse> {
  return request<PipelineRunResponse>('/api/v1/pipeline/run', { method: 'POST' })
}
