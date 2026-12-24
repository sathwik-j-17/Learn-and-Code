import { useEffect, useState } from 'react'
import { fetchWebQuota } from '../../api/client'
import type { SearchState } from '../../hooks/useSearch'
import type { WebQuota } from '../../types/discovery'

const SINCE_OPTIONS: Array<{ label: string; days: number | null }> = [
  { label: 'Any time', days: null },
  { label: 'Past week', days: 7 },
  { label: 'Past month', days: 30 },
  { label: 'Past year', days: 365 },
]

interface Props {
  search: SearchState
  /** Hand the typed question to the Ask AI panel. */
  onAsk?: (question: string) => void
}

/** "Tavily web search: 12 of 800 used this month." */
function quotaText(q: WebQuota): string {
  const name = q.name === 'tavily' ? 'Tavily web search' : q.name
  return `${name}: ${q.used} of ${q.cap} used this ${q.period}.`
}

/** Shown above search results: what was searched, what was ignored, and what to do next. */
export function ResultsBar({ search, onAsk }: Props) {
  const { active, note, info, busy, error, run, clear, sinceDays, setSinceDays } = search
  const [quotas, setQuotas] = useState<WebQuota[]>([])
  const searching = Boolean(active)
  const mode = info?.mode
  // Free-tier web sources are metered: show how much is left, and refresh it after each
  // web search. Failing to load it just hides the line.
  useEffect(() => {
    if (!searching || busy !== null) return
    let cancelled = false
    fetchWebQuota()
      .then((res) => {
        if (!cancelled) setQuotas(res.quotas)
      })
      .catch(() => {
        if (!cancelled) setQuotas([])
      })
    return () => {
      cancelled = true
    }
  }, [searching, mode, busy])
  if (!active && !error) return null
  return (
    <div className="results-bar">
      {active ? (
        <>
          {note ? <p className="status">{note}</p> : null}
          {info && info.ignored.length > 0 && info.mode === 'local' ? (
            <p className="results-bar__ignored">Ignored common words: {info.ignored.join(', ')}</p>
          ) : null}
          <div className="results-bar__actions">
            {info?.isQuestion && onAsk ? (
              <button type="button" onClick={() => onAsk(active)} title="Let the assistant answer it">
                Ask AI this question
              </button>
            ) : null}
            <button
              type="button"
              className={info?.isQuestion ? 'secondary' : undefined}
              onClick={() => void run('web')}
              disabled={busy !== null}
              title="Fetch fresh results from Hugging Face, arXiv, Hacker News and GitHub"
            >
              {busy === 'web' ? 'Searching the web…' : 'Search the web'}
            </button>
            <label className="results-bar__since">
              <span className="visually-hidden">Posted</span>
              <select
                value={sinceDays ?? ''}
                onChange={(e) => setSinceDays(e.target.value ? Number(e.target.value) : null)}
                disabled={busy !== null}
              >
                {SINCE_OPTIONS.map((o) => (
                  <option key={o.label} value={o.days ?? ''}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" className="secondary" onClick={clear}>
              Back to feed
            </button>
          </div>
          {quotas.length > 0 ? (
            <p className="results-bar__quota">{quotas.map(quotaText).join(' ')}</p>
          ) : null}
        </>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
    </div>
  )
}
