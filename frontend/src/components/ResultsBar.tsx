import type { SearchState } from '../hooks/useSearch'

/** Shown instead of the type chips while search results are on screen. */
export function ResultsBar({ search }: { search: SearchState }) {
  const { active, note, busy, error, run, clear } = search
  if (!active && !error) return null
  return (
    <div className="results-bar">
      {active ? (
        <>
          {note ? <p className="status">{note}</p> : null}
          <div className="results-bar__actions">
            <button
              type="button"
              onClick={() => void run('web')}
              disabled={busy !== null}
              title="Fetch fresh results from Hugging Face, arXiv, Hacker News and GitHub"
            >
              {busy === 'web' ? 'Searching the web…' : 'Search the web'}
            </button>
            <button type="button" className="secondary" onClick={clear}>
              Back to feed
            </button>
          </div>
        </>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
    </div>
  )
}
