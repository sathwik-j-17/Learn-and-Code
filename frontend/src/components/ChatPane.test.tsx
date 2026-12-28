import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  memoryCreateChatThread,
  memoryGetChatThread,
  memoryListChatThreads,
  memorySendChatMessage,
  resetMemoryChatApi,
  setMemoryChatReply,
} from '../chat/memoryChatApi'

const sendChatMessage = vi.fn((threadId: string, content: string) =>
  memorySendChatMessage(threadId, content),
)

class FakeApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

vi.mock('../api/client', () => ({
  ApiError: FakeApiError,
  listChatThreads: (opts?: { item_id?: string }) => memoryListChatThreads(opts),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) =>
    memoryCreateChatThread(body),
  getChatThread: (id: string, opts?: { before?: number }) => memoryGetChatThread(id, opts),
  sendChatMessage: (threadId: string, content: string) => sendChatMessage(threadId, content),
}))

const { ChatPane } = await import('./ChatPane')

const reply = (content: string, follow_ups: string[] = []) => ({
  item_id: 'i1',
  reply: { role: 'assistant' as const, content },
  model: 'mock',
  context_chunks: 1,
  follow_ups,
})

describe('ChatPane', () => {
  beforeEach(() => {
    resetMemoryChatApi()
    sendChatMessage.mockClear()
    setMemoryChatReply((content) => reply(`Answer to ${content}`))
  })

  it('opens with a clean ask box and no canned questions', async () => {
    render(<ChatPane itemId="i1" />)
    expect(await screen.findByPlaceholderText('Ask anything about this post…')).toBeEnabled()
    expect(screen.queryByRole('button', { name: /new here|useful for|limitations/i })).toBeNull()
    expect(screen.queryByLabelText('Suggested follow-up questions')).toBeNull()
    expect(screen.getByRole('button', { name: 'Ask' })).toBeInTheDocument()
  })

  it('sends only the new question and shows the reply', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => reply('It is a 4B model.'))
    render(<ChatPane itemId="i1" />)
    await user.type(await screen.findByLabelText('Ask about this post'), 'How big is it?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('It is a 4B model.')).toBeInTheDocument()
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'How big is it?')
  })

  it('shows follow-up questions from the answer and asks one when tapped', async () => {
    const user = userEvent.setup()
    setMemoryChatReply((content) =>
      content === 'What is it?'
        ? reply('First answer.', ['How was it trained?', 'Is it open source?'])
        : reply('Second answer.', ['What about licensing?']),
    )
    render(<ChatPane itemId="i1" />)
    await user.type(await screen.findByLabelText('Ask about this post'), 'What is it?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    const group = await screen.findByLabelText('Suggested follow-up questions')
    expect(within(group).getAllByRole('button')).toHaveLength(2)
    await user.click(within(group).getByRole('button', { name: 'How was it trained?' }))

    expect(await screen.findByText('Second answer.')).toBeInTheDocument()
    expect(sendChatMessage).toHaveBeenLastCalledWith('t1', 'How was it trained?')
    expect(screen.queryByRole('button', { name: 'Is it open source?' })).toBeNull()
    expect(screen.getByRole('button', { name: 'What about licensing?' })).toBeInTheDocument()
  })

  it('labels background knowledge that goes beyond the article', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() =>
      reply('Olmo is fully open.\n\nBeyond the article: Llama weights are gated.'),
    )
    render(<ChatPane itemId="i1" />)
    await user.type(await screen.findByLabelText('Ask about this post'), 'Versus Llama?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Olmo is fully open.')).toBeInTheDocument()
    expect(screen.getByText('Beyond the article')).toBeInTheDocument()
    expect(screen.getByText('Llama weights are gated.')).toBeInTheDocument()
  })

  it('shows the rate-limit message and keeps the draft', async () => {
    const user = userEvent.setup()
    sendChatMessage.mockRejectedValueOnce(
      new FakeApiError(429, 'Too many chat requests. Try again in 30s.'),
    )
    render(<ChatPane itemId="i1" />)
    await user.type(await screen.findByLabelText('Ask about this post'), 'What changed?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText(/Too many chat requests/)).toBeInTheDocument()
    expect(screen.getByLabelText('Ask about this post')).toHaveValue('What changed?')
  })

  it('reloads a saved thread from the server', async () => {
    const created = await memoryCreateChatThread({ mode: 'post', item_id: 'i1' })
    await memorySendChatMessage(created.id, 'How big is it?')
    render(<ChatPane itemId="i1" />)
    expect(await screen.findByText('How big is it?')).toBeInTheDocument()
    expect(screen.getByText('Answer to How big is it?')).toBeInTheDocument()
  })

  it('uses a supplied thread id for an item instead of looking one up', async () => {
    const user = userEvent.setup()
    const supplied = await memoryCreateChatThread({ mode: 'paper', item_id: 'elsewhere' })
    await memorySendChatMessage(supplied.id, 'Saved paper question')
    render(<ChatPane itemId="i1" threadId={supplied.id} itemMode="paper" />)
    expect(await screen.findByText('Saved paper question')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Ask about this post'), 'And then?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(sendChatMessage).toHaveBeenCalledWith(supplied.id, 'And then?')
  })

  it('creates a paper thread for a paper card', async () => {
    const user = userEvent.setup()
    render(<ChatPane itemId="p1" itemMode="paper" />)
    await user.type(await screen.findByLabelText('Ask about this post'), 'What is new?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    await screen.findByText('Answer to What is new?')
    expect((await memoryGetChatThread('t1')).mode).toBe('paper')
  })

  it('groups a question and answer as one turn', async () => {
    const created = await memoryCreateChatThread({ mode: 'post', item_id: 'i1' })
    await memorySendChatMessage(created.id, 'How big is it?')
    render(<ChatPane itemId="i1" />)
    const turn = (await screen.findByText('How big is it?')).closest('.chat__turn')
    expect(turn).not.toBeNull()
    expect(within(turn as HTMLElement).getByText('Answer to How big is it?')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Copy' })).toBeInTheDocument()
  })
})
