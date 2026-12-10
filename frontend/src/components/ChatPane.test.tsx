import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const chatWithItem = vi.fn()

class FakeApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

vi.mock('../api/client', () => ({
  ApiError: FakeApiError,
  chatWithItem: (...args: unknown[]) => chatWithItem(...args),
}))

const { ChatPane } = await import('./ChatPane')

describe('ChatPane', () => {
  beforeEach(() => {
    chatWithItem.mockReset()
  })

  it('sends the conversation and shows the grounded reply', async () => {
    const user = userEvent.setup()
    chatWithItem.mockResolvedValue({
      item_id: 'i1',
      reply: { role: 'assistant', content: 'It is a 4B model.' },
      model: 'mock',
      context_chunks: 1,
    })
    render(<ChatPane itemId="i1" />)
    await user.type(screen.getByLabelText('Ask about this post'), 'How big is it?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('It is a 4B model.')).toBeInTheDocument()
    expect(chatWithItem).toHaveBeenCalledWith('i1', [{ role: 'user', content: 'How big is it?' }])
  })

  it('shows the rate-limit message and keeps the draft', async () => {
    const user = userEvent.setup()
    chatWithItem.mockRejectedValue(
      new FakeApiError(429, 'Too many chat requests. Try again in 30s.'),
    )
    render(<ChatPane itemId="i1" />)
    await user.click(screen.getByRole('button', { name: 'What is new here?' }))
    expect(await screen.findByText(/Too many chat requests/)).toBeInTheDocument()
    expect(screen.getByLabelText('Ask about this post')).toHaveValue('What is new here?')
  })
})
