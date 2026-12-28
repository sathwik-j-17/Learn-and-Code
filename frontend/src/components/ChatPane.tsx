import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ApiError,
  createChatThread,
  getChatThread,
  listChatThreads,
  sendChatMessage,
} from '../api/client'
import type { ChatSource, ChatTurn, ChatTurnView } from '../types/discovery'

interface Props {
  /** The opened post. Without it the pane is the library-wide chat. */
  itemId?: string
  /** Thread to open. Without it an item pane finds that item's thread, and a library pane
   * starts a new empty chat until the first question. */
  threadId?: string | null
  /** Mode used when the first question creates this item's thread. */
  itemMode?: 'post' | 'paper'
  /** Called when a send creates or resolves the thread, so the panel can refresh history. */
  onThreadReady?: (threadId: string) => void
  /** Suggested first questions, shown only while the conversation is empty. */
  starters?: string[]
  /** Ask this question once as soon as it arrives (the id makes a repeat of the same text count). */
  autoAsk?: { id: number; text: string } | null
  /** Called once the autoAsk question has been sent, so the caller can clear it. */
  onAutoAskHandled?: () => void
  /** Override the heading; null hides it (the panel draws its own). */
  heading?: string | null
}

const LABELS: Array<[string, string]> = [
  ['Beyond the article:', 'Beyond the article'],
  ['General knowledge:', 'General knowledge'],
]

function viewsFrom(turns: ChatTurn[]): ChatTurnView[] {
  return turns.map((turn) => ({
    seq: turn.seq,
    question: turn.question,
    answer: turn.answer,
    sources: turn.sources,
    followUps: turn.follow_ups,
    scope: turn.scope,
  }))
}

/**
 * Ask this post, or the whole library. History is loaded from the server thread.
 * The box starts empty with a short placeholder; the panel may pass starter questions
 * for the first visit. After each answer the server returns 2-3 follow-up questions.
 */
export function ChatPane({
  itemId,
  threadId = null,
  itemMode = 'post',
  onThreadReady,
  starters,
  autoAsk,
  onAutoAskHandled,
  heading,
}: Props) {
  const library = itemId === undefined
  const [activeThreadId, setActiveThreadId] = useState<string | null>(threadId)
  const [turns, setTurns] = useState<ChatTurnView[]>([])
  const [followUps, setFollowUps] = useState<string[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [hasMore, setHasMore] = useState(false)
  const [nextBefore, setNextBefore] = useState<number | null>(null)
  const [loadingEarlier, setLoadingEarlier] = useState(false)
  const endRef = useRef<HTMLDivElement>(null)
  const handledAsk = useRef<number | null>(null)
  const loadedId = useRef<string | null>(null)
  const retry = useRef<{ threadId: string; question: string; clientId: string } | null>(null)

  useEffect(() => {
    let cancelled = false
    async function load() {
      if (threadId && loadedId.current === threadId) {
        setLoading(false)
        return
      }
      setLoading(true)
      setError(null)
      setTurns([])
      setFollowUps([])
      setHasMore(false)
      setNextBefore(null)
      try {
        let id = threadId
        if (!id && !library && itemId) {
          const listed = await listChatThreads({ item_id: itemId, limit: 1 })
          id = listed.threads[0]?.id ?? null
        }
        if (!id) {
          if (!cancelled) {
            loadedId.current = null
            setActiveThreadId(null)
            setLoading(false)
          }
          return
        }
        const detail = await getChatThread(id)
        if (cancelled) return
        loadedId.current = detail.id
        setActiveThreadId(detail.id)
        setTurns(viewsFrom(detail.turns ?? []))
        setHasMore(Boolean(detail.has_more))
        setNextBefore(detail.next_before ?? null)
        const last = [...(detail.turns ?? [])].reverse().find((turn) => turn.answer)
        setFollowUps(last?.follow_ups ?? [])
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Could not load this chat')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void load()
    return () => {
      cancelled = true
    }
  }, [itemId, library, threadId])

  const lastTurn = turns[turns.length - 1]
  useEffect(() => {
    if (lastTurn) endRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
  }, [lastTurn, sending])

  async function loadEarlier() {
    if (!activeThreadId || !nextBefore || loadingEarlier) return
    setLoadingEarlier(true)
    try {
      const detail = await getChatThread(activeThreadId, { before: nextBefore })
      setTurns((current) => [...viewsFrom(detail.turns ?? []), ...current])
      setHasMore(Boolean(detail.has_more))
      setNextBefore(detail.next_before ?? null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load earlier turns')
    } finally {
      setLoadingEarlier(false)
    }
  }

  async function send(text: string) {
    const question = text.trim()
    if (!question || sending || loading) return
    const previous = turns
    const next: ChatTurnView[] = [...turns, { question }]
    setTurns(next)
    setFollowUps([])
    setDraft('')
    setSending(true)
    setError(null)
    try {
      let id = activeThreadId
      if (!id) {
        const created = library
          ? await createChatThread({ mode: 'library' })
          : await createChatThread({ mode: itemMode, item_id: itemId })
        id = created.id
        loadedId.current = id
        setActiveThreadId(id)
      }
      const pending = retry.current
      const clientId =
        pending && pending.threadId === id && pending.question === question
          ? pending.clientId
          : globalThis.crypto?.randomUUID?.() ?? `c${Date.now()}-${Math.random().toString(16).slice(2)}`
      retry.current = { threadId: id, question, clientId }
      const res = await sendChatMessage(id, question, clientId)
      retry.current = null
      if (res.thread_id) {
        loadedId.current = res.thread_id
        setActiveThreadId(res.thread_id)
        onThreadReady?.(res.thread_id)
      } else {
        onThreadReady?.(id)
      }
      setTurns([
        ...next.slice(0, -1),
        { question, answer: res.reply.content, sources: res.sources ?? [], followUps: res.follow_ups },
      ])
      setFollowUps(res.follow_ups ?? [])
    } catch (err) {
      if (err instanceof ApiError && (err.status === 429 || err.status === 503 || err.status === 409)) {
        setError(err.message || 'You are asking quickly. Wait a moment and try again.')
      } else {
        setError(err instanceof Error ? err.message : 'Chat failed')
      }
      setTurns(previous)
      setDraft(question)
    } finally {
      setSending(false)
    }
  }

  const sendRef = useRef(send)
  useEffect(() => {
    sendRef.current = send
  })
  useEffect(() => {
    if (!autoAsk || handledAsk.current === autoAsk.id || loading) return
    handledAsk.current = autoAsk.id
    void sendRef.current(autoAsk.text)
    onAutoAskHandled?.()
  }, [autoAsk, loading, onAutoAskHandled])

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  async function copyAnswer(text: string) {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      setError('Could not copy that answer')
    }
  }

  const title = heading === undefined ? (library ? 'Study assistant' : 'Ask about this post') : heading
  const showStarters = !loading && turns.length === 0 && !sending && starters && starters.length > 0

  return (
    <section
      className={library ? 'chat chat--library' : 'chat'}
      aria-label="Questions and answers"
    >
      {title ? <h3>{title}</h3> : null}
      <div className="chat__scroll">
        {loading ? (
          <p className="muted chat__intro" role="status">
            Loading conversation…
          </p>
        ) : null}
        {!loading && library && turns.length === 0 ? (
          <p className="muted chat__intro">
            Ask about AI, machine learning, data, vector databases or programming. Answers cite
            posts from the radar when they help, and say when they use general knowledge.
          </p>
        ) : null}
        {!loading && !library && turns.length === 0 ? (
          <p className="muted chat__intro">
            Questions about this post come first. You can also ask other AI, data or programming
            questions; those answers are labelled as general knowledge.
          </p>
        ) : null}
        {showStarters ? (
          <div className="chat__followups chat__starters" aria-label="Starter questions">
            {starters.map((q) => (
              <button key={q} type="button" className="chat__chip" onClick={() => void send(q)}>
                {q}
              </button>
            ))}
          </div>
        ) : null}
        {hasMore ? (
          <button
            type="button"
            className="chat__earlier"
            onClick={() => void loadEarlier()}
            disabled={loadingEarlier}
          >
            {loadingEarlier ? 'Loading…' : 'Load earlier'}
          </button>
        ) : null}
        {turns.length > 0 ? (
          <ol className="chat__log">
            {turns.map((turn, i) => (
              <li key={turn.seq ?? `new-${i}`} className="chat__turn">
                <div className="chat__msg chat__msg--user">{turn.question}</div>
                {turn.answer ? (
                  <div className="chat__msg chat__msg--assistant">
                    <AnswerText text={turn.answer} />
                    <div className="chat__turn-actions">
                      <button type="button" className="chat__copy" onClick={() => void copyAnswer(turn.answer!)}>
                        Copy
                      </button>
                    </div>
                    {turn.sources && turn.sources.length > 0 ? <Sources sources={turn.sources} /> : null}
                  </div>
                ) : null}
              </li>
            ))}
          </ol>
        ) : null}
        {sending ? (
          <p className="chat__thinking muted" role="status">
            Thinking…
          </p>
        ) : null}
        {error ? <p className="error">{error}</p> : null}
        {followUps.length > 0 && !sending ? (
          <div className="chat__followups" aria-label="Suggested follow-up questions">
            {followUps.map((q) => (
              <button key={q} type="button" className="chat__chip" onClick={() => void send(q)}>
                {q}
              </button>
            ))}
          </div>
        ) : null}
        <div ref={endRef} className="chat__end" />
      </div>
      <form className="chat__form" onSubmit={onSubmit}>
        <input
          aria-label={library ? 'Ask the study assistant' : 'Ask about this post'}
          placeholder={
            library ? 'Ask a question about AI, data or code…' : 'Ask anything about this post…'
          }
          value={draft}
          maxLength={2000}
          enterKeyHint="send"
          autoComplete="off"
          onChange={(e) => setDraft(e.target.value)}
          disabled={sending || loading}
        />
        <button type="submit" disabled={sending || loading || !draft.trim()}>
          Ask
        </button>
      </form>
    </section>
  )
}

/** Paragraphs; a paragraph the model marked as background gets a small label. */
export function AnswerText({ text }: { text: string }) {
  const paragraphs = text.split(/\n{2,}/).filter((p) => p.trim())
  return (
    <>
      {paragraphs.map((p, i) => {
        const trimmed = p.trimStart()
        const label = LABELS.find(([prefix]) => trimmed.startsWith(prefix))
        return label ? (
          <p key={i} className="chat__beyond">
            <span className="chat__beyond-label">{label[1]}</span>
            {trimmed.slice(label[0].length).trim()}
          </p>
        ) : (
          <p key={i}>{p.trim()}</p>
        )
      })}
    </>
  )
}

/** Radar items the answer may cite as [n]; links open the original post. */
function Sources({ sources }: { sources: ChatSource[] }) {
  return (
    <details className="chat__sources-wrap">
      <summary>Sources</summary>
      <ol className="chat__sources" aria-label="Sources">
        {sources.map((s) => (
          <li key={s.item_id}>
            <a href={s.url} target="_blank" rel="noreferrer">
              <span className="chat__source-n">[{s.n}]</span> {s.title}
            </a>
            <span className="muted"> · {s.source_name}</span>
          </li>
        ))}
      </ol>
    </details>
  )
}
