import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  memoryCreateChatThread,
  memoryGetChatThread,
  memorySendChatMessage,
  resetMemoryChatApi,
  setMemoryChatReply,
} from '../chat/memoryChatApi'

const sendChatMessage = vi.fn((threadId: string, content: string) =>
  memorySendChatMessage(threadId, content),
)

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  listChatThreads: () => Promise.resolve({ threads: [] }),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) =>
    memoryCreateChatThread(body),
  getChatThread: (id: string) => memoryGetChatThread(id),
  sendChatMessage: (threadId: string, content: string) => sendChatMessage(threadId, content),
}))

const { ChatPane } = await import('./ChatPane')

describe('ChatPane in library (study) mode', () => {
  beforeEach(() => {
    resetMemoryChatApi()
    sendChatMessage.mockClear()
  })

  it('asks the library thread and shows cited sources', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => ({
      item_id: null,
      reply: { role: 'assistant', content: 'LoRA trains small adapters [1].' },
      model: 'mock',
      context_chunks: 1,
      scope: 'in',
      mode: 'library',
      sources: [
        { n: 1, item_id: 'a', title: 'LoRA explained', url: 'https://e.com/lora', source_name: 'HF Blog' },
      ],
    }))
    render(<ChatPane />)
    expect(screen.getByText('Study assistant')).toBeInTheDocument()
    await user.type(await screen.findByLabelText('Ask the study assistant'), 'What is LoRA?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('LoRA trains small adapters [1].')).toBeInTheDocument()
    await user.click(screen.getByText('Sources'))
    const link = screen.getByRole('link', { name: /LoRA explained/ })
    expect(link).toHaveAttribute('href', 'https://e.com/lora')
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'What is LoRA?')
  })

  it('labels general-knowledge paragraphs', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => ({
      item_id: null,
      reply: { role: 'assistant', content: 'General knowledge: decorators wrap functions.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    render(<ChatPane />)
    await user.type(await screen.findByLabelText('Ask the study assistant'), 'Python decorators?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('General knowledge')).toBeInTheDocument()
    expect(screen.getByText('decorators wrap functions.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Sources')).toBeNull()
  })
})
