import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { FeedItem } from '../types/discovery'

const searchLocal = vi.fn()
const searchWeb = vi.fn()

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  searchLocal: (...a: unknown[]) => searchLocal(...a),
  searchWeb: (...a: unknown[]) => searchWeb(...a),
  fetchWebQuota: () => Promise.resolve({ quotas: [] }),
}))

const { Omnibox } = await import('./Omnibox')
const { ResultsBar } = await import('./ResultsBar')
const { useSearch } = await import('../hooks/useSearch')

const item = { id: 'a', title: 'Llama 4' } as FeedItem

function Harness({
  onResults,
  onAsk,
  onAskPaper,
  onAskConcept,
}: {
  onResults: (items: FeedItem[]) => void
  onAsk: (q: string) => void
  onAskPaper?: (q: string) => Promise<boolean>
  onAskConcept?: (q: string) => Promise<boolean>
}) {
  const search = useSearch(onResults, () => {})
  return (
    <>
      <Omnibox search={search} onAsk={onAsk} onAskPaper={onAskPaper} onAskConcept={onAskConcept} />
      <ResultsBar search={search} onAsk={onAsk} />
    </>
  )
}

describe('Omnibox with results bar', () => {
  beforeEach(() => {
    searchLocal.mockReset()
    searchWeb.mockReset()
  })

  it('searches saved posts first and fetches the web only on the button', async () => {
    const user = userEvent.setup()
    const onResults = vi.fn()
    searchLocal.mockResolvedValue({ query: 'llama', items: [item], count: 1, mode: 'local', cached: false, sources: [] })
    searchWeb.mockResolvedValue({
      query: 'llama',
      items: [item, { id: 'b', title: 'Llama paper' }],
      count: 2,
      mode: 'web',
      cached: false,
      sources: [
        { name: 'arxiv', status: 'ok', found: 1, created: 1 },
        { name: 'github', status: 'error', found: 0, created: 0 },
      ],
    })
    render(<Harness onResults={onResults} onAsk={() => {}} />)
    expect(screen.queryByRole('button', { name: 'Search the web' })).toBeNull()
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'llama')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(searchLocal).toHaveBeenCalledWith('llama', { kind: 'all', sinceDays: null })
    expect(searchWeb).not.toHaveBeenCalled()
    expect(await screen.findByText(/1 radar post/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Search the web' }))
    expect(searchWeb).toHaveBeenCalledWith('llama', { kind: 'all', sinceDays: null })
    expect(await screen.findByText(/2 result\(s\) from the web/)).toBeInTheDocument()
    expect(screen.getByText(/Unavailable right now: github/)).toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox'), '7')
    expect(searchWeb).toHaveBeenLastCalledWith('llama', { kind: 'all', sinceDays: 7 })
    expect(searchLocal).toHaveBeenCalledTimes(1)
    expect(onResults).toHaveBeenLastCalledWith(expect.arrayContaining([expect.objectContaining({ id: 'b' })]))
  })

  it('Ask AI sends the typed text to the assistant, not to search', async () => {
    const user = userEvent.setup()
    const onAsk = vi.fn()
    render(<Harness onResults={() => {}} onAsk={onAsk} />)
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'how does RAG work?')
    await user.click(screen.getByRole('button', { name: 'Ask AI' }))
    expect(onAsk).toHaveBeenCalledWith('how does RAG work?')
    expect(searchLocal).not.toHaveBeenCalled()
    expect(screen.getByLabelText('Search posts, models and papers')).toHaveValue('')
  })

  it('offers Ask this paper for an arXiv URL and keeps Enter for search', async () => {
    const user = userEvent.setup()
    const onAskPaper = vi.fn().mockResolvedValue(true)
    searchLocal.mockResolvedValue({ query: 'x', items: [], count: 0, mode: 'local', cached: false, sources: [] })
    render(<Harness onResults={() => {}} onAsk={() => {}} onAskPaper={onAskPaper} />)
    const box = screen.getByLabelText('Search posts, models and papers')
    await user.type(box, 'https://example.com/abs/1706.03762')
    expect(screen.queryByRole('button', { name: 'Ask this paper' })).toBeNull()
    await user.clear(box)
    await user.type(box, 'https://arxiv.org/abs/1706.03762{Enter}')
    expect(searchLocal).toHaveBeenCalledWith('https://arxiv.org/abs/1706.03762', expect.anything())
    expect(onAskPaper).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Ask this paper' })).toBeNull()
    await user.type(box, 'v2')
    await user.click(screen.getByRole('button', { name: 'Ask this paper' }))
    expect(onAskPaper).toHaveBeenCalledWith('https://arxiv.org/abs/1706.03762v2')
    expect(box).toHaveValue('')
  })

  it('offers Ask this concept for a short topic and Ask this paper for an arXiv id', async () => {
    const user = userEvent.setup()
    const onAskConcept = vi.fn().mockResolvedValue(true)
    render(
      <Harness onResults={() => {}} onAsk={() => {}} onAskPaper={vi.fn()} onAskConcept={onAskConcept} />,
    )
    const box = screen.getByLabelText('Search posts, models and papers')
    await user.type(box, '1706.03762')
    expect(screen.getByRole('button', { name: 'Ask this paper' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Ask this concept' })).toBeNull()
    await user.clear(box)
    await user.type(box, 'MCP')
    await user.click(screen.getByRole('button', { name: 'Ask this concept' }))
    expect(onAskConcept).toHaveBeenCalledWith('MCP')
    expect(box).toHaveValue('')
  })

  it('Ask AI with an empty box just opens the assistant', async () => {
    const user = userEvent.setup()
    const onAsk = vi.fn()
    render(<Harness onResults={() => {}} onAsk={onAsk} />)
    await user.click(screen.getByRole('button', { name: 'Ask AI' }))
    expect(onAsk).toHaveBeenCalledWith('')
  })

  it('jumps into the box with / and Ctrl+K, but not while typing elsewhere', async () => {
    const user = userEvent.setup()
    render(
      <>
        <input aria-label="other" />
        <Harness onResults={() => {}} onAsk={() => {}} />
      </>,
    )
    const box = screen.getByLabelText('Search posts, models and papers')
    await user.keyboard('/')
    expect(box).toHaveFocus()
    await user.click(screen.getByLabelText('other'))
    await user.keyboard('/')
    expect(screen.getByLabelText('other')).toHaveValue('/')
    await user.keyboard('{Control>}k{/Control}')
    expect(box).toHaveFocus()
  })

  it('shows a rate-limit message from the server', async () => {
    const user = userEvent.setup()
    const { ApiError } = await import('../api/client')
    const err = new ApiError(429, 'x')
    err.status = 429
    err.message = 'Too many searches. Try again in 40s.'
    searchLocal.mockRejectedValue(err)
    render(<Harness onResults={() => {}} onAsk={() => {}} />)
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'llama')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(await screen.findByText('Too many searches. Try again in 40s.')).toBeInTheDocument()
  })
})

describe('search v2 in the results bar', () => {
  beforeEach(() => {
    searchLocal.mockReset()
    searchWeb.mockReset()
  })

  const answer = (overrides = {}) => ({
    query: 'how does RAG work?',
    items: [item],
    count: 1,
    mode: 'local',
    cached: false,
    sources: [],
    interpreted: {
      terms: ['rag'],
      phrases: [],
      ignored: ['how', 'does', 'work'],
      recent: false,
      popular: false,
      is_question: true,
      kinds: [],
      since_days: null,
    },
    ...overrides,
  })

  it('says what it searched for, which words it ignored, and offers Ask AI for a question', async () => {
    const user = userEvent.setup()
    const onAsk = vi.fn()
    searchLocal.mockResolvedValue(answer())
    render(<Harness onResults={() => {}} onAsk={onAsk} />)
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'how does RAG work?')
    await user.click(screen.getByRole('button', { name: 'Search' }))

    expect(await screen.findByText(/1 radar post\(s\) match rag/)).toBeInTheDocument()
    expect(screen.getByText('Ignored common words: how, does, work')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Ask AI this question' }))
    expect(onAsk).toHaveBeenCalledWith('how does RAG work?')
  })

  it('does not offer Ask AI for a plain keyword search', async () => {
    const user = userEvent.setup()
    searchLocal.mockResolvedValue(
      answer({ interpreted: { ...answer().interpreted, ignored: [], is_question: false } }),
    )
    render(<Harness onResults={() => {}} onAsk={() => {}} />)
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'rag')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await screen.findByText(/1 radar post/)
    expect(screen.queryByRole('button', { name: 'Ask AI this question' })).toBeNull()
    expect(screen.queryByText(/Ignored common words/)).toBeNull()
  })

  it('re-runs the same search with the chosen time window', async () => {
    const user = userEvent.setup()
    searchLocal.mockResolvedValue(answer())
    render(<Harness onResults={() => {}} onAsk={() => {}} />)
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'rag')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    await screen.findByText(/1 radar post/)

    await user.selectOptions(screen.getByRole('combobox'), 'Past week')
    expect(searchLocal).toHaveBeenLastCalledWith('rag', { kind: 'all', sinceDays: 7 })
  })
})
