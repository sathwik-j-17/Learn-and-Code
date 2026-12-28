import type { AskConceptResponse, FeedItem } from '../types/discovery'
import { AnswerText } from './ChatPane'

interface Props {
  result: AskConceptResponse
  onOpenItem: (item: FeedItem) => void
  onOpenSource: (itemId: string) => void
  onContinue: () => void
  onClose: () => void
}

/** The answer to Ask this concept: definition, cited sources and related radar items. */
export function ConceptPanel({ result, onOpenItem, onOpenSource, onContinue, onClose }: Props) {
  const answered = result.scope === 'in'
  return (
    <section className="concept" aria-label={`Concept: ${result.concept}`}>
      <div className="concept__top">
        <div>
          <p className="detail__eyebrow">Concept</p>
          <h2>{result.concept}</h2>
        </div>
        <button type="button" className="detail__close" onClick={onClose}>
          Close concept
        </button>
      </div>

      <div className="concept__definition">
        <AnswerText text={result.definition} />
      </div>

      {result.sources.length > 0 ? (
        <ul className="concept__sources" aria-label="Cited sources">
          {result.sources.map((source) => (
            <li key={source.item_id}>
              <button
                type="button"
                className="chat__chip"
                title={`${source.title} · ${source.source_name}`}
                onClick={() => onOpenSource(source.item_id)}
              >
                [{source.n}] {source.title}
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {answered ? (
        <>
          <button type="button" className="concept__continue" onClick={onContinue}>
            Continue in chat
          </button>
          <h3 className="concept__heading">Related in the radar</h3>
          {result.related.length > 0 ? (
            <ul className="concept__related" aria-label="Related items">
              {result.related.map((item) => (
                <li key={item.id}>
                  <button type="button" onClick={() => onOpenItem(item)}>
                    <span className="concept__related-title">{item.title}</span>
                    <span className="concept__related-source">{item.source_name}</span>
                    {item.snippet ? <span className="concept__related-snippet">{item.snippet}</span> : null}
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No related posts in the radar yet.</p>
          )}
        </>
      ) : null}
    </section>
  )
}
