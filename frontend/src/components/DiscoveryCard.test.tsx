import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DiscoveryCard } from './DiscoveryCard'
import type { Discovery } from '../types/discovery'

const sample: Discovery = {
  id: '1',
  raw_item_id: 'r1',
  title: 'Agent Harness',
  summary_30s: 'A toolkit for managing agent prompts and evaluations.',
  problem: 'Ad-hoc prompts are hard to test.',
  how_it_works: 'Versioned components and eval hooks.',
  why_it_matters: 'Makes agents more maintainable.',
  who_should_care: 'AI engineers',
  category: 'Agents',
  deep_dive: 'Details...',
  uncertainty_notes: '',
  relevance_score: 0.8,
  rank_score: 0.7,
  source_name: 'GitHub Trending',
  source_type: 'github_trending',
  source_url: 'https://github.com/acme/agent-harness',
  source_links: ['https://github.com/acme/agent-harness'],
  model: 'mock',
  prompt_version: 'v1',
  generated_at: new Date().toISOString(),
  published_at: null,
}

describe('DiscoveryCard', () => {
  it('renders summary fields and handles selection', async () => {
    const user = userEvent.setup()
    const onSelect = vi.fn()
    render(<DiscoveryCard discovery={sample} selected={false} onSelect={onSelect} />)

    expect(screen.getByText('Agent Harness')).toBeInTheDocument()
    expect(screen.getByText(/Makes agents more maintainable/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Agent Harness/i }))
    expect(onSelect).toHaveBeenCalledWith('1')
  })
})
