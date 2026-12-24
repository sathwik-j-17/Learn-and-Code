import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { resetChatStore } from '../../chat/chatStore'
import type { FeedItem } from '../../types/discovery'

const studyChat = vi.fn()
const chatWithItem = vi.fn()

vi.mock('../../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  chatWithItem: (...a: unknown[]) => chatWithItem(...a),
  studyChat: (...a: unknown[]) => studyChat(...a),
}))

const { AskPanel } = await import('./AskPanel')

const post = {
  id: 'p1',
  title: 'A new open model',
  kind: 'news',
  tags: [],
  extra: {},
} as unknown as FeedItem

const reply = (content: string) => ({
  item_id: null,
  reply: { role: 'assistant', content },
  model: 'mock',
  context_chunks: 0,
  sources: [],
})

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
    studyChat.mockReset()
    chatWithItem.mockReset()
    resetChatStore()
  })

  it('with no post open it studies across the library and offers starter questions', async () => {
    const user = userEvent.setup()
    studyChat.mockResolvedValue(reply('Here is what is new.'))
    render(panel())
    expect(screen.getByText('Across all posts')).toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'What to ask about' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'What is new in AI today?' }))
    expect(studyChat).toHaveBeenCalledWith([{ role: 'user', content: 'What is new in AI today?' }])
    expect(await screen.findByText('Here is what is new.')).toBeInTheDocument()
    // Starters are only for the empty conversation.
    expect(screen.queryByLabelText('Starter questions')).toBeNull()
  })

  it('on a post it asks that post by default and can widen to all posts', async () => {
    const user = userEvent.setup()
    chatWithItem.mockResolvedValue(reply('About the post.'))
    const onScope = vi.fn()
    const { rerender } = render(panel({ item: post, scope: 'post', onScope }))
    expect(screen.getByText(/About: A new open model/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'This post' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Explain this in simple terms' }))
    expect(chatWithItem).toHaveBeenCalledWith('p1', [
      { role: 'user', content: 'Explain this in simple terms' },
    ])

    await user.click(screen.getByRole('button', { name: 'All posts' }))
    expect(onScope).toHaveBeenCalledWith('all')
    studyChat.mockResolvedValue(reply('Across everything.'))
    rerender(panel({ item: post, scope: 'all', onScope }))
    expect(screen.queryByText(/About: A new open model/)).toBeNull()
    await user.type(screen.getByLabelText('Ask the study assistant'), 'And in general?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(studyChat).toHaveBeenCalledWith([{ role: 'user', content: 'And in general?' }])
  })

  it('keeps each conversation when switching scope back and forth', async () => {
    const user = userEvent.setup()
    chatWithItem.mockResolvedValue(reply('Post answer.'))
    const { rerender } = render(panel({ item: post, scope: 'post' }))
    await user.click(screen.getByRole('button', { name: 'Explain this in simple terms' }))
    expect(await screen.findByText('Post answer.')).toBeInTheDocument()
    rerender(panel({ item: post, scope: 'all' }))
    expect(screen.queryByText('Post answer.')).toBeNull()
    rerender(panel({ item: post, scope: 'post' }))
    expect(screen.getByText('Post answer.')).toBeInTheDocument()
  })

  it('asks an incoming question once and tells the page it was handled', async () => {
    studyChat.mockResolvedValue(reply('Answer.'))
    const handled = vi.fn()
    const { rerender } = render(panel({ autoAsk: { id: 1, text: 'What is RAG?' }, onAutoAskHandled: handled }))
    expect(await screen.findByText('Answer.')).toBeInTheDocument()
    expect(studyChat).toHaveBeenCalledTimes(1)
    expect(handled).toHaveBeenCalled()
    rerender(panel({ autoAsk: { id: 1, text: 'What is RAG?' }, onAutoAskHandled: handled }))
    expect(studyChat).toHaveBeenCalledTimes(1)
  })

  it('focuses the question box when asked to', () => {
    const { rerender } = render(panel({ focusTick: 0 }))
    expect(screen.getByLabelText('Ask the study assistant')).not.toHaveFocus()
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
})
