import type { Discovery } from '../types/discovery'

interface Props {
  discovery: Discovery
  selected: boolean
  onSelect: (id: string) => void
}

export function DiscoveryCard({ discovery, selected, onSelect }: Props) {
  return (
    <article
      className={`card ${selected ? 'card--selected' : ''}`}
      onClick={() => onSelect(discovery.id)}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onSelect(discovery.id)
        }
      }}
      role="button"
      tabIndex={0}
    >
      <header className="card__meta">
        <span className="card__category">{discovery.category}</span>
        <span className="card__source">{discovery.source_name}</span>
      </header>
      <h2 className="card__title">{discovery.title}</h2>
      <p className="card__summary">{discovery.summary_30s}</p>
      <p className="card__why">
        <strong>Why it matters:</strong> {discovery.why_it_matters}
      </p>
      <footer className="card__actions">
        <button type="button" className="linkish" onClick={() => onSelect(discovery.id)}>
          Read explanation
        </button>
        <a
          className="linkish"
          href={discovery.source_url}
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
