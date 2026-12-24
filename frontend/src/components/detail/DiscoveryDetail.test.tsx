import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { Discovery, FeedItem } from '../../types/discovery'

const summarizeItem = vi.fn()
const deepDiveItem = vi.fn()
const fetchRelatedPapers = vi.fn()

vi.mock('../../api/client', () => ({
  summarizeItem: (...args: unknown[]) => summarizeItem(...args),
  deepDiveItem: (id: string) => deepDiveItem(id),
  fetchRelatedPapers: (id: string) => fetchRelatedPapers(id),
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
  tldr: '',
  read_minutes: 1,
  card_tags: [],
}

const summary: Discovery = {
  id: 'd1',
  raw_item_id: 'item-1',
  title: 'A new open model',
  summary_30s: 'It is a small open model that runs on a laptop.',
  problem: '',
  how_it_works: '',
  why_it_matters: '',
  who_should_care: '',
  category: 'Models',
  deep_dive: '',
  uncertainty_notes: 'Benchmarks are not in the text.',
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
  kind: 'model',
  key_points: ['Runs on a laptop.', 'Distilled from a larger model.', 'Open weights.'],
  use_it_if: 'You want local inference without a GPU.',
  facts: { Size: '4B', Licence: 'Apache-2.0' },
  level: 'beginner',
  tags: ['local', 'distillation'],
}

describe('DiscoveryDetail', () => {
  beforeEach(() => {
    summarizeItem.mockReset()
    deepDiveItem.mockReset()
    fetchRelatedPapers.mockReset()
    fetchRelatedPapers.mockResolvedValue({ status: 'off', papers: [] })
  })

  it('lists related papers on a paper card, and does not ask for them on other cards', async () => {
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    fetchRelatedPapers.mockResolvedValue({
      status: 'ok',
      papers: [
        {
          title: 'Medusa: faster decoding',
          url: 'https://www.semanticscholar.org/paper/a',
          year: 2024,
          citations: 321,
          tldr: 'Adds extra decoding heads.',
        },
      ],
    })
    const paper = { ...item, id: 'paper-1', kind: 'paper' as const }
    const { unmount } = render(<DiscoveryDetail item={paper} onClose={() => {}} />)
    const link = await screen.findByRole('link', { name: 'Medusa: faster decoding' })
    expect(link).toHaveAttribute('href', 'https://www.semanticscholar.org/paper/a')
    expect(screen.getByText('2024 · 321 citations')).toBeInTheDocument()
    expect(fetchRelatedPapers).toHaveBeenCalledWith('paper-1')
    unmount()

    fetchRelatedPapers.mockClear()
    render(<DiscoveryDetail item={item} onClose={() => {}} />)
    await screen.findByText(/runs on a laptop\./)
    expect(fetchRelatedPapers).not.toHaveBeenCalled()
  })

  it('shows no related box when the server has no key or the call fails', async () => {
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    const paper = { ...item, kind: 'paper' as const }
    fetchRelatedPapers.mockRejectedValue(new Error('network'))
    render(<DiscoveryDetail item={paper} onClose={() => {}} />)
    await screen.findByText(/runs on a laptop\./)
    expect(screen.queryByText('Related papers')).not.toBeInTheDocument()
  })

  it('renders the layered card: TL;DR, key points, use it if, facts, not stated', async () => {
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    render(<DiscoveryDetail item={item} onClose={() => {}} />)

    expect(await screen.findByText(/runs on a laptop\./)).toBeInTheDocument()
    expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(
      expect.arrayContaining(['Runs on a laptop.', 'Open weights.', 'beginner', 'local']),
    )
    expect(screen.getByText('You want local inference without a GPU.')).toBeInTheDocument()
    expect(screen.getByText('Licence')).toBeInTheDocument()
    expect(screen.getByText('Apache-2.0')).toBeInTheDocument()
    expect(screen.getByText('Benchmarks are not in the text.')).toBeInTheDocument()
    expect(screen.queryByText('How it works')).not.toBeInTheDocument()
  })

  it('writes the deep dive only when asked', async () => {
    const user = userEvent.setup()
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    deepDiveItem.mockResolvedValue({ item_id: 'item-1', cached: false, deep_dive: 'Three paragraphs.' })
    render(<DiscoveryDetail item={item} onClose={() => {}} />)

    await screen.findByText(/runs on a laptop\./)
    expect(deepDiveItem).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Go deeper' }))
    expect(await screen.findByText('Three paragraphs.')).toBeInTheDocument()
    expect(deepDiveItem).toHaveBeenCalledWith('item-1')
    expect(screen.queryByRole('button', { name: 'Go deeper' })).not.toBeInTheDocument()
  })

  it('shows a stored deep dive straight away and reports a failed one', async () => {
    const user = userEvent.setup()
    summarizeItem.mockResolvedValueOnce({
      item_id: 'item-1',
      cached: true,
      summary: { ...summary, deep_dive: 'Stored deep dive.' },
    })
    const first = render(<DiscoveryDetail item={item} onClose={() => {}} />)
    expect(await screen.findByText('Stored deep dive.')).toBeInTheDocument()
    first.unmount()

    summarizeItem.mockResolvedValueOnce({ item_id: 'item-1', cached: true, summary })
    deepDiveItem.mockRejectedValueOnce(new Error('The deep dive failed. Try again shortly.'))
    render(<DiscoveryDetail item={item} onClose={() => {}} />)
    await user.click(await screen.findByRole('button', { name: 'Go deeper' }))
    expect(await screen.findByText(/deep dive failed/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Go deeper' })).toBeEnabled()
  })

  it('generates the summary on open: loading, then sections', async () => {
    summarizeItem.mockResolvedValue({ item_id: 'item-1', cached: false, summary })
    const onReady = vi.fn()
    render(<DiscoveryDetail item={item} onClose={() => {}} onSummaryReady={onReady} />)

    expect(screen.getByRole('status')).toHaveTextContent(/Generating/)
    expect(await screen.findByText(/runs on a laptop/)).toBeInTheDocument()
    expect(summarizeItem).toHaveBeenCalledWith('item-1', expect.any(AbortSignal))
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
