import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DiscoveryCard } from './DiscoveryCard'
import type { FeedItem } from '../types/discovery'

export const sampleItem: FeedItem = {
  id: '1',
  title: 'acme/agent-harness',
  snippet: 'A toolkit for managing agent prompts and evaluations.',
  tldr: 'A toolkit for managing agent prompts.',
  url: 'https://github.com/acme/agent-harness',
  source_name: 'GitHub',
  source_type: 'github_search',
  section: 'news',
  kind: 'repo',
  published_at: new Date().toISOString(),
  collected_at: new Date().toISOString(),
  metrics: { stars: 1520 },
  tags: ['llm'],
  extra: {},
  rank_score: 0.7,
  summary_status: 'none',
  read_minutes: 2,
  card_tags: ['agents', 'evals'],
  bookmarked: false,
  feedback: 0,
}

describe('DiscoveryCard', () => {
  it('saves with mouse or keyboard without opening the card', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    const onBookmark = vi.fn()
    const actions = { onBookmark, onFeedback: vi.fn(), isPending: () => false }
    const { rerender } = render(
      <DiscoveryCard item={sampleItem} selected={false} onSelect={onSelect} actions={actions} />,
    )
    const save = screen.getByRole('button', { name: 'Save' })
    expect(save).toHaveAttribute('aria-pressed', 'false')
    await user.click(save)
    save.focus()
    await user.keyboard('{Enter}')
    await user.keyboard(' ')
    expect(onBookmark).toHaveBeenCalledTimes(3)
    expect(onSelect).not.toHaveBeenCalled()

    rerender(
      <DiscoveryCard item={{ ...sampleItem, bookmarked: true }} selected={false} onSelect={onSelect} actions={actions} />,
    )
    expect(screen.getByRole('button', { name: 'Save' })).toHaveAttribute('aria-pressed', 'true')
    screen.getByRole('button', { name: sampleItem.title }).focus()
    await user.keyboard('{Enter}')
    expect(onSelect).toHaveBeenCalledWith('1')
  })

  it('labels a result that came from a web search, and not a collected one', () => {
    const { rerender } = render(
      <DiscoveryCard item={{ ...sampleItem, origin: 'web' }} selected={false} onSelect={vi.fn()} />,
    )
    expect(screen.getByText('From web search')).toBeInTheDocument()
    rerender(<DiscoveryCard item={{ ...sampleItem, origin: 'collected' }} selected={false} onSelect={vi.fn()} />)
    expect(screen.queryByText('From web search')).not.toBeInTheDocument()
  })

  it('renders the type, source, TL;DR, read time and tags, and handles selection', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    render(<DiscoveryCard item={sampleItem} selected={false} onSelect={onSelect} />)

    expect(screen.getByText('acme/agent-harness')).toBeInTheDocument()
    expect(screen.getByText('Repo')).toBeInTheDocument()
    expect(screen.getByText('A toolkit for managing agent prompts.')).toBeInTheDocument()
    expect(screen.getByText('2 min read')).toBeInTheDocument()
    expect(screen.getByText('1.5K stars')).toBeInTheDocument()
    expect(within(screen.getByRole('list', { name: 'Tags' })).getAllByRole('listitem')).toHaveLength(2)
    await user.click(screen.getByRole('button', { name: /Expand/i }))
    expect(onSelect).toHaveBeenCalledWith('1')
  })

  it('marks the search words and says where they matched', () => {
    const { container } = render(
      <DiscoveryCard
        item={{ ...sampleItem, matched: ['agent'], matched_in: ['title', 'tags'] }}
        selected={false}
        onSelect={() => {}}
        highlight={['agent']}
      />,
    )
    expect(container.querySelector('.card__title mark')).toHaveTextContent('agent')
    expect(screen.getByText('Matched agent in title, tags')).toBeInTheDocument()
  })

  it('says so when a search result was found by meaning only', () => {
    render(
      <DiscoveryCard
        item={{ ...sampleItem, matched: [], match_via: 'meaning' }}
        selected={false}
        onSelect={() => {}}
      />,
    )
    expect(screen.getByText('Related by meaning')).toBeInTheDocument()
    expect(screen.queryByText(/Matched/)).not.toBeInTheDocument()
  })

  it('has no summary-ready badge any more', () => {
    render(
      <DiscoveryCard
        item={{ ...sampleItem, summary_status: 'ready' }}
        selected={false}
        onSelect={() => {}}
      />,
    )
    expect(screen.queryByText('Summary ready')).not.toBeInTheDocument()
  })

  it('shows only the title and metrics when the item has no text of its own', () => {
    render(
      <DiscoveryCard
        item={{ ...sampleItem, tldr: '', card_tags: [], snippet: 'Link to https://x.test' }}
        selected={false}
        onSelect={() => {}}
      />,
    )
    expect(screen.queryByText(/Link to/)).not.toBeInTheDocument()
    expect(screen.queryByText(/min read/)).not.toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Tags' })).not.toBeInTheDocument()
  })
})
