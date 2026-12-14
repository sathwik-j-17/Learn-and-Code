import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, fetchFeed, runPipeline } from '../api/client'
import { ChatPane } from '../components/ChatPane'
import { DiscoveryDetail } from '../components/DiscoveryDetail'
import { Feed } from '../components/Feed'
import { SearchBar } from '../components/SearchBar'
import type { FeedItem, FeedSection } from '../types/discovery'

type View = FeedSection | 'study'

const SECTIONS: Array<{ id: View; label: string }> = [
  { id: 'news', label: 'Today in AI' },
  { id: 'hub', label: 'Hub radar' },
  { id: 'study', label: 'Study chat' },
]

export function HomePage() {
  const [view, setView] = useState<View>('news')
  const section: FeedSection = view === 'study' ? 'news' : view
  const [items, setItems] = useState<FeedItem[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)

  const loadFeed = useCallback(async (which: FeedSection) => {
    setLoading(true)
    setError(null)
    try {
      const feed = await fetchFeed(which)
      setItems(feed.items)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load feed')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadFeed(section)
  }, [loadFeed, section])

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  )

  const markSummaryReady = useCallback((itemId: string) => {
    setItems((current) =>
      current.map((item) =>
        item.id === itemId ? { ...item, summary_status: 'ready' } : item,
      ),
    )
  }, [])

  async function handleRefreshSources() {
    setRunning(true)
    setError(null)
    setStatus(null)
    try {
      const result = await runPipeline()
      const failed = result.sources.filter((s) => s.errors.length > 0).map((s) => s.source_name)
      setStatus(
        `Collected ${result.total_created} new item(s)` +
          (failed.length ? `. Unavailable right now: ${failed.join(', ')}.` : '.'),
      )
      await loadFeed(section)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError('Refreshing sources is protected on this server; the scheduler keeps it fresh.')
      } else {
        setError(err instanceof Error ? err.message : 'Refresh failed')
      }
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="page">
      <header className="hero">
        <p className="brand">AI Knowledge Radar</p>
        <h1>Know what matters in AI today</h1>
        <p className="lede">
          A short, ranked list of what changed in AI. Skim the raw headlines; open one to get a
          plain-language explanation, then ask the post questions.
        </p>
        <div className="hero__actions">
          <button type="button" onClick={() => void handleRefreshSources()} disabled={running}>
            {running ? 'Refreshing sources…' : 'Refresh sources'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => void loadFeed(section)}
            disabled={loading}
          >
            Reload feed
          </button>
        </div>
        {status ? <p className="status">{status}</p> : null}
        {error ? <p className="error">{error}</p> : null}
        <SearchBar
          onResults={(found) => {
            setItems(found)
            setSelectedId(null)
          }}
          onClear={() => void loadFeed(section)}
        />
      </header>

      <nav className="tabs" aria-label="Feed sections">
        {SECTIONS.map((s) => (
          <button
            key={s.id}
            type="button"
            className={`tabs__tab ${view === s.id ? 'tabs__tab--active' : ''}`}
            aria-pressed={view === s.id}
            onClick={() => {
              setView(s.id)
              setSelectedId(null)
            }}
          >
            {s.label}
          </button>
        ))}
      </nav>

      {view === 'study' ? (
        <main className="study">
          <ChatPane />
        </main>
      ) : (
        <main className="layout">
          <section className="layout__feed">
            {loading ? <p className="muted">Loading feed…</p> : null}
            {!loading ? (
              <Feed items={items} selectedId={selectedId} onSelect={setSelectedId} />
            ) : null}
          </section>
          <DiscoveryDetail
            key={selected?.id ?? 'none'}
            item={selected}
            onClose={() => setSelectedId(null)}
            onSummaryReady={markSummaryReady}
          />
        </main>
      )}
    </div>
  )
}
