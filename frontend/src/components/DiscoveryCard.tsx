import type { FeedItem } from '../types/discovery'
import { formatMetrics, relativeTime } from './format'

interface Props {
  item: FeedItem
  selected: boolean
  onSelect: (id: string) => void
  /** Open the card with the Ask AI tab. */
  onAsk?: (id: string) => void
}

/** Raw feed card: title, source, extractive snippet, cheap metadata. No AI summary here. */
export function DiscoveryCard({ item, selected, onSelect, onAsk }: Props) {
  const metrics = formatMetrics(item)
  const when = relativeTime(item.published_at ?? item.collected_at)
  return (
    <article
      className={`card ${selected ? 'card--selected' : ''}`}
      onClick={() => onSelect(item.id)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSelect(item.id)
        }
      }}
      role="button"
      aria-label={item.title}
      tabIndex={0}
    >
      <header className="card__meta">
        <span className="card__category">{item.source_name}</span>
        {when ? <span className="card__source">{when}</span> : null}
        {metrics.map((m) => (
          <span key={m} className="card__metric">
            {m}
          </span>
        ))}
        {item.summary_status === 'ready' ? (
          <span className="card__badge">Summary ready</span>
        ) : null}
      </header>
      <h2 className="card__title">{item.title}</h2>
      {item.snippet ? <p className="card__summary">{item.snippet}</p> : null}
      <footer className="card__actions">
        <button
          type="button"
          className="linkish"
          onClick={(event) => {
            event.stopPropagation()
            onSelect(item.id)
          }}
        >
          Explain this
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
