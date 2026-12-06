import type { Discovery } from '../types/discovery'

interface Props {
  discovery: Discovery | null
  onClose: () => void
}

export function DiscoveryDetail({ discovery, onClose }: Props) {
  if (!discovery) {
    return (
      <aside className="detail detail--empty">
        <p>Select a discovery to open the progressive explanation.</p>
      </aside>
    )
  }

  return (
    <aside className="detail">
      <div className="detail__top">
        <p className="detail__eyebrow">
          {discovery.category} · {discovery.source_name}
        </p>
        <button type="button" className="detail__close" onClick={onClose}>
          Close
        </button>
      </div>
      <h2>{discovery.title}</h2>
      <section>
        <h3>30-second summary</h3>
        <p>{discovery.summary_30s}</p>
      </section>
      <section>
        <h3>What problem it addresses</h3>
        <p>{discovery.problem}</p>
      </section>
      <section>
        <h3>How it works</h3>
        <p>{discovery.how_it_works}</p>
      </section>
      <section>
        <h3>Why it matters</h3>
        <p>{discovery.why_it_matters}</p>
      </section>
      <section>
        <h3>Who should care</h3>
        <p>{discovery.who_should_care}</p>
      </section>
      <section>
        <h3>Deep dive</h3>
        <p className="detail__deep">{discovery.deep_dive}</p>
      </section>
      {discovery.uncertainty_notes ? (
        <section>
          <h3>Uncertainty</h3>
          <p>{discovery.uncertainty_notes}</p>
        </section>
      ) : null}
      <a className="detail__source" href={discovery.source_url} target="_blank" rel="noreferrer">
        Open original source
      </a>
    </aside>
  )
}
