import type { FeedFilter } from '../types/discovery'
import { BookmarkIcon } from './ItemActions'

const FILTERS: Array<{ id: FeedFilter; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'paper', label: 'Papers' },
  { id: 'model', label: 'Models' },
  { id: 'repo', label: 'Repos' },
  { id: 'news', label: 'News' },
  { id: 'saved', label: 'Saved' },
]

interface Props {
  value: FeedFilter
  onChange: (next: FeedFilter) => void
}

/** What kind of thing to show, or the reader's Saved list. */
export function FilterChips({ value, onChange }: Props) {
  return (
    <nav className="filters" aria-label="Filter by type">
      {FILTERS.map((f) => (
        <button
          key={f.id}
          type="button"
          className={`filters__chip ${f.id === 'saved' ? 'filters__chip--saved' : ''} ${value === f.id ? 'filters__chip--active' : ''}`}
          aria-pressed={value === f.id}
          onClick={() => onChange(f.id)}
        >
          {f.id === 'saved' ? <BookmarkIcon filled={value === 'saved'} /> : null}
          {f.label}
        </button>
      ))}
    </nav>
  )
}
