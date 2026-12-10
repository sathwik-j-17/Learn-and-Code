import { DiscoveryCard } from './DiscoveryCard'
import type { FeedItem } from '../types/discovery'

interface Props {
  items: FeedItem[]
  selectedId: string | null
  onSelect: (id: string) => void
}

export function Feed({ items, selectedId, onSelect }: Props) {
  if (items.length === 0) {
    return (
      <div className="empty">
        <h2>Nothing here yet</h2>
        <p>Refresh sources to collect the latest AI papers, posts, repos and discussions.</p>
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
        />
      ))}
    </div>
  )
}
