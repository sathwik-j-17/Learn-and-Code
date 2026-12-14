import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const searchLocal = vi.fn()
const searchWeb = vi.fn()

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  searchLocal: (...a: unknown[]) => searchLocal(...a),
  searchWeb: (...a: unknown[]) => searchWeb(...a),
}))

const { SearchBar } = await import('./SearchBar')

const item = { id: 'a', title: 'Llama 4' }

describe('SearchBar', () => {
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
    render(<SearchBar onResults={onResults} onClear={() => {}} />)
    expect(screen.queryByRole('button', { name: 'Search the web' })).toBeNull()
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'llama')
    await user.click(screen.getByRole('button', { name: 'Search' }))
    expect(searchLocal).toHaveBeenCalledWith('llama')
    expect(searchWeb).not.toHaveBeenCalled()
    expect(await screen.findByText(/1 saved post/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Search the web' }))
    expect(searchWeb).toHaveBeenCalledWith('llama')
    expect(await screen.findByText(/2 result\(s\) from the web/)).toBeInTheDocument()
    expect(screen.getByText(/Unavailable right now: github/)).toBeInTheDocument()
    expect(onResults).toHaveBeenLastCalledWith(expect.arrayContaining([expect.objectContaining({ id: 'b' })]))
  })
})
