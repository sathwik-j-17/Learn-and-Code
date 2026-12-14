import { useState } from 'react'
import { ApiError, searchLocal, searchWeb } from '../api/client'
import type { FeedItem, SearchResponse } from '../types/discovery'

/**
 * Search the radar's own items first. Fresh results from HF Hub, arXiv, Hacker News and
 * GitHub are fetched only when the reader presses "Search the web", never automatically.
 */
export function useSearch(onResults: (items: FeedItem[]) => void, onClear: () => void) {
  const [query, setQuery] = useState('')
  const [active, setActive] = useState<string | null>(null)
  const [busy, setBusy] = useState<'local' | 'web' | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function run(kind: 'local' | 'web') {
    const q = (kind === 'web' && active ? active : query).trim()
    if (q.length < 2 || busy) return
    setBusy(kind)
    setError(null)
    try {
      const res: SearchResponse = kind === 'web' ? await searchWeb(q) : await searchLocal(q)
      setActive(q)
      onResults(res.items)
      setNote(describe(res))
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
        setError(err.message || 'Too many searches. Try again in a minute.')
      } else {
        setError(err instanceof Error ? err.message : 'Search failed')
      }
    } finally {
      setBusy(null)
    }
  }

  function clear() {
    setQuery('')
    setActive(null)
    setNote(null)
    setError(null)
    onClear()
  }

  return { query, setQuery, active, busy, note, error, run, clear }
}

export type SearchState = ReturnType<typeof useSearch>

function describe(res: SearchResponse): string {
  if (res.mode === 'web') {
    const failed = res.sources.filter((s) => s.status !== 'ok').map((s) => s.name)
    const fresh = res.sources.reduce((n, s) => n + s.created, 0)
    return (
      `${res.count} result(s) from the web for “${res.query}”` +
      (res.cached ? ' (cached)' : `, ${fresh} new to the radar`) +
      (failed.length ? `. Unavailable right now: ${failed.join(', ')}.` : '.')
    )
  }
  return res.count
    ? `${res.count} saved post(s) match “${res.query}”. Not what you need? Search the web.`
    : `Nothing saved matches “${res.query}” yet. Try Search the web.`
}
