import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, fetchFeed, runPipeline } from '../api/client'
import { AskLauncher } from '../components/ask/AskLauncher'
import { markAskSeen } from '../components/ask/askSeen'
import { AskPanel, type AskScope } from '../components/ask/AskPanel'
import { DiscoveryDetail } from '../components/detail/DiscoveryDetail'
import { Feed } from '../components/feed/Feed'
import { FilterChips } from '../components/feed/FilterChips'
import { Omnibox } from '../components/search/Omnibox'
import { ResultsBar } from '../components/search/ResultsBar'
import { useSearch } from '../hooks/useSearch'
import { isOperator } from '../operator'
import type { FeedFilter, FeedItem } from '../types/discovery'

type Tab = 'summary' | 'ask'

/** Desktop shows the Ask AI panel from the first second; phones open it from a button. */
function wideScreen(): boolean {
  return typeof window.matchMedia !== 'function' || window.matchMedia('(min-width: 901px)').matches
}

export function HomePage() {
  const [filter, setFilter] = useState<FeedFilter>('all')
  const [items, setItems] = useState<FeedItem[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('summary')
  const [scope, setScope] = useState<AskScope>('post')
  const [askOpen, setAskOpen] = useState<boolean>(wideScreen)
  const [autoAsk, setAutoAsk] = useState<{ id: number; text: string } | null>(null)
  const [focusTick, setFocusTick] = useState(0)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [operator] = useState(isOperator)

  const feedAbort = useRef<AbortController | null>(null)
  const feedGen = useRef(0)

  const loadFeed = useCallback(async (which: FeedFilter) => {
    feedAbort.current?.abort()
    const controller = new AbortController()
    feedAbort.current = controller
    const gen = ++feedGen.current
    try {
      const feed = await fetchFeed(which, 20, controller.signal)
      if (gen !== feedGen.current) return
      setError(null)
      setItems(feed.items)
    } catch (err) {
      if (controller.signal.aborted || gen !== feedGen.current) return
      setError(err instanceof Error ? err.message : 'Failed to load feed')
    } finally {
      if (gen === feedGen.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    feedAbort.current?.abort()
    const controller = new AbortController()
    feedAbort.current = controller
    const gen = ++feedGen.current
    fetchFeed(filter, 20, controller.signal)
      .then((feed) => {
        if (gen !== feedGen.current) return
        setError(null)
        setItems(feed.items)
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || gen !== feedGen.current) return
        setError(err instanceof Error ? err.message : 'Failed to load feed')
      })
      .finally(() => {
        if (gen === feedGen.current) setLoading(false)
      })
    return () => controller.abort()
  }, [filter])

  const search = useSearch(
    (found) => {
      setItems(found)
      setSelectedId(null)
    },
    () => void loadFeed(filter),
  )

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

  const openItem = useCallback((id: string, next: Tab = 'summary') => {
    setSelectedId(id)
    setTab(next)
    setScope('post')
  }, [])

  const openAsk = useCallback(
    (question = '') => {
      markAskSeen()
      setAskOpen(true)
      if (selectedId) {
        setTab('ask')
        // The top box is global: a question typed there is about the whole library.
        if (question) setScope('all')
      }
      if (question) setAutoAsk({ id: Date.now(), text: question })
      setFocusTick((n) => n + 1)
    },
    [selectedId],
  )

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      if (selectedId) setSelectedId(null)
      else if (!wideScreen()) setAskOpen(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selectedId])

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
      await loadFeed(filter)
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

  const showInspector = selected !== null || askOpen
  const searching = search.active !== null || search.error !== null

  return (
    <div className="page">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand">AI Knowledge Radar</span>
          <span className="topbar__tag">Ranked AI news, papers, models and repos</span>
        </div>
        <Omnibox search={search} onAsk={openAsk} />
      </header>

      <FilterChips
        value={searching ? search.kind : filter}
        onChange={(next) => {
          if (searching) search.setKind(next)
          else {
            setLoading(true)
            setFilter(next)
          }
          setSelectedId(null)
        }}
      />
      {searching ? <ResultsBar search={search} onAsk={openAsk} /> : null}

      {operator ? (
        <div className="operator" aria-label="Operator tools">
          <strong>Operator</strong>
          <button type="button" onClick={() => void handleRefreshSources()} disabled={running}>
            {running ? 'Refreshing sources…' : 'Refresh sources'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => {
              setLoading(true)
              void loadFeed(filter)
            }}
            disabled={loading}
          >
            Reload feed
          </button>
          {status ? <span className="status">{status}</span> : null}
        </div>
      ) : null}
      {error ? <p className="error">{error}</p> : null}

      <main className={`layout ${showInspector ? '' : 'layout--single'}`}>
        <section className="layout__feed">
          {loading ? <p className="muted">Loading feed…</p> : null}
          {!loading ? (
            <Feed
              items={items}
              selectedId={selectedId}
              onSelect={(id) => openItem(id)}
              onAsk={(id) => openItem(id, 'ask')}
              highlight={searching ? search.highlights : undefined}
            />
          ) : null}
        </section>

        {showInspector ? (
          <>
            {!selected ? (
              <button
                type="button"
                className="sheet-backdrop"
                aria-label="Close Ask AI"
                onClick={() => setAskOpen(false)}
              />
            ) : null}
            <aside
              className={`inspector ${selected ? 'inspector--item' : 'inspector--ask'}`}
              aria-label={selected ? 'Post details and Ask AI' : 'Ask AI'}
            >
              {selected ? (
                <div className="inspector__tabs" role="tablist">
                  <button
                    type="button"
                    role="tab"
                    className="inspector__tab"
                    aria-selected={tab === 'summary'}
                    onClick={() => setTab('summary')}
                  >
                    Summary
                  </button>
                  <button
                    type="button"
                    role="tab"
                    className="inspector__tab"
                    aria-selected={tab === 'ask'}
                    onClick={() => {
                      setTab('ask')
                      markAskSeen()
                    }}
                  >
                    Ask AI
                  </button>
                  <span className="inspector__spacer" />
                  <button type="button" className="detail__close" onClick={() => setSelectedId(null)}>
                    Close
                  </button>
                </div>
              ) : null}
              {selected ? (
                <div className="inspector__pane" hidden={tab !== 'summary'}>
                  <DiscoveryDetail
                    key={selected.id}
                    item={selected}
                    onAsk={() => {
                      setTab('ask')
                      setFocusTick((n) => n + 1)
                    }}
                    onSummaryReady={markSummaryReady}
                  />
                </div>
              ) : null}
              <div className="inspector__pane inspector__pane--ask" hidden={selected !== null && tab !== 'ask'}>
                <AskPanel
                  item={selected}
                  scope={scope}
                  onScope={setScope}
                  items={items}
                  autoAsk={autoAsk}
                  onAutoAskHandled={() => setAutoAsk(null)}
                  focusTick={focusTick}
                  onHide={selected ? undefined : () => setAskOpen(false)}
                />
              </div>
            </aside>
          </>
        ) : null}
      </main>

      {!askOpen && !selected ? <AskLauncher onOpen={() => openAsk()} /> : null}
    </div>
  )
}
