import type {
  AskConceptResponse,
  AskPaperResponse,
  Bookmark,
  BookmarkList,
  ChatMessage,
  ChatResponse,
  ChatThread,
  ChatThreadDetail,
  ChatThreadList,
  ChatThreadMode,
  DeepDiveResponse,
  TypeFilter,
  Feedback,
  FeedResponse,
  ItemDetail,
  RelatedPapersResponse,
  SearchResponse,
  SummarizeResponse,
  WebQuota,
} from '../types/discovery'
import { refreshSession } from '../auth/refresh'

// Same-origin by default: Vite proxies /api in dev; production API serves the SPA.
// VITE_API_URL overrides; an explicit empty string also means same-origin.
const API_URL = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')

export class ApiError extends Error {
  status: number
  /** Seconds the server asked us to wait before retrying (Retry-After), if it sent one. */
  retryAfter?: number
  /** The stored item a failed request still points at (Ask this paper). */
  itemId?: string

  constructor(status: number, message: string, retryAfter?: number) {
    super(message)
    this.status = status
    this.retryAfter = retryAfter
  }
}

type SignedOutHandler = () => void

let signedOutHandler: SignedOutHandler | null = null

/** AuthContext registers this so a failed product refresh can drop the session. */
export function setSignedOutHandler(handler: SignedOutHandler | null): void {
  signedOutHandler = handler
}

function isAuthPath(path: string): boolean {
  return path.startsWith('/api/v1/auth/')
}

async function readError(response: Response): Promise<ApiError> {
  const text = await response.text()
  let detail = `Request failed (${response.status})`
  let itemId: string | undefined
  try {
    const parsed = JSON.parse(text) as { detail?: unknown }
    detail = formatApiDetail(parsed.detail, detail)
    const raw = parsed.detail as { item_id?: unknown } | null | undefined
    if (raw && typeof raw === 'object' && typeof raw.item_id === 'string') itemId = raw.item_id
  } catch {
    if (text) detail = text
  }
  const retryHeader = Number(response.headers.get('Retry-After'))
  const error = new ApiError(
    response.status,
    detail,
    Number.isFinite(retryHeader) && retryHeader > 0 ? retryHeader : undefined,
  )
  if (itemId) error.itemId = itemId
  return error
}

async function request<T>(path: string, init?: RequestInit, retried = false): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    credentials: 'include',
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  })
  if (response.ok) {
    return response.json() as Promise<T>
  }
  const error = await readError(response)
  const sessionExpired =
    error.status === 401 && error.message === 'Not authenticated' && !isAuthPath(path)
  if (sessionExpired && !retried) {
    try {
      await refreshSession()
      return request<T>(path, init, true)
    } catch {
      signedOutHandler?.()
      throw error
    }
  }
  if (sessionExpired && retried) {
    signedOutHandler?.()
  }
  throw error
}

function formatApiDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) return detail
  if (detail && typeof detail === 'object' && 'message' in detail) {
    const message = (detail as { message?: unknown }).message
    if (typeof message === 'string' && message.trim()) return message
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (item && typeof item === 'object' && 'msg' in item) {
          const msg = (item as { msg?: unknown }).msg
          return typeof msg === 'string' ? msg : ''
        }
        return ''
      })
      .filter(Boolean)
    if (messages.length) return messages.join(' ')
  }
  return fallback
}

export { request }

const FEED_QUERY: Record<TypeFilter, string> = {
  all: 'section=news',
  paper: 'kind=paper',
  model: 'kind=model',
  repo: 'kind=repo',
  news: 'kind=news,discussion',
}

/** The ranked feed for one of the type chips ("all" = the main feed). */
export function fetchFeed(filter: TypeFilter = 'all', limit = 20): Promise<FeedResponse> {
  return request<FeedResponse>(`/api/v1/feed?limit=${limit}&${FEED_QUERY[filter]}`)
}

/** The reader's saved items, newest save first. */
export function fetchBookmarks(): Promise<BookmarkList> {
  return request<BookmarkList>('/api/v1/me/bookmarks')
}

export function saveBookmark(itemId: string): Promise<Bookmark> {
  return request<Bookmark>('/api/v1/me/bookmarks', {
    method: 'POST',
    body: JSON.stringify({ item_id: itemId }),
  })
}

export function removeBookmark(itemId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/me/bookmarks/${encodeURIComponent(itemId)}`, {
    method: 'DELETE',
  })
}

export function setFeedback(itemId: string, value: 1 | -1): Promise<Feedback> {
  return request<Feedback>(`/api/v1/me/items/${encodeURIComponent(itemId)}/feedback`, {
    method: 'PUT',
    body: JSON.stringify({ value }),
  })
}

export function clearFeedback(itemId: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/me/items/${encodeURIComponent(itemId)}/feedback`, {
    method: 'DELETE',
  })
}

export interface SearchOptions {
  limit?: number
  /** A type chip: the search only returns that type ("all" = no filter). */
  kind?: TypeFilter
  /** Only posts from the last N days. */
  sinceDays?: number | null
}

const SEARCH_KINDS: Record<TypeFilter, string | null> = {
  all: null,
  paper: 'paper',
  model: 'model',
  repo: 'repo',
  news: 'news,discussion',
}

/** Search the library with optional gateway embeddings. */
export function searchLocal(q: string, options: SearchOptions = {}): Promise<SearchResponse> {
  const params = new URLSearchParams({ q, limit: String(options.limit ?? 20) })
  const kind = SEARCH_KINDS[options.kind ?? 'all']
  if (kind) params.set('kind', kind)
  if (options.sinceDays) params.set('since_days', String(options.sinceDays))
  return request<SearchResponse>('/api/v1/search?' + params.toString())
}

/** "Search the web": fetch fresh results from HF, arXiv, HN, GitHub and Tavily if on (explicit only). */
export function searchWeb(q: string, options: SearchOptions = {}): Promise<SearchResponse> {
  const params = new URLSearchParams({ q })
  const kind = SEARCH_KINDS[options.kind ?? 'all']
  if (kind) params.set('kind', kind)
  if (options.sinceDays) params.set('since_days', String(options.sinceDays))
  return request<SearchResponse>('/api/v1/search/web?' + params.toString(), {
    method: 'POST',
  })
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

/** Open an arXiv paper by id or URL: fetches it if new, summarises it, returns its chat thread. */
export function askPaper(query: string): Promise<AskPaperResponse> {
  return request<AskPaperResponse>('/api/v1/ask/paper', {
    method: 'POST',
    body: JSON.stringify({ query }),
  })
}

/** A short cited definition of a concept, related items and a new concept chat thread. */
export function askConcept(concept: string): Promise<AskConceptResponse> {
  return request<AskConceptResponse>('/api/v1/ask/concept', {
    method: 'POST',
    body: JSON.stringify({ concept }),
  })
}

/** Generates the summary on first open; later calls return the cached one. */
export function summarizeItem(id: string): Promise<SummarizeResponse> {
  return request<SummarizeResponse>(`/api/v1/items/${encodeURIComponent(id)}/summarize`, {
    method: 'POST',
  })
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

export function listChatThreads(opts?: {
  mode?: ChatThreadMode
  item_id?: string
  q?: string
  cursor?: string
  limit?: number
}): Promise<ChatThreadList> {
  const params = new URLSearchParams({ limit: String(opts?.limit ?? 30) })
  if (opts?.mode) params.set('mode', opts.mode)
  if (opts?.item_id) params.set('item_id', opts.item_id)
  if (opts?.q) params.set('q', opts.q)
  if (opts?.cursor) params.set('cursor', opts.cursor)
  return request<ChatThreadList>('/api/v1/chat/threads?' + params.toString())
}

export function createChatThread(body: {
  mode: ChatThreadMode
  item_id?: string
}): Promise<ChatThread> {
  return request<ChatThread>('/api/v1/chat/threads', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function getChatThread(
  id: string,
  opts?: { before?: number; limit?: number },
): Promise<ChatThreadDetail> {
  const params = new URLSearchParams()
  if (opts?.before) params.set('before', String(opts.before))
  if (opts?.limit) params.set('limit', String(opts.limit))
  const query = params.toString()
  return request<ChatThreadDetail>(
    `/api/v1/chat/threads/${encodeURIComponent(id)}${query ? `?${query}` : ''}`,
  )
}

function newClientId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `c${Date.now()}-${Math.random().toString(16).slice(2)}`
}

/** Send only the new question; the server loads history for this thread. */
export function sendChatMessage(
  threadId: string,
  content: string,
  clientId = newClientId(),
): Promise<ChatResponse> {
  return request<ChatResponse>(
    `/api/v1/chat/threads/${encodeURIComponent(threadId)}/messages`,
    {
      method: 'POST',
      body: JSON.stringify({ content, client_id: clientId }),
    },
  )
}

export function patchChatThread(
  id: string,
  body: { title?: string; pinned?: boolean },
): Promise<ChatThread> {
  return request<ChatThread>(`/api/v1/chat/threads/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })
}

export function deleteChatThread(id: string): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>(`/api/v1/chat/threads/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  })
}

export function clearChatThreads(): Promise<{ ok: boolean }> {
  return request<{ ok: boolean }>('/api/v1/chat/threads', { method: 'DELETE' })
}
