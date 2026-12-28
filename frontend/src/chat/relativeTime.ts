export function relativeTime(iso: string, now = Date.now()): string {
  const then = new Date(iso).getTime()
  if (Number.isNaN(then)) return ''
  const delta = Math.max(0, now - then)
  const minutes = Math.floor(delta / 60_000)
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.floor(hours / 24)
  if (days < 7) return `${days}d ago`
  return new Date(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export type ThreadGroup = 'Pinned' | 'Today' | 'Yesterday' | 'Previous 7 days' | 'Older'

export function groupThreads<T extends { pinned?: boolean; updated_at: string }>(
  threads: T[],
  now = new Date(),
): Array<{ label: ThreadGroup; threads: T[] }> {
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const startYesterday = startToday - 86_400_000
  const startWeek = startToday - 6 * 86_400_000
  const buckets: Record<ThreadGroup, T[]> = {
    Pinned: [],
    Today: [],
    Yesterday: [],
    'Previous 7 days': [],
    Older: [],
  }
  for (const thread of threads) {
    if (thread.pinned) {
      buckets.Pinned.push(thread)
      continue
    }
    const stamp = new Date(thread.updated_at).getTime()
    if (stamp >= startToday) buckets.Today.push(thread)
    else if (stamp >= startYesterday) buckets.Yesterday.push(thread)
    else if (stamp >= startWeek) buckets['Previous 7 days'].push(thread)
    else buckets.Older.push(thread)
  }
  return (Object.keys(buckets) as ThreadGroup[])
    .filter((label) => buckets[label].length > 0)
    .map((label) => ({ label, threads: buckets[label] }))
}
