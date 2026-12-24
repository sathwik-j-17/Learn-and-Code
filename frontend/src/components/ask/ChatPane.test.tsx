import { render, screen, within } from '@testing-library/react'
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

vi.mock('../../api/client', () => ({
  ApiError: FakeApiError,
  chatWithItem: (...args: unknown[]) => chatWithItem(...args),
}))

const { ChatPane } = await import('./ChatPane')

const reply = (content: string, follow_ups: string[] = []) => ({
  item_id: 'i1',
  reply: { role: 'assistant', content },
  model: 'mock',
  context_chunks: 1,
  follow_ups,
})

describe('ChatPane', () => {
  beforeEach(() => {
    chatWithItem.mockReset()
  })

  it('opens with a clean ask box and no canned questions', () => {
    render(<ChatPane itemId="i1" />)
    expect(screen.getByPlaceholderText('Ask anything about this post…')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /new here|useful for|limitations/i })).toBeNull()
    expect(screen.queryByLabelText('Suggested follow-up questions')).toBeNull()
    // Only the Ask button exists before the first question.
    expect(screen.getAllByRole('button')).toHaveLength(1)
  })

  it('sends the conversation and shows the reply', async () => {
    const user = userEvent.setup()
    chatWithItem.mockResolvedValue(reply('It is a 4B model.'))
    render(<ChatPane itemId="i1" />)
    await user.type(screen.getByLabelText('Ask about this post'), 'How big is it?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('It is a 4B model.')).toBeInTheDocument()
    expect(chatWithItem).toHaveBeenCalledWith('i1', [{ role: 'user', content: 'How big is it?' }])
  })

  it('shows follow-up questions from the answer and asks one when tapped', async () => {
    const user = userEvent.setup()
    chatWithItem
      .mockResolvedValueOnce(reply('First answer.', ['How was it trained?', 'Is it open source?']))
      .mockResolvedValueOnce(reply('Second answer.', ['What about licensing?']))
    render(<ChatPane itemId="i1" />)
    await user.type(screen.getByLabelText('Ask about this post'), 'What is it?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    const group = await screen.findByLabelText('Suggested follow-up questions')
    expect(within(group).getAllByRole('button')).toHaveLength(2)
    await user.click(within(group).getByRole('button', { name: 'How was it trained?' }))

    expect(await screen.findByText('Second answer.')).toBeInTheDocument()
    expect(chatWithItem).toHaveBeenLastCalledWith('i1', [
      { role: 'user', content: 'What is it?' },
      { role: 'assistant', content: 'First answer.' },
      { role: 'user', content: 'How was it trained?' },
    ])
    // The old chips are replaced by the ones that came with the newest answer.
    expect(screen.queryByRole('button', { name: 'Is it open source?' })).toBeNull()
    expect(screen.getByRole('button', { name: 'What about licensing?' })).toBeInTheDocument()
  })

  it('labels background knowledge that goes beyond the article', async () => {
    const user = userEvent.setup()
    chatWithItem.mockResolvedValue(
      reply('Olmo is fully open.\n\nBeyond the article: Llama weights are gated.'),
    )
    render(<ChatPane itemId="i1" />)
    await user.type(screen.getByLabelText('Ask about this post'), 'Versus Llama?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Olmo is fully open.')).toBeInTheDocument()
    expect(screen.getByText('Beyond the article')).toBeInTheDocument()
    expect(screen.getByText('Llama weights are gated.')).toBeInTheDocument()
  })

  it('shows the rate-limit message and keeps the draft', async () => {
    const user = userEvent.setup()
    chatWithItem.mockRejectedValue(
      new FakeApiError(429, 'Too many chat requests. Try again in 30s.'),
    )
    render(<ChatPane itemId="i1" />)
    await user.type(screen.getByLabelText('Ask about this post'), 'What changed?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Too many chat requests/)).toBeInTheDocument()
    expect(screen.getByLabelText('Ask about this post')).toHaveValue('What changed?')
  })
})
