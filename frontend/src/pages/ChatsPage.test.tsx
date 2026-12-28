import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  memoryClearChatThreads,
  memoryCreateChatThread,
  memoryDeleteChatThread,
  memoryGetChatThread,
  memoryListChatThreads,
  memoryPatchChatThread,
  memorySendChatMessage,
  resetMemoryChatApi,
  setMemoryChatReply,
} from '../chat/memoryChatApi'

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  listChatThreads: (opts?: { q?: string; item_id?: string; limit?: number }) => memoryListChatThreads(opts),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) => memoryCreateChatThread(body),
  getChatThread: (id: string, opts?: { before?: number }) => memoryGetChatThread(id, opts),
  sendChatMessage: (threadId: string, content: string) => memorySendChatMessage(threadId, content),
  patchChatThread: (id: string, body: { title?: string; pinned?: boolean }) => memoryPatchChatThread(id, body),
  deleteChatThread: (id: string) => memoryDeleteChatThread(id),
  clearChatThreads: () => memoryClearChatThreads(),
}))

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 'u1', email: 'ada@example.com', display_name: 'Ada', role: 'user' },
    loading: false,
    logout: vi.fn(),
  }),
}))

const { ChatsPage } = await import('./ChatsPage')

describe('ChatsPage', () => {
  beforeEach(() => {
    resetMemoryChatApi()
    window.history.replaceState({}, '', '/chats')
    setMemoryChatReply((content) => ({
      item_id: null,
      reply: { role: 'assistant', content: `Answer to ${content}` },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    vi.spyOn(window, 'confirm').mockReturnValue(true)
  })

  it('groups a saved conversation and can search, rename and delete it', async () => {
    const user = userEvent.setup()
    const created = await memoryCreateChatThread({ mode: 'library' })
    await memorySendChatMessage(created.id, 'What is LoRA?')
    render(<ChatsPage />)
    expect(await screen.findByRole('button', { name: /What is LoRA\? Just now/ })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /What is LoRA\? Just now/ }))
    const conversation = await screen.findByRole('region', { name: 'Conversation' })
    const question = within(conversation).getByText('What is LoRA?', { selector: '.chat__msg--user' })
    const turn = question.closest('.chat__turn')
    expect(within(turn as HTMLElement).getByText('Answer to What is LoRA?')).toBeInTheDocument()

    await user.type(screen.getByPlaceholderText('Search chats'), 'LoRA')
    expect(await screen.findByRole('button', { name: /What is LoRA\? Just now/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Actions for What is LoRA?' }))
    await user.click(screen.getByRole('menuitem', { name: 'Rename' }))
    const title = screen.getByLabelText('Chat title')
    await user.clear(title)
    await user.type(title, 'Adapters')
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('button', { name: /Adapters Just now/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Actions for Adapters' }))
    await user.click(screen.getByRole('menuitem', { name: 'Delete' }))
    expect(await screen.findByText('No saved chats yet.')).toBeInTheDocument()
  })

  it('opens a thread from the path', async () => {
    const created = await memoryCreateChatThread({ mode: 'library' })
    await memorySendChatMessage(created.id, 'What is RAG?')
    window.history.replaceState({}, '', `/chats/${created.id}`)
    render(<ChatsPage />)
    expect(await screen.findByText('Answer to What is RAG?')).toBeInTheDocument()
  })

  it('treats a paper thread as an item chat', async () => {
    const created = await memoryCreateChatThread({ mode: 'paper', item_id: 'p1' })
    await memorySendChatMessage(created.id, 'What is the method?')
    window.history.replaceState({}, '', `/chats/${created.id}`)
    render(<ChatsPage />)
    expect(await screen.findByRole('button', { name: /Back to this post/ })).toBeInTheDocument()
    expect(await screen.findByLabelText('Ask about this post')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /What is the method\? Just now · Paper/ })).toBeInTheDocument()
  })

  it('labels a concept thread and shows it like a library chat', async () => {
    const created = await memoryCreateChatThread({ mode: 'concept' })
    await memorySendChatMessage(created.id, 'MCP')
    window.history.replaceState({}, '', `/chats/${created.id}`)
    render(<ChatsPage />)
    expect(await screen.findByText('Concept: MCP')).toBeInTheDocument()
    expect(screen.getByLabelText('Ask the study assistant')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /MCP Just now · Concept/ })).toBeInTheDocument()
  })

  it('on a phone it shows the list first, then the conversation', async () => {
    const user = userEvent.setup()
    window.matchMedia = ((query: string) => ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
      onchange: null,
    })) as typeof window.matchMedia
    const created = await memoryCreateChatThread({ mode: 'library' })
    await memorySendChatMessage(created.id, 'What is attention?')
    render(<ChatsPage />)
    expect(await screen.findByRole('button', { name: /What is attention\? Just now/ })).toBeInTheDocument()
    expect(screen.queryByLabelText('Ask the study assistant')).toBeNull()
    await user.click(screen.getByRole('button', { name: /What is attention\? Just now/ }))
    expect(await screen.findByLabelText('Ask the study assistant')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Back' })).toBeInTheDocument()
  })
})
