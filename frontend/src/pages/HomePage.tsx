import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchFeed, runPipeline } from '../api/client'
import { DiscoveryDetail } from '../components/DiscoveryDetail'
import { Feed } from '../components/Feed'
import type { Discovery } from '../types/discovery'

export function HomePage() {
  const [items, setItems] = useState<Discovery[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)

  const loadFeed = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const feed = await fetchFeed()
      setItems(feed.items)
      if (feed.items.length > 0) {
        setSelectedId((current) => current ?? feed.items[0].id)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load feed')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadFeed()
  }, [loadFeed])

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  )

  async function handleRunPipeline() {
    setRunning(true)
    setError(null)
    setStatus(null)
    try {
      const result = await runPipeline()
      setStatus(`Pipeline explained ${result.total_explained} item(s).`)
      await loadFeed()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pipeline failed')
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
          A finite discovery feed: scan a 30-second summary, open the explanation when useful,
          then jump to the source.
        </p>
        <div className="hero__actions">
          <button type="button" onClick={() => void handleRunPipeline()} disabled={running}>
            {running ? 'Running pipeline…' : 'Run stub pipeline'}
          </button>
          <button type="button" className="secondary" onClick={() => void loadFeed()} disabled={loading}>
            Refresh feed
          </button>
        </div>
        {status ? <p className="status">{status}</p> : null}
        {error ? <p className="error">{error}</p> : null}
      </header>

      <main className="layout">
        <section className="layout__feed">
          {loading ? <p className="muted">Loading feed…</p> : null}
          {!loading ? (
            <Feed items={items} selectedId={selectedId} onSelect={setSelectedId} />
          ) : null}
        </section>
        <DiscoveryDetail discovery={selected} onClose={() => setSelectedId(null)} />
      </main>
    </div>
  )
}
