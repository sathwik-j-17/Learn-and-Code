import { render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SearchState } from '../../hooks/useSearch'

const fetchWebQuota = vi.fn()

vi.mock('../../api/client', () => ({
  fetchWebQuota: () => fetchWebQuota(),
}))

const { ResultsBar } = await import('./ResultsBar')

function state(overrides: Partial<SearchState> = {}): SearchState {
  return {
    active: 'speculative decoding',
    note: '3 saved post(s) match speculative decoding.',
    info: { terms: ['speculative', 'decoding'], ignored: [], isQuestion: false, mode: 'local' },
    busy: null,
    error: null,
    run: vi.fn(),
    clear: vi.fn(),
    sinceDays: null,
    setSinceDays: vi.fn(),
    ...overrides,
  } as unknown as SearchState
}

describe('ResultsBar free-tier allowance', () => {
  beforeEach(() => {
    fetchWebQuota.mockReset()
  })

  it('says how much of a metered web source is used', async () => {
    fetchWebQuota.mockResolvedValue({
      quotas: [{ name: 'tavily', used: 12, cap: 800, period: 'month' }],
    })
    render(<ResultsBar search={state()} />)
    expect(await screen.findByText('Tavily web search: 12 of 800 used this month.')).toBeInTheDocument()
  })

  it('shows nothing when no metered source is configured or the call fails', async () => {
    fetchWebQuota.mockResolvedValue({ quotas: [] })
    const { unmount } = render(<ResultsBar search={state()} />)
    await screen.findByRole('button', { name: 'Search the web' })
    expect(screen.queryByText(/used this/)).not.toBeInTheDocument()
    unmount()

    fetchWebQuota.mockImplementation(() => Promise.reject(new Error('offline')))
    render(<ResultsBar search={state()} />)
    await screen.findByRole('button', { name: 'Search the web' })
    expect(screen.queryByText(/used this/)).not.toBeInTheDocument()
  })

  it('does not ask while there is no search on screen', () => {
    render(<ResultsBar search={state({ active: null, error: null })} />)
    expect(fetchWebQuota).not.toHaveBeenCalled()
  })
})
