import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  memoryCreateChatThread,
  memoryDeleteChatThread,
  memoryGetChatThread,
  memoryListChatThreads,
  memorySendChatMessage,
  resetMemoryChatApi,
  setMemoryChatReply,
} from '../chat/memoryChatApi'
import type { Discovery, FeedItem } from '../types/discovery'

const fetchFeed = vi.fn()
const runPipeline = vi.fn()
const summarizeItem = vi.fn()
const sendChatMessage = vi.fn((threadId: string, content: string) =>
  memorySendChatMessage(threadId, content),
)
const logout = vi.hoisted(() => vi.fn().mockResolvedValue(undefined))

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  fetchFeed: (...a: unknown[]) => fetchFeed(...a),
  runPipeline: (...a: unknown[]) => runPipeline(...a),
  summarizeItem: (...a: unknown[]) => summarizeItem(...a),
  listChatThreads: (opts?: { mode?: 'library' | 'post'; item_id?: string; q?: string; limit?: number }) =>
    memoryListChatThreads(opts),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) =>
    memoryCreateChatThread(body),
  getChatThread: (id: string) => memoryGetChatThread(id),
  sendChatMessage: (threadId: string, content: string) => sendChatMessage(threadId, content),
  deleteChatThread: (id: string) => memoryDeleteChatThread(id),
  searchLocal: vi.fn(),
  searchWeb: vi.fn(),
  fetchWebQuota: vi.fn().mockResolvedValue({ quotas: [] }),
  fetchRelatedPapers: vi.fn().mockResolvedValue({ status: 'off', papers: [] }),
}))

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 'u1',
      email: 'ada@example.com',
      display_name: 'Ada',
      role: 'user',
    },
    loading: false,
    bootError: null,
    login: vi.fn(),
    register: vi.fn(),
    logout,
    retryBoot: vi.fn(),
  }),
}))

const { HomePage } = await import('./HomePage')

const item = (id: string, title: string, kind: FeedItem['kind'] = 'paper'): FeedItem => ({
  id,
  title,
  snippet: 'Snippet for ' + title,
  url: 'https://e.com/' + id,
  source_name: 'HF Daily Papers',
  source_type: 'hf_daily_papers',
  section: 'news',
  kind,
  published_at: null,
  collected_at: new Date().toISOString(),
  metrics: {},
  tags: [],
  extra: {},
  rank_score: 1,
  summary_status: 'none',
  tldr: '',
  read_minutes: 1,
  card_tags: [],
})

const summary = { id: 's1', summary_30s: 'A short summary of the paper.', category: 'Research', deep_dive: 'd', uncertainty_notes: '', model: 'm', kind: 'paper', key_points: ['One'], use_it_if: '', facts: {}, level: '', tags: [] } as unknown as Discovery

const chatReply = (content: string) => ({
  item_id: null,
  reply: { role: 'assistant' as const, content },
  model: 'mock',
  context_chunks: 0,
  sources: [],
})

describe('HomePage', () => {
  beforeEach(() => {
    fetchFeed.mockReset()
    runPipeline.mockReset()
    summarizeItem.mockReset()
    sendChatMessage.mockClear()
    resetMemoryChatApi()
    setMemoryChatReply((content) => chatReply(`Answer to ${content}`))
    window.localStorage.clear()
    window.history.replaceState({}, '', '/')
    fetchFeed.mockResolvedValue({ items: [item('a', 'Paper A'), item('b', 'Paper B')], count: 2, section: 'news' })
    summarizeItem.mockResolvedValue({ item_id: 'a', cached: false, summary })
  })

  afterEach(() => {
    window.history.replaceState({}, '', '/')
  })

  it('shows the assistant on landing, with no tabs and no operator buttons', async () => {
    render(<HomePage />)
    expect(await screen.findByText('Paper A')).toBeInTheDocument()
    expect(screen.getByRole('complementary', { name: 'Ask AI' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'What is new in AI today?' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Study chat' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Hub radar' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Refresh sources' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Reload feed' })).toBeNull()
  })

  it('reloads the feed for each type chip', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    expect(fetchFeed).toHaveBeenLastCalledWith('all')
    await user.click(screen.getByRole('button', { name: 'Papers' }))
    expect(fetchFeed).toHaveBeenLastCalledWith('paper')
    expect(screen.getByRole('button', { name: 'Papers' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Models' }))
    expect(fetchFeed).toHaveBeenLastCalledWith('model')
    await user.click(screen.getByRole('button', { name: 'Repos' }))
    expect(fetchFeed).toHaveBeenLastCalledWith('repo')
    await user.click(screen.getByRole('button', { name: 'News' }))
    expect(fetchFeed).toHaveBeenLastCalledWith('news')
  })

  it('a question typed in the top box and sent with Ask AI goes to the library assistant', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => chatReply('RAG retrieves first, then answers.'))
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'how does RAG work?')
    await user.click(within(screen.getByRole('search')).getByRole('button', { name: 'Ask AI' }))
    expect(await screen.findByText('RAG retrieves first, then answers.')).toBeInTheDocument()
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'how does RAG work?')
  })

  it('opening a card shows its summary with a Summary | Ask AI tab bar; the chat is about that post', async () => {
    const user = userEvent.setup()
    setMemoryChatReply(() => chatReply('It is about streaming video.'))
    render(<HomePage />)
    await user.click(await screen.findByText('Paper A'))
    expect(await screen.findByText('A short summary of the paper.')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Summary' })).toHaveAttribute('aria-selected', 'true')

    await user.click(screen.getByRole('button', { name: 'Ask AI about this post' }))
    expect(screen.getByRole('tab', { name: 'Ask AI' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/About: Paper A/)).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'What is the main takeaway?' }))
    expect(sendChatMessage).toHaveBeenCalledWith('t1', 'What is the main takeaway?')
    expect(await screen.findByText('It is about streaming video.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('tab', { name: 'Summary' })).toBeNull()
  })

  it('the card Ask AI action opens the post straight on the Ask AI tab', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    const card = screen.getByRole('button', { name: 'Paper B' })
    await user.click(within(card).getByRole('button', { name: 'Ask AI' }))
    expect(screen.getByRole('tab', { name: 'Ask AI' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText(/About: Paper B/)).toBeInTheDocument()
  })

  it('Hide collapses the panel and the labelled button brings it back', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.click(screen.getByRole('button', { name: 'Hide' }))
    expect(screen.queryByRole('complementary', { name: 'Ask AI' })).toBeNull()
    const launcher = document.querySelector('.launcher') as HTMLElement
    await user.click(within(launcher).getByRole('button', { name: 'Ask AI' }))
    expect(screen.getByRole('complementary', { name: 'Ask AI' })).toBeInTheDocument()
  })

  it('logs out from the account chip', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    expect(await screen.findByText('Ada')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Log out' }))
    expect(logout).toHaveBeenCalled()
  })

  it('shows Refresh sources only to the operator (?operator=1) and remembers it', async () => {
    window.history.replaceState({}, '', '/?operator=1')
    runPipeline.mockResolvedValue({ ok: true, total_created: 3, sources: [] })
    const user = userEvent.setup()
    render(<HomePage />)
    await user.click(await screen.findByRole('button', { name: 'Refresh sources' }))
    expect(runPipeline).toHaveBeenCalled()
    expect(await screen.findByText(/Collected 3 new item/)).toBeInTheDocument()
    expect(window.localStorage.getItem('radar.operator')).toBe('1')
  })
})
