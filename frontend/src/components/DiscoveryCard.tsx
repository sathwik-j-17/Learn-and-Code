import type { FeedItem } from '../types/discovery'
import { Highlight } from './Highlight'
import { ItemActions, type ItemActionHandlers } from './ItemActions'
import { formatMetrics, kindLabel, relativeTime } from './format'

interface Props {
  item: FeedItem
  selected: boolean
  onSelect: (id: string) => void
  /** Open the card with the Ask AI tab. */
  onAsk?: (id: string) => void
  /** Search words to mark in the title and TL;DR. */
  highlight?: string[]
  actions?: ItemActionHandlers
}

/** Feed card: type, source, TL;DR and tags from rules (no AI call), cheap metadata. */
export function DiscoveryCard({ item, selected, onSelect, onAsk, highlight, actions }: Props) {
  const metrics = formatMetrics(item)
  const when = relativeTime(item.published_at ?? item.collected_at)
  return (
    <article
      className={`card ${selected ? 'card--selected' : ''}`}
      onClick={() => onSelect(item.id)}
      onKeyDown={(event) => {
        // Keys pressed on a button inside the card belong to that button.
        if (event.target !== event.currentTarget) return
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSelect(item.id)
        }
      }}
      role="button"
      aria-label={item.title}
      tabIndex={0}
    >
      <div className="card__head">
        <header className="card__meta">
          <span className={`card__kind card__kind--${item.kind}`}>{kindLabel(item.kind)}</span>
          <span className="card__category">{item.source_name}</span>
          {when ? <span className="card__source">{when}</span> : null}
          {metrics.map((m) => (
            <span key={m} className="card__metric">
              {m}
            </span>
          ))}
          {item.tldr ? <span className="card__metric">{item.read_minutes} min read</span> : null}
          {item.origin === 'web' ? (
            <span className="card__metric card__metric--web" title="Found by a web search; it is not in your home feed">
              From web search
            </span>
          ) : null}
        </header>
        {actions ? <ItemActions item={item} actions={actions} /> : null}
      </div>
      <h2 className="card__title">
        <Highlight text={item.title} words={highlight} />
      </h2>
      {item.tldr ? (
        <p className="card__summary">
          <Highlight text={item.tldr} words={highlight} />
        </p>
      ) : null}
      {item.match_via === 'meaning' ? (
        <p className="card__why">Related by meaning</p>
      ) : item.matched && item.matched.length > 0 ? (
        <p className="card__why">
          Matched {item.matched.join(', ')}
          {item.matched_in && item.matched_in.length > 0 ? ` in ${item.matched_in.join(', ')}` : ''}
        </p>
      ) : null}
      {item.card_tags.length > 0 ? (
        <ul className="card__tags" aria-label="Tags">
          {item.card_tags.map((tag) => (
            <li key={tag}>{tag}</li>
          ))}
        </ul>
      ) : null}
      <footer className="card__actions">
        <button
          type="button"
          className="linkish"
          onClick={(event) => {
            event.stopPropagation()
            onSelect(item.id)
          }}
        >
          Expand
        </button>
        {onAsk ? (
          <button
            type="button"
            className="linkish"
            onClick={(event) => {
              event.stopPropagation()
              onAsk(item.id)
            }}
          >
            Ask AI
          </button>
        ) : null}
        <a
          className="linkish"
          href={item.url}
          target="_blank"
          rel="noreferrer"
          onClick={(event) => event.stopPropagation()}
        >
          View source
        </a>
      </footer>
    </article>
  )
}
