import { useEffect, useRef, type FormEvent } from 'react'
import type { SearchState } from '../../hooks/useSearch'

interface Props {
  search: SearchState
  /** Ask AI with whatever is typed (empty text just opens the panel). */
  onAsk: (question: string) => void
}

/** The one box for finding and asking: Enter searches saved posts, "Ask AI" asks the assistant.
 * Press / or Ctrl/Cmd+K anywhere to jump into it. */
export function Omnibox({ search, onAsk }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const { query, setQuery, busy, run } = search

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
    void run('local')
  }

  return (
    <form className="omnibox" role="search" onSubmit={onSubmit}>
      <input
        ref={inputRef}
        type="search"
        aria-label="Search posts, models and papers"
        placeholder="Search or ask AI…  ( / )"
        value={query}
        maxLength={200}
        enterKeyHint="search"
        onChange={(e) => setQuery(e.target.value)}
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
    </form>
  )
}
