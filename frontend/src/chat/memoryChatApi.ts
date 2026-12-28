import type {
  ChatResponse,
  ChatThread,
  ChatThreadDetail,
  ChatThreadMode,
  ChatTurn,
} from '../types/discovery'

interface StoredThread extends ChatThread {
  turns: ChatTurn[]
}

const threads = new Map<string, StoredThread>()
let seq = 0
let replyFor: (content: string, thread: StoredThread) => ChatResponse = (content) => ({
  item_id: null,
  reply: { role: 'assistant', content: `Answer to ${content}` },
  model: 'mock',
  context_chunks: 0,
  sources: [],
  follow_ups: [],
})

function now(): string {
  return new Date(Date.now() + seq).toISOString()
}

function summary(thread: StoredThread): ChatThread {
  return {
    id: thread.id,
    mode: thread.mode,
    item_id: thread.item_id,
    item_title: thread.item_title ?? '',
    title: thread.title,
    pinned: thread.pinned ?? false,
    created_at: thread.created_at,
    updated_at: thread.updated_at,
    message_count: thread.message_count,
    last_seq: thread.last_seq ?? thread.turns.length,
  }
}

export function resetMemoryChatApi(): void {
  threads.clear()
  seq = 0
}

export function setMemoryChatReply(
  next: (content: string, thread: StoredThread) => ChatResponse,
): void {
  replyFor = next
}

export async function memoryListChatThreads(opts?: {
  mode?: ChatThreadMode
  item_id?: string
  q?: string
  cursor?: string
  limit?: number
}): Promise<{ threads: ChatThread[]; next_cursor?: string | null }> {
  const needle = opts?.q?.trim().toLowerCase() ?? ''
  let rows = [...threads.values()].filter((thread) => thread.turns.length > 0 || Boolean(opts?.item_id))
  if (opts?.mode) rows = rows.filter((thread) => thread.mode === opts.mode)
  if (opts?.item_id) rows = rows.filter((thread) => thread.item_id === opts.item_id)
  if (needle) {
    rows = rows.filter((thread) => {
      const hay = `${thread.title} ${thread.item_title ?? ''} ${thread.turns
        .map((turn) => `${turn.question} ${turn.answer}`)
        .join(' ')}`.toLowerCase()
      return hay.includes(needle)
    })
  }
  rows.sort((a, b) => {
    const pin = Number(Boolean(b.pinned)) - Number(Boolean(a.pinned))
    if (pin) return pin
    return b.updated_at.localeCompare(a.updated_at)
  })
  const limit = opts?.limit ?? 30
  if (opts?.cursor) {
    const at = rows.findIndex((thread) => thread.id === opts.cursor)
    rows = at >= 0 ? rows.slice(at + 1) : rows
  }
  const page = rows.slice(0, limit)
  return {
    threads: page.map(summary),
    next_cursor: rows.length > limit ? page[page.length - 1]?.id ?? null : null,
  }
}

export async function memoryCreateChatThread(body: {
  mode: ChatThreadMode
  item_id?: string
}): Promise<ChatThread> {
  if ((body.mode === 'post' || body.mode === 'paper') && body.item_id) {
    const existing = [...threads.values()].find(
      (thread) => (thread.mode === 'post' || thread.mode === 'paper') && thread.item_id === body.item_id,
    )
    if (existing) return summary(existing)
  }
  seq += 1
  const stamp = now()
  const thread: StoredThread = {
    id: `t${seq}`,
    mode: body.mode,
    item_id: body.item_id ?? null,
    item_title: '',
    title: '',
    pinned: false,
    created_at: stamp,
    updated_at: stamp,
    message_count: 0,
    last_seq: 0,
    turns: [],
  }
  threads.set(thread.id, thread)
  return summary(thread)
}

export async function memoryGetChatThread(
  id: string,
  opts?: { before?: number; limit?: number },
): Promise<ChatThreadDetail> {
  const thread = threads.get(id)
  if (!thread) throw new Error('Thread not found')
  const limit = opts?.limit ?? 30
  let turns = thread.turns
  if (opts?.before) turns = turns.filter((turn) => turn.seq < opts.before!)
  const page = turns.slice(-limit)
  const hasMore = page.length > 0 && page[0].seq > 1
  return {
    ...summary(thread),
    turns: page.map((turn) => ({ ...turn })),
    has_more: hasMore,
    next_before: hasMore ? page[0].seq : null,
  }
}

export async function memorySendChatMessage(
  threadId: string,
  content: string,
): Promise<ChatResponse> {
  const thread = threads.get(threadId)
  if (!thread) throw new Error('Thread not found')
  const reply = replyFor(content, thread)
  const nextSeq = thread.turns.length + 1
  thread.turns.push({
    seq: nextSeq,
    question: content,
    answer: reply.reply.content,
    sources: reply.sources,
    follow_ups: reply.follow_ups,
    scope: reply.scope,
    model: reply.model,
  })
  thread.message_count = thread.turns.length * 2
  thread.last_seq = nextSeq
  if (!thread.title) thread.title = content
  seq += 1
  thread.updated_at = now()
  return { ...reply, thread_id: threadId, item_id: thread.item_id }
}

export async function memoryPatchChatThread(
  id: string,
  body: { title?: string; pinned?: boolean },
): Promise<ChatThread> {
  const thread = threads.get(id)
  if (!thread) throw new Error('Thread not found')
  if (body.title !== undefined) thread.title = body.title
  if (body.pinned !== undefined) thread.pinned = body.pinned
  return summary(thread)
}

export async function memoryDeleteChatThread(id: string): Promise<{ ok: boolean }> {
  threads.delete(id)
  return { ok: true }
}

export async function memoryClearChatThreads(): Promise<{ ok: boolean }> {
  threads.clear()
  return { ok: true }
}
