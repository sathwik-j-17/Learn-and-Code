import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Discovery, FeedItem } from '../types/discovery'

const summarizeItem = vi.fn()

vi.mock('../api/client', () => ({
  summarizeItem: (id: string) => summarizeItem(id),
}))

const { DiscoveryDetail } = await import('./DiscoveryDetail')

const item: FeedItem = {
  id: 'item-1',
  title: 'A new open model',
  snippet: 'Raw snippet from the source.',
  url: 'https://example.com/post',
  source_name: 'Hugging Face Blog',
  source_type: 'hf_blog',
  section: 'news',
  published_at: null,
  collected_at: new Date().toISOString(),
  metrics: {},
  tags: [],
  extra: {},
  rank_score: 0.5,
  summary_status: 'none',
}

const summary: Discovery = {
  id: 'd1',
  raw_item_id: 'item-1',
  title: 'A new open model',
  summary_30s: 'It is a small open model that runs on a laptop.',
  problem: 'Big models are expensive.',
  how_it_works: 'Distillation.',
  why_it_matters: 'Cheaper local inference.',
  who_should_care: 'Builders',
  category: 'Models',
  deep_dive: 'More detail',
  uncertainty_notes: '',
  relevance_score: 0.9,
  source_name: 'Hugging Face Blog',
  source_type: 'hf_blog',
  source_url: 'https://example.com/post',
  source_links: ['https://example.com/post'],
  model: 'google/gemma-3-4b-it',
  prompt_version: 'v2',
  generated_at: new Date().toISOString(),
  published_at: null,
  provider: 'hf_router',
  input_tokens: 100,
  output_tokens: 50,
  cost_usd: 0.00001,
}

describe('DiscoveryDetail', () => {
  beforeEach(() => {
    summarizeItem.mockReset()
  })

  it('generates the summary on open: loading, then sections', async () => {
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    const onReady = vi.fn()
    render(<DiscoveryDetail item={item} onClose={() => {}} onSummaryReady={onReady} />)

    expect(screen.getByRole('status')).toHaveTextContent(/Generating/)
    expect(await screen.findByText(/runs on a laptop/)).toBeInTheDocument()
    expect(summarizeItem).toHaveBeenCalledWith('item-1')
    expect(onReady).toHaveBeenCalledWith('item-1')
  })

  it('shows an error with the raw snippet and retries', async () => {
    const user = userEvent.setup()
    summarizeItem.mockRejectedValueOnce(new Error('Summary generation failed'))
    summarizeItem.mockResolvedValueOnce({ item_id: 'item-1', cached: true, summary })
    render(<DiscoveryDetail item={item} onClose={() => {}} />)

    expect(await screen.findByText('Summary generation failed')).toBeInTheDocument()
    expect(screen.getByText('Raw snippet from the source.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Try again/ }))
    expect(await screen.findByText(/runs on a laptop/)).toBeInTheDocument()
    expect(summarizeItem).toHaveBeenCalledTimes(2)
  })
})
