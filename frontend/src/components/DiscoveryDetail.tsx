import { useEffect, useRef, useState } from 'react'
import { summarizeItem } from '../api/client'
import { ChatPane } from './ChatPane'
import type { Discovery, FeedItem } from '../types/discovery'

interface Props {
  item: FeedItem | null
  onClose: () => void
  onSummaryReady?: (itemId: string) => void
}

type SummaryState =
  | { status: 'loading' }
  | { status: 'ready'; summary: Discovery; cached: boolean }
  | { status: 'error'; message: string }

/** Opening an item generates its plain-language summary once (then it is cached). */
export function DiscoveryDetail({ item, onClose, onSummaryReady }: Props) {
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
    summarizeItem(itemId)
      .then((res) => {
        if (cancelled) return
        setState({ status: 'ready', summary: res.summary, cached: res.cached })
        onReadyRef.current?.(itemId)
      })
      .catch((err: unknown) => {
        if (cancelled) return
        setState({
          status: 'error',
          message: err instanceof Error ? err.message : 'Could not generate a summary',
        })
      })
    return () => {
      cancelled = true
    }
  }, [itemId, attempt])

  if (!item) {
    return (
      <aside className="detail detail--empty">
        <p>Open an item to get a plain-language explanation and chat with the post.</p>
      </aside>
    )
  }

  return (
    <aside className="detail">
      <div className="detail__top">
        <p className="detail__eyebrow">
          {state.status === 'ready' ? `${state.summary.category} · ` : ''}
          {item.source_name}
        </p>
        <button type="button" className="detail__close" onClick={onClose}>
          Close
        </button>
      </div>
      <h2>{item.title}</h2>

      {state.status === 'loading' ? (
        <p className="muted" role="status">
          Generating a plain-language summary…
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

      {state.status === 'ready' ? <SummarySections summary={state.summary} /> : null}

      {state.status !== 'loading' ? <ChatPane itemId={item.id} /> : null}

      <a className="detail__source" href={item.url} target="_blank" rel="noreferrer">
        Open original source
      </a>
    </aside>
  )
}

function SummarySections({ summary }: { summary: Discovery }) {
  return (
    <>
      <section>
        <h3>30-second summary</h3>
        <p>{summary.summary_30s}</p>
      </section>
      <section>
        <h3>What problem it addresses</h3>
        <p>{summary.problem}</p>
      </section>
      <section>
        <h3>How it works</h3>
        <p>{summary.how_it_works}</p>
      </section>
      <section>
        <h3>Why it matters</h3>
        <p>{summary.why_it_matters}</p>
      </section>
      <section>
        <h3>Who should care</h3>
        <p>{summary.who_should_care}</p>
      </section>
      <details>
        <summary>Deep dive</summary>
        <p className="detail__deep">{summary.deep_dive}</p>
      </details>
      {summary.uncertainty_notes ? (
        <section>
          <h3>Uncertainty</h3>
          <p>{summary.uncertainty_notes}</p>
        </section>
      ) : null}
      <p className="detail__provenance">Summary by {summary.model}</p>
    </>
  )
}
