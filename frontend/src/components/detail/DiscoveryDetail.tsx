import { useEffect, useRef, useState } from 'react'
import { deepDiveItem, summarizeItem } from '../../api/client'
import type { Discovery, FeedItem } from '../../types/discovery'
import { safeHref } from '../../safeUrl'
import { kindLabel } from '../feed/format'
import { RelatedPapers } from './RelatedPapers'

interface Props {
  item: FeedItem | null
  /** Renders a Close button when given (the page's tab bar has its own). */
  onClose?: () => void
  /** Opens the Ask AI tab for this post. */
  onAsk?: () => void
  onSummaryReady?: (itemId: string) => void
}

/** How many times a "summarizer busy" (503) answer is retried automatically. */
const MAX_BUSY_RETRIES = 4

type SummaryState =
  | { status: 'loading'; note?: string }
  | { status: 'ready'; summary: Discovery; cached: boolean }
  | { status: 'error'; message: string }

/** Opening an item generates its plain-language summary once (then it is cached). */
export function DiscoveryDetail({ item, onClose, onAsk, onSummaryReady }: Props) {
  const [state, setState] = useState<SummaryState>({ status: 'loading' })
  const [attempt, setAttempt] = useState(0)
  const itemId = item?.id ?? null
  // Keep the latest callback without making it an effect dependency: a new callback
  // identity must not re-request the summary.
  const onReadyRef = useRef(onSummaryReady)
  useEffect(() => {
    onReadyRef.current = onSummaryReady
  }, [onSummaryReady])

  useEffect(() => {
    if (!itemId) return
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    let busyRetries = 0
    const controller = new AbortController()

    const load = () => {
      summarizeItem(itemId, controller.signal)
        .then((res) => {
          if (cancelled) return
          setState({ status: 'ready', summary: res.summary, cached: res.cached })
          onReadyRef.current?.(itemId)
        })
        .catch((err: unknown) => {
          if (cancelled) return
          // 503 = the AI provider is rate limiting us for a moment. Wait as long as the
          // server asked, then try again, instead of showing a dead end.
          const busy = err as { status?: number; retryAfter?: number }
          if ((busy.status === 503 || busy.status === 429) && busyRetries < MAX_BUSY_RETRIES) {
            busyRetries += 1
            const wait = Math.min(Math.max(busy.retryAfter ?? 8, 3), 30)
            setState({
              status: 'loading',
              note: `The AI summarizer is busy. Retrying in ${wait}s…`,
            })
            timer = setTimeout(() => {
              setState({ status: 'loading' })
              load()
            }, wait * 1000)
            return
          }
          setState({
            status: 'error',
            message: err instanceof Error ? err.message : 'Could not generate a summary',
          })
        })
    }

    load()
    return () => {
      cancelled = true
      controller.abort()
      if (timer) clearTimeout(timer)
    }
  }, [itemId, attempt])

  if (!item) {
    return (
      <aside className="detail detail--empty">
        <p>Open an item to get a plain-language explanation, and ask it questions.</p>
      </aside>
    )
  }

  return (
    <div className="detail">
      <div className="detail__top">
        <p className="detail__eyebrow">
          {kindLabel(item.kind) ? `${kindLabel(item.kind)} · ` : ''}
          {item.source_name}
        </p>
        {onClose ? (
          <button type="button" className="detail__close" onClick={onClose}>
            Close
          </button>
        ) : null}
      </div>
      <h2>{item.title}</h2>

      {state.status === 'loading' ? (
        <p className="muted" role="status">
          {state.note ?? 'Generating a plain-language summary…'}
        </p>
      ) : null}

      {state.status === 'error' ? (
        <div className="detail__error">
          <p className="error">{state.message}</p>
          {item.snippet ? <p>{item.snippet}</p> : null}
          <button type="button" className="linkish" onClick={() => {
              setState({ status: 'loading' })
              setAttempt((n) => n + 1)
            }}>
            Try again
          </button>
        </div>
      ) : null}

      {state.status === 'ready' ? <SummarySections key={state.summary.id} summary={state.summary} itemId={item.id} /> : null}

      {item.kind === 'paper' ? <RelatedPapers key={item.id} itemId={item.id} /> : null}

      {onAsk ? (
        <button type="button" className="detail__ask" onClick={onAsk}>
          Ask AI about this post
        </button>
      ) : null}

      {safeHref(item.url) ? (
        <a className="detail__source" href={safeHref(item.url)} target="_blank" rel="noreferrer">
          Open original source
        </a>
      ) : null}
    </div>
  )
}

/** The layered card: TL;DR, key points, who it is for, facts, then a deep dive on request. */
function SummarySections({ summary, itemId }: { summary: Discovery; itemId: string }) {
  const facts = Object.entries(summary.facts ?? {})
  const [deep, setDeep] = useState(summary.deep_dive ?? '')
  const [deepState, setDeepState] = useState<'idle' | 'loading' | 'error'>('idle')
  const [deepError, setDeepError] = useState('')

  async function goDeeper() {
    setDeepState('loading')
    try {
      const res = await deepDiveItem(itemId)
      setDeep(res.deep_dive)
      setDeepState('idle')
    } catch (err) {
      setDeepError(err instanceof Error ? err.message : 'Could not write the deep dive')
      setDeepState('error')
    }
  }

  return (
    <>
      <section>
        <h3>TL;DR</h3>
        <p className="detail__tldr">{summary.summary_30s}</p>
        {summary.level || summary.tags.length > 0 ? (
          <ul className="card__tags" aria-label="Level and tags">
            {summary.level ? <li className="card__tag--level">{summary.level}</li> : null}
            {summary.tags.map((tag) => (
              <li key={tag}>{tag}</li>
            ))}
          </ul>
        ) : null}
      </section>
      {summary.key_points.length > 0 ? (
        <section>
          <h3>Key points</h3>
          <ul className="detail__points">
            {summary.key_points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </section>
      ) : null}
      {summary.use_it_if ? (
        <section>
          <h3>Use it if</h3>
          <p>{summary.use_it_if}</p>
        </section>
      ) : null}
      {facts.length > 0 ? (
        <section>
          <h3>Facts</h3>
          <dl className="detail__facts">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}
      {summary.uncertainty_notes ? (
        <section>
          <h3>Not stated</h3>
          <p>{summary.uncertainty_notes}</p>
        </section>
      ) : null}
      {deep ? (
        <section>
          <h3>Deep dive</h3>
          <p className="detail__deep">{deep}</p>
        </section>
      ) : (
        <section>
          <button
            type="button"
            className="detail__deeper"
            onClick={() => void goDeeper()}
            disabled={deepState === 'loading'}
          >
            {deepState === 'loading' ? 'Writing the deep dive…' : 'Go deeper'}
          </button>
          {deepState === 'error' ? <p className="error">{deepError}</p> : null}
        </section>
      )}
      <p className="detail__provenance">Summary by {summary.model}</p>
    </>
  )
}
