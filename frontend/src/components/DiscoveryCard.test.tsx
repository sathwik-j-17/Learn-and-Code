import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DiscoveryCard } from './DiscoveryCard'
import type { FeedItem } from '../types/discovery'

export const sampleItem: FeedItem = {
  id: '1',
  title: 'acme/agent-harness',
  snippet: 'A toolkit for managing agent prompts and evaluations.',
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
}

describe('DiscoveryCard', () => {
  it('renders the raw card and handles selection', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    render(<DiscoveryCard item={sampleItem} selected={false} onSelect={onSelect} />)

    expect(screen.getByText('acme/agent-harness')).toBeInTheDocument()
    expect(screen.getByText(/managing agent prompts/)).toBeInTheDocument()
    expect(screen.getByText('1.5K stars')).toBeInTheDocument()
    expect(screen.queryByText('Summary ready')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Explain this/i }))
    expect(onSelect).toHaveBeenCalledWith('1')
  })

  it('shows a badge when the summary is cached', () => {
    render(
      <DiscoveryCard
        item={{ ...sampleItem, summary_status: 'ready' }}
        selected={false}
        onSelect={() => {}}
      />,
    )
    expect(screen.getByText('Summary ready')).toBeInTheDocument()
  })
})
