import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ApiError,
  askConcept,
  askPaper,
  fetchBookmarks,
  fetchFeed,
  fetchItem,
  runPipeline,
} from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { navigate } from '../auth/path'
import { AskLauncher } from '../components/AskLauncher'
import { markAskSeen } from '../components/askSeen'
import { AskPanel, type AskScope, type ConceptThread } from '../components/AskPanel'
import { ConceptPanel } from '../components/ConceptPanel'
import { DiscoveryDetail } from '../components/DiscoveryDetail'
import { Feed } from '../components/Feed'
import { FilterChips } from '../components/FilterChips'
import { Omnibox } from '../components/Omnibox'
import { ResultsBar } from '../components/ResultsBar'
import { useItemActions } from '../hooks/useItemActions'
import { useSearch } from '../hooks/useSearch'
import { isOperator } from '../operator'
import type { AskConceptResponse, AskPaperResponse, FeedFilter, FeedItem } from '../types/discovery'

type Tab = 'summary' | 'ask'

/** Whether an item opened from outside the list belongs in that list. */
function fitsFilter(item: FeedItem, filter: FeedFilter): boolean {
  if (filter === 'saved') return Boolean(item.bookmarked)
  if (filter === 'all') return true
  if (filter === 'news') return item.kind === 'news' || item.kind === 'discussion'
  return item.kind === filter
}

function withItem(list: FeedItem[], item: FeedItem | null): FeedItem[] {
  return item && !list.some((i) => i.id === item.id) ? [item, ...list] : list
}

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
  // An item opened from outside the list on screen; kept in the list while it is open.
  const guest = useRef<FeedItem | null>(null)
  const [paper, setPaper] = useState<AskPaperResponse | null>(null)
  const [askingPaper, setAskingPaper] = useState(false)
  const [askError, setAskError] = useState<string | null>(null)
  const askInFlight = useRef(false)
  const [concept, setConcept] = useState<AskConceptResponse | null>(null)
  const [askingConcept, setAskingConcept] = useState(false)
  const [conceptThread, setConceptThread] = useState<ConceptThread | null>(null)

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
      setItems(pendingOverlay.current(withItem(feed.items, guest.current)))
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

  const search = useSearch(
    (found) => {
      view.current += 1
      guest.current = null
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
    guest.current = null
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
    if (guest.current?.id !== id) guest.current = null
    setPaper((current) => (current?.item.id === id ? current : null))
    setSelectedId(id)
    setTab(next)
    setScope('post')
  }, [])

  /** Open an item that may not be in the list on screen, adding it to the top if needed. */
  function openOutside(item: FeedItem, next: Tab = 'summary') {
    const [shown] = itemActions.withPending([item])
    guest.current = shown
    const listed = items.some((i) => i.id === shown.id)
    if (!listed && !searching && !fitsFilter(shown, filter)) {
      setFilter('all')
    }
    setItems((current) => withItem(current, shown))
    openItem(shown.id, next)
  }

  const openOutsideRef = useRef(openOutside)
  useEffect(() => {
    openOutsideRef.current = openOutside
  })

  const openedPost = useRef(false)
  useEffect(() => {
    if (openedPost.current || loading) return
    openedPost.current = true
    const post = new URLSearchParams(window.location.search).get('post')
    if (!post) return
    if (items.some((item) => item.id === post)) {
      openItem(post, 'ask')
      return
    }
    void fetchItem(post)
      .then((found) => openOutsideRef.current(found.item, 'ask'))
      .catch(() => setAskError('Could not open that post.'))
  }, [items, loading, openItem])

  useEffect(() => {
    if (selectedId) return
    guest.current = null
    setPaper(null)
  }, [selectedId])

  async function handleAskPaper(query: string): Promise<boolean> {
    if (askInFlight.current) return false
    askInFlight.current = true
    setAskingPaper(true)
    setAskError(null)
    try {
      const result = await askPaper(query)
      openOutsideRef.current(result.item)
      setPaper(result)
      return true
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Could not open that paper.'
      const itemId = err instanceof ApiError ? err.itemId : undefined
      if (itemId) {
        try {
          const found = await fetchItem(itemId)
          openOutsideRef.current(found.item)
          return true
        } catch {
          // Fall through to the original error.
        }
      }
      setAskError(message)
      return false
    } finally {
      askInFlight.current = false
      setAskingPaper(false)
    }
  }

  async function handleAskConcept(text: string): Promise<boolean> {
    if (askInFlight.current) return false
    askInFlight.current = true
    setAskingConcept(true)
    setAskError(null)
    try {
      const result = await askConcept(text)
      setConcept(result)
      // On phones the inspector covers the page, so clear the way for the result.
      if (!wideScreen()) {
        setSelectedId(null)
        setAskOpen(false)
      }
      if (window.scrollY > 0) window.scrollTo({ top: 0 })
      return true
    } catch (err) {
      setAskError(err instanceof Error ? err.message : 'Could not explain that concept.')
      return false
    } finally {
      askInFlight.current = false
      setAskingConcept(false)
    }
  }

  async function openConceptSource(itemId: string) {
    const known = items.find((i) => i.id === itemId) ?? concept?.related.find((i) => i.id === itemId)
    if (known) {
      openOutside(known)
      return
    }
    try {
      const found = await fetchItem(itemId)
      openOutsideRef.current(found.item)
    } catch {
      setAskError('Could not open that post.')
    }
  }

  function continueConcept() {
    if (!concept) return
    markAskSeen()
    setAutoAsk(null)
    setConceptThread((current) => ({
      id: (current?.id ?? 0) + 1,
      threadId: concept.thread_id,
      concept: concept.concept,
    }))
    setScope('all')
    setTab('ask')
    setAskOpen(true)
    setFocusTick((n) => n + 1)
  }

  const openPaper = paper && paper.item.id === selectedId ? paper : null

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
  if (!showInspector && conceptThread) setConceptThread(null)

  return (
    <div className="page">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="brand">AI Knowledge Radar</span>
          <span className="topbar__tag">Ranked AI news, papers, models and repos</span>
        </div>
        <Omnibox
          search={search}
          onAsk={openAsk}
          onAskPaper={handleAskPaper}
          askingPaper={askingPaper}
          onAskConcept={handleAskConcept}
          askingConcept={askingConcept}
        />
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
      {askingPaper ? (
        <p className="muted" role="status">
          Fetching paper… The first summary of a paper can take a few seconds.
        </p>
      ) : null}
      {askError ? (
        <p className="error" role="alert">
          {askError}{' '}
          <button type="button" className="linkish" onClick={() => setAskError(null)}>
            Dismiss
          </button>
        </p>
      ) : null}

      <main className={`layout ${showInspector ? '' : 'layout--single'}`}>
        <section className="layout__feed">
          {askingConcept ? (
            <p className="muted" role="status">
              Looking up that concept in the radar…
            </p>
          ) : null}
          {concept ? (
            <ConceptPanel
              result={concept}
              onOpenItem={(item) => openOutside(items.find((i) => i.id === item.id) ?? item)}
              onOpenSource={(id) => void openConceptSource(id)}
              onContinue={continueConcept}
              onClose={() => setConcept(null)}
            />
          ) : null}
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
                    initialSummary={
                      openPaper ? { summary: openPaper.summary, cached: openPaper.cached } : null
                    }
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
                  itemThreadId={openPaper?.thread_id ?? null}
                  conceptThread={conceptThread}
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
