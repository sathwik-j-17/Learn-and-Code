import type { FeedItem } from '../../types/discovery'

const METRIC_LABELS: Array<[string, string]> = [
  ['points', 'points'],
  ['upvotes', 'upvotes'],
  ['stars', 'stars'],
  ['trending_score', 'trending'],
  ['likes', 'likes'],
  ['comments', 'comments'],
]

export function formatMetrics(item: FeedItem): string[] {
  const out: string[] = []
  for (const [key, label] of METRIC_LABELS) {
    const value = item.metrics[key]
    if (typeof value === 'number' && value > 0) {
      out.push(`${compact(value)} ${label}`)
    }
    if (out.length === 2) break
  }
  return out
}

export function compact(value: number): string {
  return new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(
    value,
  )
}

export function relativeTime(iso: string | null, now: Date = new Date()): string {
  if (!iso) return ''
  const then = new Date(iso)
  const hours = Math.round((now.getTime() - then.getTime()) / 3_600_000)
  if (Number.isNaN(hours)) return ''
  if (hours < 1) return 'just now'
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  return days === 1 ? '1 day ago' : `${days} days ago`
}

const KIND_LABELS: Record<string, string> = {
  paper: 'Paper',
  model: 'Model',
  repo: 'Repo',
  news: 'News',
  discussion: 'Discussion',
}

export function kindLabel(kind: string): string {
  return KIND_LABELS[kind] ?? ''
}
