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
const fetchBookmarks = vi.fn()
const saveBookmark = vi.fn()
const removeBookmark = vi.fn()
const searchLocal = vi.fn()
const setFeedback = vi.fn()
const clearFeedback = vi.fn()
const runPipeline = vi.fn()
const summarizeItem = vi.fn()
const askPaper = vi.fn()
const askConcept = vi.fn()
const fetchItem = vi.fn()
const sendChatMessage = vi.fn((threadId: string, content: string) =>
  memorySendChatMessage(threadId, content),
)
const logout = vi.hoisted(() => vi.fn().mockResolvedValue(undefined))

vi.mock('../api/client', () => ({
  ApiError: class extends Error {
    status = 0
  },
  fetchFeed: (...a: unknown[]) => fetchFeed(...a),
  fetchBookmarks: (...a: unknown[]) => fetchBookmarks(...a),
  saveBookmark: (...a: unknown[]) => saveBookmark(...a),
  removeBookmark: (...a: unknown[]) => removeBookmark(...a),
  setFeedback: (...a: unknown[]) => setFeedback(...a),
  clearFeedback: (...a: unknown[]) => clearFeedback(...a),
  runPipeline: (...a: unknown[]) => runPipeline(...a),
  summarizeItem: (...a: unknown[]) => summarizeItem(...a),
  askPaper: (...a: unknown[]) => askPaper(...a),
  askConcept: (...a: unknown[]) => askConcept(...a),
  fetchItem: (...a: unknown[]) => fetchItem(...a),
  listChatThreads: (opts?: { mode?: 'library' | 'post'; item_id?: string; q?: string; limit?: number }) =>
    memoryListChatThreads(opts),
  createChatThread: (body: { mode: 'post' | 'library'; item_id?: string }) =>
    memoryCreateChatThread(body),
  getChatThread: (id: string) => memoryGetChatThread(id),
  sendChatMessage: (threadId: string, content: string) => sendChatMessage(threadId, content),
  deleteChatThread: (id: string) => memoryDeleteChatThread(id),
  searchLocal: (...a: unknown[]) => searchLocal(...a),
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
  bookmarked: false,
  feedback: 0,
})

const card = (title: string) => within(screen.getByRole('button', { name: title }))
const detail = () => within(screen.getByRole('complementary', { name: 'Post details and Ask AI' }))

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
    fetchBookmarks.mockReset().mockResolvedValue({ items: [], count: 0 })
    saveBookmark.mockReset().mockResolvedValue({})
    removeBookmark.mockReset().mockResolvedValue({ ok: true })
    searchLocal.mockReset()
    setFeedback.mockReset().mockResolvedValue({})
    clearFeedback.mockReset().mockResolvedValue({ ok: true })
    runPipeline.mockReset()
    summarizeItem.mockReset()
    askPaper.mockReset()
    askConcept.mockReset()
    fetchItem.mockReset()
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

  it('saves from the card and keeps the detail pane in sync', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.click(card('Paper A').getByRole('button', { name: 'Save' }))
    expect(saveBookmark).toHaveBeenCalledWith('a')
    expect(screen.queryByRole('tab', { name: 'Summary' })).toBeNull()

    await user.click(screen.getByText('Paper A'))
    const inDetail = detail().getByRole('button', { name: 'Save' })
    expect(inDetail).toHaveAttribute('aria-pressed', 'true')
    await user.click(inDetail)
    expect(removeBookmark).toHaveBeenCalledWith('a')
    expect(card('Paper A').getByRole('button', { name: 'Save' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('ignores a second click while saving and reverts when saving fails', async () => {
    let fail: (err: Error) => void = () => undefined
    saveBookmark.mockReturnValue(new Promise((_, reject) => (fail = reject)))
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    const save = card('Paper A').getByRole('button', { name: 'Save' })
    await user.click(save)
    await user.click(save)
    expect(save).toHaveAttribute('aria-pressed', 'true')
    expect(saveBookmark).toHaveBeenCalledTimes(1)
    expect(removeBookmark).not.toHaveBeenCalled()
    fail(new Error('down'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not save that post')
    expect(save).toHaveAttribute('aria-pressed', 'false')
  })

  it('lists saved items under the Saved chip and removes them on unsave', async () => {
    const saved = { ...item('c', 'Saved C'), bookmarked: true }
    fetchBookmarks.mockResolvedValue({ items: [saved], count: 1 })
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.click(screen.getByRole('button', { name: 'Saved' }))
    expect(await screen.findByText('Saved C')).toBeInTheDocument()
    expect(screen.queryByText('Paper A')).toBeNull()

    removeBookmark.mockRejectedValueOnce(new Error('down'))
    await user.click(screen.getByText('Saved C'))
    await user.click(detail().getByRole('button', { name: 'Save' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not remove that from Saved')
    expect(card('Saved C').getByRole('button', { name: 'Save' })).toHaveAttribute('aria-pressed', 'true')

    await user.click(detail().getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('No saved items yet.')).toBeInTheDocument()
    expect(screen.queryByRole('tab', { name: 'Summary' })).toBeNull()

    await user.click(screen.getByRole('button', { name: 'Papers' }))
    expect(fetchFeed).toHaveBeenLastCalledWith('paper')
  })

  it('leaves search when Saved is picked', async () => {
    searchLocal.mockResolvedValue({ query: 'rag', items: [item('s', 'Search S')], count: 1, mode: 'local', cached: false, sources: [] })
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.click(screen.getByRole('button', { name: 'Saved' }))
    await screen.findByText('No saved items yet.')
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'rag{Enter}')
    await screen.findByText('Search S')
    await user.click(screen.getByRole('button', { name: 'Saved' }))
    expect(await screen.findByText('No saved items yet.')).toBeInTheDocument()
    expect(fetchBookmarks).toHaveBeenCalledTimes(2)
    expect(searchLocal).toHaveBeenCalledTimes(1)
  })

  it('sets, switches and clears thumbs without reordering the feed', async () => {
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    const up = card('Paper B').getByRole('button', { name: 'Thumbs up' })
    const down = card('Paper B').getByRole('button', { name: 'Thumbs down' })

    await user.click(up)
    expect(setFeedback).toHaveBeenLastCalledWith('b', 1)
    expect(up).toHaveAttribute('aria-pressed', 'true')

    await user.click(screen.getByText('Paper B'))
    expect(detail().getByRole('button', { name: 'Thumbs up' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(detail().getByRole('button', { name: 'Thumbs down' }))
    expect(setFeedback).toHaveBeenLastCalledWith('b', -1)
    expect(up).toHaveAttribute('aria-pressed', 'false')
    expect(down).toHaveAttribute('aria-pressed', 'true')

    await user.click(down)
    expect(clearFeedback).toHaveBeenCalledWith('b')
    expect(down).toHaveAttribute('aria-pressed', 'false')

    const titles = [...document.querySelectorAll('.card__title')].map((t) => t.textContent)
    expect(titles).toEqual(['Paper A', 'Paper B'])
    expect(fetchFeed).toHaveBeenCalledTimes(1)
  })

  it('reverts a vote the server refuses', async () => {
    setFeedback.mockRejectedValue(new Error('down'))
    const user = userEvent.setup()
    render(<HomePage />)
    await screen.findByText('Paper A')
    const up = card('Paper A').getByRole('button', { name: 'Thumbs up' })
    await user.click(up)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not save your feedback')
    expect(up).toHaveAttribute('aria-pressed', 'false')
  })

  it('Ask this paper opens a paper that was not in the feed and uses its thread', async () => {
    const user = userEvent.setup()
    const thread = await memoryCreateChatThread({ mode: 'paper', item_id: 'p9' })
    askPaper.mockResolvedValue({
      item: item('p9', 'Attention Is All You Need'),
      summary,
      thread_id: thread.id,
      created: true,
      cached: false,
    })
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.type(screen.getByLabelText('Search posts, models and papers'), '1706.03762')
    await user.click(screen.getByRole('button', { name: 'Ask this paper' }))
    await screen.findByRole('complementary', { name: 'Post details and Ask AI' })
    expect(detail().getByRole('heading', { name: 'Attention Is All You Need' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Summary' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByText('A short summary of the paper.')).toBeInTheDocument()
    expect(summarizeItem).not.toHaveBeenCalled()
    await user.click(screen.getByRole('tab', { name: 'Ask AI' }))
    await user.click(await screen.findByRole('button', { name: 'What is the main takeaway?' }))
    expect(sendChatMessage).toHaveBeenCalledWith(thread.id, 'What is the main takeaway?')
  })

  it('opens the raw paper card when only its summary failed', async () => {
    const user = userEvent.setup()
    const { ApiError } = await import('../api/client')
    const err = new ApiError(502, 'Summary generation failed.')
    err.itemId = 'p8'
    askPaper.mockRejectedValue(err)
    fetchItem.mockResolvedValue({ item: item('p8', 'Raw paper'), summary: null })
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.type(screen.getByLabelText('Search posts, models and papers'), '1706.03762')
    await user.click(screen.getByRole('button', { name: 'Ask this paper' }))
    await screen.findByRole('complementary', { name: 'Post details and Ask AI' })
    expect(detail().getByRole('heading', { name: 'Raw paper' })).toBeInTheDocument()
    expect(summarizeItem).toHaveBeenCalledWith('p8')
  })

  it('shows why a paper could not be opened', async () => {
    const user = userEvent.setup()
    askPaper.mockRejectedValue(new Error('arXiv has no paper with that id.'))
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.type(screen.getByLabelText('Search posts, models and papers'), '9999.99999')
    await user.click(screen.getByRole('button', { name: 'Ask this paper' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('arXiv has no paper with that id.')
    expect(screen.getByLabelText('Search posts, models and papers')).toHaveValue('9999.99999')
  })

  it('?post= fetches an item that is not in the feed', async () => {
    window.history.replaceState({}, '', '/?post=old')
    fetchItem.mockResolvedValue({ item: item('old', 'Older paper'), summary: null })
    render(<HomePage />)
    expect(await screen.findByText(/About: Older paper/)).toBeInTheDocument()
    expect(fetchItem).toHaveBeenCalledWith('old')
  })

  it('Ask this concept shows related items and continues on its thread', async () => {
    const user = userEvent.setup()
    const thread = await memoryCreateChatThread({ mode: 'concept' })
    await memorySendChatMessage(thread.id, 'MCP')
    const related = item('m1', 'MCP servers explained')
    askConcept.mockResolvedValue({
      concept: 'MCP',
      definition: 'MCP connects models to tools [1].',
      sources: [{ n: 1, item_id: 'm1', title: related.title, url: related.url, source_name: related.source_name }],
      related: [related],
      thread_id: thread.id,
      scope: 'in',
    })
    render(<HomePage />)
    await screen.findByText('Paper A')
    await user.type(screen.getByLabelText('Search posts, models and papers'), 'MCP')
    await user.click(screen.getByRole('button', { name: 'Ask this concept' }))
    const panel = within(await screen.findByRole('region', { name: 'Concept: MCP' }))
    expect(panel.getByText('MCP connects models to tools [1].')).toBeInTheDocument()
    expect(panel.getByRole('button', { name: '[1] MCP servers explained' })).toBeInTheDocument()

    await user.click(within(panel.getByRole('list', { name: 'Related items' })).getByRole('button'))
    expect(detail().getByRole('heading', { name: 'MCP servers explained' })).toBeInTheDocument()

    await user.click(panel.getByRole('button', { name: 'Continue in chat' }))
    expect(await screen.findByText('Concept: MCP')).toBeInTheDocument()
    expect(await screen.findByText('Answer to MCP')).toBeInTheDocument()
    await user.type(screen.getByLabelText('Ask the study assistant'), 'Is it secure?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))
    expect(sendChatMessage).toHaveBeenCalledWith(thread.id, 'Is it secure?')

    await user.click(panel.getByRole('button', { name: 'Close concept' }))
    expect(screen.queryByRole('region', { name: 'Concept: MCP' })).toBeNull()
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
