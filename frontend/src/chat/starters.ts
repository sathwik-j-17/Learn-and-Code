import type { FeedItem } from '../types/discovery'

const POST_STARTERS = [
  'Explain this in simple terms',
  'What is the main takeaway?',
  'What are the limits or open questions?',
  'How does it compare with similar work?',
]

/** Starter questions for the empty Ask AI panel. Built from today's items with no AI call. */
export function postStarters(): string[] {
  return POST_STARTERS
}

const EVERGREEN = ['How does retrieval-augmented generation (RAG) work?']

export function libraryStarters(items: FeedItem[]): string[] {
  const out: string[] = ['What is new in AI today?']
  const top = items.find((i) => i.title.trim().length > 0)
  if (top) out.push(`Explain "${shorten(top.title, 60)}" simply`)
  const topic = commonTopic(items)
  if (topic) out.push(`Which recent posts are about ${topic}?`)
  out.push(...EVERGREEN)
  return out.slice(0, 4)
}

function commonTopic(items: FeedItem[]): string | null {
  const counts = new Map<string, number>()
  for (const item of items) {
    const seen = new Set<string>()
    // Rule-made topics (rag, agents, ...) live in extra.keywords; tags come from the source.
    const keywords = (item.extra.keywords ?? '').split(',')
    for (const tag of [...keywords, ...item.tags]) {
      const t = tag.trim().toLowerCase()
      // Rule-made topic tags are short single tokens; skip phrases and license-like tags.
      if (!t || t.length > 20 || t.includes(' ') || t.includes(':') || seen.has(t)) continue
      seen.add(t)
      counts.set(t, (counts.get(t) ?? 0) + 1)
    }
  }
  let best: string | null = null
  let bestCount = 1
  for (const [tag, n] of counts) {
    if (n > bestCount) {
      best = tag
      bestCount = n
    }
  }
  return best
}

function shorten(text: string, max: number): string {
  const clean = text.replace(/\s+/g, ' ').trim()
  return clean.length <= max ? clean : clean.slice(0, max - 1).trimEnd() + '…'
}
