import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  memoryCreateChatThread,
  memoryDeleteChatThread,
  memoryGetChatThread,
  memoryListChatThreads,
  memorySendChatMessage,
  resetMemoryChatApi,
  setMemoryChatReply,
} from '../chat/memoryChatApi'
import type { FeedItem } from '../types/discovery'

const sendChatMessage = vi.fn((threadId: string, content: string) =>
  memorySendChatMessage(threadId, content),
)

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  listChatThreads: (opts?: { mode?: 'library' | 'post'; item_id?: string; q?: string; limit?: number }) =>
    memoryListChatThreads(opts),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) =>
    memoryCreateChatThread(body),
  getChatThread: (id: string) => memoryGetChatThread(id),
  sendChatMessage: (threadId: string, content: string) => sendChatMessage(threadId, content),
  deleteChatThread: (id: string) => memoryDeleteChatThread(id),
}))

const { AskPanel } = await import('./AskPanel')

const post = {
  id: 'p1',
  title: 'A new open model',
  kind: 'news',
  tags: [],
  extra: {},
} as unknown as FeedItem

function panel(props: Partial<Parameters<typeof AskPanel>[0]> = {}) {
  return (
    <AskPanel
      item={null}
      scope="all"
      onScope={() => {}}
      items={[]}
      autoAsk={null}
      onAutoAskHandled={() => {}}
      focusTick={0}
      {...props}
    />
  )
}

describe('AskPanel', () => {
  beforeEach(() => {
    resetMemoryChatApi()
    sendChatMessage.mockClear()
    setMemoryChatReply((content) => ({
      item_id: null,
      reply: { role: 'assistant', content: content.includes('simple') ? 'About the post.' : 'Here is what is new.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
  })

  it('with no post open it studies across the library and offers starter questions', async () => {
    const user = userEvent.setup()
    render(panel())
    expect(await screen.findByText('Across all posts')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'What to ask about' })).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'What is new in AI today?' }))
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'What is new in AI today?')
    expect(await screen.findByText('Here is what is new.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Starter questions')).toBeNull()
  })

  it('on a post it asks that post by default and can widen to all posts', async () => {
    const user = userEvent.setup()
    const onScope = vi.fn()
    const { rerender } = render(panel({ item: post, scope: 'post', onScope }))
    expect(await screen.findByText(/About: A new open model/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'This post' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(await screen.findByRole('button', { name: 'Explain this in simple terms' }))
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'Explain this in simple terms')

    await user.click(screen.getByRole('button', { name: 'All posts' }))
    expect(onScope).toHaveBeenCalledWith('all')
    setMemoryChatReply(() => ({
      item_id: null,
      reply: { role: 'assistant', content: 'Across everything.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    rerender(panel({ item: post, scope: 'all', onScope }))
    expect(screen.queryByText(/About: A new open model/)).toBeNull()
    const box = await screen.findByLabelText('Ask the study assistant')
    await waitFor(() => expect(box).toBeEnabled())
    await user.type(box, 'And in general?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(await screen.findByText('Across everything.')).toBeInTheDocument()
    expect(sendChatMessage).toHaveBeenCalledWith(expect.any(String), 'And in general?')
  })

  it('keeps each conversation when switching scope back and forth', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => ({
      item_id: null,
      reply: { role: 'assistant', content: 'Post answer.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    const { rerender } = render(panel({ item: post, scope: 'post' }))
    await user.click(await screen.findByRole('button', { name: 'Explain this in simple terms' }))
    expect(await screen.findByText('Post answer.')).toBeInTheDocument()
    rerender(panel({ item: post, scope: 'all' }))
    expect(screen.queryByText('Post answer.')).toBeNull()
    rerender(panel({ item: post, scope: 'post' }))
    expect(await screen.findByText('Post answer.')).toBeInTheDocument()
  })

  it('asks an incoming question once and tells the page it was handled', async () => {
    setMemoryChatReply(() => ({
      item_id: null,
      reply: { role: 'assistant', content: 'Answer.' },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    const handled = vi.fn()
    const { rerender } = render(panel({ autoAsk: { id: 1, text: 'What is RAG?' }, onAutoAskHandled: handled }))
    expect(await screen.findByText('Answer.')).toBeInTheDocument()
    expect(sendChatMessage).toHaveBeenCalledTimes(1)
    expect(handled).toHaveBeenCalled()
    rerender(panel({ autoAsk: { id: 1, text: 'What is RAG?' }, onAutoAskHandled: handled }))
    expect(sendChatMessage).toHaveBeenCalledTimes(1)
  })

  it('focuses the question box when asked to', async () => {
    const { rerender } = render(panel({ focusTick: 0 }))
    expect(await screen.findByLabelText('Ask the study assistant')).not.toHaveFocus()
    rerender(panel({ focusTick: 1 }))
    expect(screen.getByLabelText('Ask the study assistant')).toHaveFocus()
  })

  it('offers Hide only when the page lets it', async () => {
    const user = userEvent.setup()
    const onHide = vi.fn()
    const { rerender } = render(panel())
    expect(screen.queryByRole('button', { name: 'Hide' })).toBeNull()
    rerender(panel({ onHide }))
    await user.click(screen.getByRole('button', { name: 'Hide' }))
    expect(onHide).toHaveBeenCalled()
  })

  it('switching posts loads the other post thread', async () => {
    const user = userEvent.setup()
    const other = { ...post, id: 'p2', title: 'Another model' }
    setMemoryChatReply((content) => ({
      item_id: null,
      reply: { role: 'assistant', content: `About ${content}` },
      model: 'mock',
      context_chunks: 0,
      sources: [],
    }))
    const { rerender } = render(panel({ item: post, scope: 'post' }))
    await user.click(await screen.findByRole('button', { name: 'Explain this in simple terms' }))
    expect(await screen.findByText('About Explain this in simple terms')).toBeInTheDocument()
    rerender(panel({ item: other, scope: 'post' }))
    expect(screen.queryByText('About Explain this in simple terms')).toBeNull()
    await user.click(await screen.findByRole('button', { name: 'Explain this in simple terms' }))
    rerender(panel({ item: post, scope: 'post' }))
    expect(await screen.findByText('About Explain this in simple terms')).toBeInTheDocument()
  })

  it('starts a new library chat and can reopen a recent chat', async () => {
    const user = userEvent.setup()
    render(panel())
    await user.click(await screen.findByRole('button', { name: 'What is new in AI today?' }))
    expect(await screen.findByText('Here is what is new.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'New chat' }))
    expect(screen.queryByText('Here is what is new.')).toBeNull()
    const recent = await screen.findByLabelText('Recent library chats')
    await user.click(within(recent).getByRole('button', { name: /^What is new in AI today/ }))
    expect(await screen.findByText('Here is what is new.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Open in Chats' })).toBeInTheDocument()
  })
})
