import { DiscoveryCard } from './DiscoveryCard'
import type { Discovery } from '../types/discovery'

interface Props {
  items: Discovery[]
  selectedId: string | null
  onSelect: (id: string) => void
}

export function Feed({ items, selectedId, onSelect }: Props) {
  if (items.length === 0) {
    return (
      <div className="empty">
        <h2>No discoveries yet</h2>
        <p>Run the stub pipeline to seed the feed with sample AI developments.</p>
      </div>
    )
  }

  return (
    <div className="feed">
      {items.map((item) => (
        <DiscoveryCard
          key={item.id}
          discovery={item}
          selected={item.id === selectedId}
          onSelect={onSelect}
        />
      ))}
    </div>
  )
}
