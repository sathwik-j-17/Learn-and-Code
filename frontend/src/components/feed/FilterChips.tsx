import type { FeedFilter } from '../../types/discovery'

const FILTERS: Array<{ id: FeedFilter; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'paper', label: 'Papers' },
  { id: 'model', label: 'Models' },
  { id: 'repo', label: 'Repos' },
  { id: 'news', label: 'News' },
]

interface Props {
  value: FeedFilter
  onChange: (next: FeedFilter) => void
}

/** What kind of thing to show. Replaces the old Today / Hub radar / Study chat tabs. */
export function FilterChips({ value, onChange }: Props) {
  return (
    <nav className="filters" aria-label="Filter by type">
      {FILTERS.map((f) => (
        <button
          key={f.id}
          type="button"
          className={`filters__chip ${value === f.id ? 'filters__chip--active' : ''}`}
          aria-pressed={value === f.id}
          onClick={() => onChange(f.id)}
        >
          {f.label}
        </button>
      ))}
    </nav>
  )
}
