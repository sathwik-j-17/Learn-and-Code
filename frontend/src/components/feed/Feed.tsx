import { DiscoveryCard } from './DiscoveryCard'
import type { FeedItem } from '../../types/discovery'

interface Props {
  items: FeedItem[]
  selectedId: string | null
  onSelect: (id: string) => void
  onAsk?: (id: string) => void
  /** Search words to mark in titles and TL;DRs. */
  highlight?: string[]
}

export function Feed({ items, selectedId, onSelect, onAsk, highlight }: Props) {
  if (items.length === 0) {
    return (
      <div className="empty">
        <h2>Nothing here yet</h2>
        <p>New AI papers, posts, repos and discussions arrive every hour. Try another type, or check back soon.</p>
      </div>
    )
  }

  return (
    <div className="feed">
      {items.map((item) => (
        <DiscoveryCard
          key={item.id}
          item={item}
          selected={item.id === selectedId}
          onSelect={onSelect}
          onAsk={onAsk}
          highlight={highlight}
        />
      ))}
    </div>
  )
}
