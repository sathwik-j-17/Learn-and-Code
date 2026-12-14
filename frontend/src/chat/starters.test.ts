import { describe, expect, it } from 'vitest'
import { libraryStarters, postStarters } from './starters'
import type { FeedItem } from '../types/discovery'

function item(id: string, title: string, extra: Record<string, string> = {}, tags: string[] = []): FeedItem {
  return {
    id,
    title,
    snippet: '',
    url: 'https://e.com/' + id,
    source_name: 'x',
    source_type: 'arxiv',
    section: 'news',
    kind: 'paper',
    published_at: null,
    collected_at: new Date().toISOString(),
    metrics: {},
    tags,
    extra,
    rank_score: 0,
    summary_status: 'none',
    tldr: '',
    read_minutes: 1,
    card_tags: [],
  }
}

describe('starter questions', () => {
  it('builds library starters from what is on screen, with no AI call', () => {
    const starters = libraryStarters([
      item('1', 'A very long title about retrieval that goes on and on and on and on and on', { keywords: 'rag,agents' }),
      item('2', 'Second', { keywords: 'rag' }),
      item('3', 'Third', {}, ['agents']),
    ])
    expect(starters[0]).toBe('What is new in AI today?')
    expect(starters.some((s) => s.startsWith('Explain "A very long title'))).toBe(true)
    expect(starters.some((s) => s.includes('rag') || s.includes('agents'))).toBe(true)
    expect(starters.length).toBeLessThanOrEqual(4)
  })

  it('still offers questions when the feed is empty', () => {
    const starters = libraryStarters([])
    expect(starters).toContain('What is new in AI today?')
    expect(starters.every((s) => s.length > 0)).toBe(true)
  })

  it('does not turn license-like or multi-word tags into topics', () => {
    const starters = libraryStarters([
      item('1', 'One', {}, ['license:apache-2.0', 'big model']),
      item('2', 'Two', {}, ['license:apache-2.0', 'big model']),
    ])
    expect(starters.join(' ')).not.toMatch(/license|big model/)
  })

  it('has fixed post starters', () => {
    expect(postStarters()).toContain('Explain this in simple terms')
  })
})
