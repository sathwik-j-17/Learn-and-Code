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
  kind: 'news',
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

  it('retries automatically when the summarizer is busy (503), then shows the summary', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const busy = Object.assign(new Error('busy'), { status: 503, retryAfter: 4 })
      summarizeItem.mockRejectedValueOnce(busy)
      summarizeItem.mockResolvedValueOnce({ item_id: 'item-1', cached: false, summary })
      render(<DiscoveryDetail item={item} onClose={() => {}} />)

      expect(await screen.findByText(/busy\. Retrying in 4s/)).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Try again/ })).not.toBeInTheDocument()
      await vi.advanceTimersByTimeAsync(4100)
      expect(await screen.findByText(/runs on a laptop/)).toBeInTheDocument()
      expect(summarizeItem).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('gives up after a few busy answers and offers Try again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const busy = Object.assign(new Error('The AI summarizer is busy'), { status: 503, retryAfter: 3 })
      summarizeItem.mockRejectedValue(busy)
      render(<DiscoveryDetail item={item} onClose={() => {}} />)
      for (let i = 0; i < 5; i++) await vi.advanceTimersByTimeAsync(3100)
      expect(await screen.findByRole('button', { name: /Try again/ })).toBeInTheDocument()
      expect(summarizeItem).toHaveBeenCalledTimes(5) // first try + 4 retries
    } finally {
      vi.useRealTimers()
    }
  })
})
