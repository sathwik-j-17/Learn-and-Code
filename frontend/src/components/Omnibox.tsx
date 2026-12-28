import { useEffect, useRef, useState, type FormEvent } from 'react'
import { looksLikeConcept, parseArxivQuery } from '../ask/intent'
import type { SearchState } from '../hooks/useSearch'

interface Props {
  search: SearchState
  /** Ask AI with whatever is typed (empty text just opens the panel). */
  onAsk: (question: string) => void
  /** Open the arXiv paper the text points at. Resolves true when it opened. */
  onAskPaper?: (query: string) => Promise<boolean>
  /** An ask-paper request is running. */
  askingPaper?: boolean
  /** Define the short concept typed in the box. Resolves true when it was answered. */
  onAskConcept?: (concept: string) => Promise<boolean>
  askingConcept?: boolean
}

/** The one box for finding and asking: Enter searches saved posts, "Ask AI" asks the assistant.
 * Press / or Ctrl/Cmd+K anywhere to jump into it. */
export function Omnibox({
  search,
  onAsk,
  onAskPaper,
  askingPaper = false,
  onAskConcept,
  askingConcept = false,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const { query, setQuery, busy, run } = search
  // The suggestion hides after a search, Escape or a click elsewhere, and returns on the next edit.
  const [dismissed, setDismissed] = useState(false)
  const asking = askingPaper || askingConcept
  const arxivId = onAskPaper && !dismissed ? parseArxivQuery(query) : null
  const concept = !arxivId && onAskConcept && !dismissed && looksLikeConcept(query) ? query.trim() : null
  const hasIntent = Boolean(arxivId || concept)

  useEffect(() => {
    if (!hasIntent) return
    function onPointer(event: PointerEvent) {
      if (!formRef.current?.contains(event.target as Node)) setDismissed(true)
    }
    document.addEventListener('pointerdown', onPointer)
    return () => document.removeEventListener('pointerdown', onPointer)
  }, [hasIntent])

  async function ask(handler: ((text: string) => Promise<boolean>) | undefined) {
    if (!handler || asking) return
    const text = query.trim()
    if (await handler(text)) setQuery((current) => (current.trim() === text ? '' : current))
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const typing =
        !!target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)
      const palette = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k'
      if (palette || (event.key === '/' && !typing)) {
        event.preventDefault()
        inputRef.current?.focus()
        inputRef.current?.select()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    setDismissed(true)
    void run('local')
  }

  return (
    <form ref={formRef} className="omnibox" role="search" onSubmit={onSubmit}>
      <div className="omnibox__row">
        <input
          ref={inputRef}
          type="search"
          aria-label="Search posts, models and papers"
          placeholder="Search or ask AI…  ( / )"
          value={query}
          maxLength={200}
          enterKeyHint="search"
          onChange={(e) => {
            setDismissed(false)
            setQuery(e.target.value)
          }}
          onClick={() => setDismissed(false)}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && hasIntent) {
              e.stopPropagation()
              setDismissed(true)
            }
          }}
        />
        <button type="submit" disabled={busy !== null || query.trim().length < 2}>
          {busy === 'local' ? 'Searching…' : 'Search'}
        </button>
        <button
          type="button"
          className="omnibox__ask"
          onClick={() => {
            onAsk(query.trim())
            setQuery('')
          }}
        >
          Ask AI
        </button>
      </div>
      {arxivId ? (
        <div className="omnibox__intent">
          <button type="button" disabled={asking} onClick={() => void ask(onAskPaper)}>
            {askingPaper ? 'Fetching paper…' : 'Ask this paper'}
          </button>
          <span className="omnibox__hint">Open arXiv {arxivId} with a summary and chat</span>
        </div>
      ) : null}
      {concept ? (
        <div className="omnibox__intent">
          <button type="button" disabled={asking} onClick={() => void ask(onAskConcept)}>
            {askingConcept ? 'Defining…' : 'Ask this concept'}
          </button>
          <span className="omnibox__hint">What is {concept}? Definition and related posts</span>
        </div>
      ) : null}
    </form>
  )
}
