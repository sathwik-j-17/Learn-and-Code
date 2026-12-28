import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError, fetchBookmarks, fetchFeed, runPipeline } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { navigate } from '../auth/path'
import { AskLauncher } from '../components/AskLauncher'
import { markAskSeen } from '../components/askSeen'
import { AskPanel, type AskScope } from '../components/AskPanel'
import { DiscoveryDetail } from '../components/DiscoveryDetail'
import { Feed } from '../components/Feed'
import { FilterChips } from '../components/FilterChips'
import { Omnibox } from '../components/Omnibox'
import { ResultsBar } from '../components/ResultsBar'
import { useItemActions } from '../hooks/useItemActions'
import { useSearch } from '../hooks/useSearch'
import { isOperator } from '../operator'
import type { FeedFilter, FeedItem } from '../types/discovery'

type Tab = 'summary' | 'ask'

/** Desktop shows the Ask AI panel from the first second; phones open it from a button. */
function wideScreen(): boolean {
  return typeof window.matchMedia !== 'function' || window.matchMedia('(min-width: 901px)').matches
}

export function HomePage() {
  const { user, logout, bootError, retryBoot } = useAuth()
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

  // Bumped for every new list, so a slow earlier response cannot replace a later one.
  const view = useRef(0)
  const settleActions = useRef<() => Promise<void>>(async () => undefined)
  const pendingOverlay = useRef<(list: FeedItem[]) => FeedItem[]>((list) => list)
  const [loadFailed, setLoadFailed] = useState(false)

  const loadFeed = useCallback(async (which: FeedFilter) => {
    view.current += 1
    const mine = view.current
    setLoading(true)
    setError(null)
    setLoadFailed(false)
    try {
      await settleActions.current()
      if (mine !== view.current) return
      const feed = which === 'saved' ? await fetchBookmarks() : await fetchFeed(which)
      if (mine !== view.current) return
      setItems(pendingOverlay.current(feed.items))
    } catch (err) {
      if (mine !== view.current) return
      setError(err instanceof Error ? err.message : 'Failed to load feed')
      setLoadFailed(true)
      if (which === 'saved') setItems([])
    } finally {
      if (mine === view.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadFeed(filter)
  }, [loadFeed, filter])

  const openedPost = useRef(false)
  useEffect(() => {
    if (openedPost.current) return
    const post = new URLSearchParams(window.location.search).get('post')
    if (!post || items.length === 0) return
    openedPost.current = true
    if (items.some((item) => item.id === post)) {
      setSelectedId(post)
      setTab('ask')
      setScope('post')
    }
  }, [items])

  const search = useSearch(
    (found) => {
      view.current += 1
      setLoading(false)
      setLoadFailed(false)
      setItems(pendingOverlay.current(found))
      setSelectedId(null)
    },
    () => void loadFeed(filter),
  )

  const searching = search.active !== null || search.error !== null
  const onSavedView = filter === 'saved' && search.active === null
  const itemActions = useItemActions({ items, setItems, view, onSavedView, selectedId, setSelectedId })
  useEffect(() => {
    settleActions.current = itemActions.settle
    pendingOverlay.current = itemActions.withPending
  }, [itemActions.settle, itemActions.withPending])

  function changeFilter(next: FeedFilter) {
    setSelectedId(null)
    if (searching && next !== 'saved') {
      search.setKind(next)
      return
    }
    if (searching || search.busy) search.reset()
    if (next === filter) {
      if (searching) void loadFeed(next)
      return
    }
    setFilter(next)
  }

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

  return (
    <div className="page">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand">AI Knowledge Radar</span>
          <span className="topbar__tag">Ranked AI news, papers, models and repos</span>
        </div>
        <Omnibox search={search} onAsk={openAsk} />
        <div className="topbar__auth" aria-label="Account">
          {user ? (
            <>
              <button type="button" className="secondary" onClick={() => navigate('chats')}>
                Chats
              </button>
              <span className="topbar__user" title={user.email}>
                {user.display_name}
              </span>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  void logout().then(() => navigate('login'))
                }}
              >
                Log out
              </button>
            </>
          ) : null}
        </div>
      </header>

      <FilterChips
        value={searching ? search.kind : filter}
        onChange={changeFilter}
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
            onClick={() => void loadFeed(filter)}
            disabled={loading}
          >
            Reload feed
          </button>
          {status ? <span className="status">{status}</span> : null}
        </div>
      ) : null}
      {bootError ? (
        <p className="error" role="alert">
          {bootError}{' '}
          <button type="button" className="linkish" onClick={() => void retryBoot()}>
            Retry
          </button>
        </p>
      ) : null}
      {error ? <p className="error">{error}</p> : null}

      <main className={`layout ${showInspector ? '' : 'layout--single'}`}>
        <section className="layout__feed">
          {loading ? <p className="muted">{onSavedView ? 'Loading saved items…' : 'Loading feed…'}</p> : null}
          {!loading && !(onSavedView && loadFailed) ? (
            <Feed
              items={items}
              selectedId={selectedId}
              onSelect={(id) => openItem(id)}
              onAsk={(id) => openItem(id, 'ask')}
              highlight={searching ? search.highlights : undefined}
              actions={itemActions.actions}
              saved={onSavedView}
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
                    actions={itemActions.actions}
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

      {itemActions.error ? (
        <div className="toast" role="alert">
          <span>{itemActions.error}</span>
          <button type="button" className="linkish" onClick={itemActions.dismissError}>
            Dismiss
          </button>
        </div>
      ) : null}

      {!askOpen && !selected ? <AskLauncher onOpen={() => openAsk()} /> : null}
    </div>
  )
}
