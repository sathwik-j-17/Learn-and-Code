import { useEffect, useState } from 'react'
import { fetchRelatedPapers } from '../../api/client'
import { safeHref } from '../../safeUrl'
import type { RelatedPaper } from '../../types/discovery'

/**
 * "Related papers" for a paper card (Semantic Scholar). Shows nothing unless the server has a
 * key and found some, so a missing key or a busy service never leaves an error on the card.
 */
export function RelatedPapers({ itemId }: { itemId: string }) {
  const [papers, setPapers] = useState<RelatedPaper[]>([])

  useEffect(() => {
    let cancelled = false
    fetchRelatedPapers(itemId)
      .then((res) => {
        if (!cancelled) setPapers(res.status === 'ok' ? res.papers : [])
      })
      .catch(() => {
        if (!cancelled) setPapers([])
      })
    return () => {
      cancelled = true
    }
  }, [itemId])

  if (papers.length === 0) return null
  return (
    <section className="related">
      <h3>Related papers</h3>
      <ul className="related__list">
        {papers.map((p) => (
          <li key={p.url}>
            {safeHref(p.url) ? (
              <a href={safeHref(p.url)} target="_blank" rel="noreferrer">
                {p.title}
              </a>
            ) : (
              <span>{p.title}</span>
            )}
            <span className="related__meta">
              {[p.year, p.citations != null ? `${p.citations} citations` : null]
                .filter(Boolean)
                .join(' · ')}
            </span>
            {p.tldr ? <span className="related__tldr">{p.tldr}</span> : null}
          </li>
        ))}
      </ul>
      <p className="detail__provenance">From Semantic Scholar</p>
    </section>
  )
}
