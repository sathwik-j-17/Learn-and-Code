import { useRef, useState } from 'react'
import { ApiError, searchLocal, searchWeb } from '../api/client'
import type { TypeFilter, FeedItem, SearchResponse } from '../types/discovery'

/** What the last local search understood, for the line above the results. */
export interface SearchInfo {
  /** What was searched for, e.g. `rag`. */
  terms: string[]
  /** Filler words that were left out ("how", "does", "work"). */
  ignored: string[]
  /** The text looks like a question: offer to hand it to Ask AI. */
  isQuestion: boolean
  mode: 'local' | 'web'
}

/**
 * Search the radar's own items first. Fresh results from HF Hub, arXiv, Hacker News and
 * GitHub are fetched only when the reader presses "Search the web", never automatically.
 */
export function useSearch(onResults: (items: FeedItem[]) => void, onClear: () => void) {
  const [query, setQuery] = useState('')
  const [active, setActive] = useState<string | null>(null)
  const [busy, setBusy] = useState<'local' | 'web' | null>(null)
  const [note, setNote] = useState<string | null>(null)
  const [info, setInfo] = useState<SearchInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [kind, setKindState] = useState<TypeFilter>('all')
  const [sinceDays, setSinceDaysState] = useState<number | null>(null)
  // Bumped on clear so a search still in flight cannot replace the view that followed it.
  const generation = useRef(0)

  async function run(
    mode: 'local' | 'web',
    override: { kind?: TypeFilter; sinceDays?: number | null } = {},
  ) {
    // Web search and filter changes act on the search already on screen, not on edits in the box.
    const refine = override.kind !== undefined || override.sinceDays !== undefined
    const q = ((mode === 'web' || refine) && active ? active : query).trim()
    if (q.length < 2 || busy) return
    const useKind = override.kind ?? kind
    const useSince = override.sinceDays !== undefined ? override.sinceDays : sinceDays
    const mine = generation.current
    setBusy(mode)
    setError(null)
    try {
      const res: SearchResponse =
        mode === 'web'
          ? await searchWeb(q, { kind: useKind, sinceDays: useSince })
          : await searchLocal(q, { kind: useKind, sinceDays: useSince })
      if (mine !== generation.current) return
      setActive(q)
      onResults(res.items)
      setNote(describe(res))
      setInfo(toInfo(res))
    } catch (err) {
      if (mine !== generation.current) return
      if (err instanceof ApiError && err.status === 429) {
        setError(err.message || 'Too many searches. Try again in a minute.')
      } else {
        setError(err instanceof Error ? err.message : 'Search failed')
      }
    } finally {
      if (mine === generation.current) setBusy(null)
    }
  }

  /** Change the type filter; re-runs the current search when one is on screen. */
  function setKind(next: TypeFilter) {
    if (busy) return
    setKindState(next)
    if (active) void run(info?.mode ?? 'local', { kind: next })
  }

  function setSinceDays(next: number | null) {
    if (busy) return
    setSinceDaysState(next)
    if (active) void run(info?.mode ?? 'local', { sinceDays: next })
  }

  function clear() {
    reset()
    onClear()
  }

  /** Drop the search without reloading the previous feed. */
  function reset() {
    generation.current += 1
    setBusy(null)
    setQuery('')
    setActive(null)
    setNote(null)
    setInfo(null)
    setError(null)
    setKindState('all')
    setSinceDaysState(null)
  }

  // Words to mark in the results: the understood terms, never the filler.
  const highlights = info && info.mode === 'local' ? info.terms.flatMap((t) => t.replace(/[“”]/g, '').split(/\s+/)) : []

  return {
    highlights,
    query,
    setQuery,
    active,
    busy,
    note,
    info,
    error,
    run,
    clear,
    reset,
    kind,
    setKind,
    sinceDays,
    setSinceDays,
  }
}

export type SearchState = ReturnType<typeof useSearch>

function toInfo(res: SearchResponse): SearchInfo {
  const seen = res.interpreted
  return {
    terms: seen ? [...seen.phrases.map((p) => `“${p}”`), ...seen.terms] : [res.query],
    ignored: seen?.ignored ?? [],
    isQuestion: seen?.is_question ?? false,
    mode: res.mode,
  }
}

function describe(res: SearchResponse): string {
  if (res.mode === 'web') {
    const failed = res.sources.filter((s) => s.status === 'error' || s.status === 'timeout')
    const limited = res.sources.filter((s) => s.status === 'limit')
    const fresh = res.sources.reduce((n, s) => n + s.created, 0)
    return (
      `${res.count} result(s) from the web for “${res.query}”` +
      (res.cached ? ' (cached)' : `, ${fresh} new to the radar`) +
      ' (kept out of your feed)' +
      (failed.length ? `. Unavailable right now: ${failed.map((s) => s.name).join(', ')}` : '') +
      (limited.length
        ? `. Free allowance used up this period: ${limited.map((s) => s.name).join(', ')}`
        : '') +
      '.'
    )
  }
  const seen = toInfo(res)
  const what = seen.terms.join(' ')
  return res.count
    ? `${res.count} radar post(s) match ${what}. Not what you need? Search the web.`
    : `Nothing in the radar matches ${what} yet. Try Search the web.`
}
