import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, chatWithItem, studyChat } from '../../api/client'
import { loadChat, saveChat, type Turn } from '../../chat/chatStore'
import { safeHref } from '../../safeUrl'

interface Props {
  /** The opened post. Without it the pane is the library-wide chat. */
  itemId?: string
  /** Keep this conversation for the browser tab under this key (see chatStore). */
  storageKey?: string
  /** Suggested first questions, shown only while the conversation is empty. */
  starters?: string[]
  /** Ask this question once as soon as it arrives (the id makes a repeat of the same text count). */
  autoAsk?: { id: number; text: string } | null
  /** Called once the autoAsk question has been sent, so the caller can clear it. */
  onAutoAskHandled?: () => void
  /** Override the heading; null hides it (the panel draws its own). */
  heading?: string | null
}

const MAX_TURNS = 20
const LABELS: Array<[string, string]> = [
  ['Beyond the article:', 'Beyond the article'],
  ['General knowledge:', 'General knowledge'],
]

/**
 * Ask this post, or the whole library. The box starts empty with a short placeholder;
 * the panel may pass starter questions for the first visit. After each answer the server
 * returns 2-3 follow-up questions written for this conversation (generated with the answer,
 * so no extra LLM call); tapping one asks it.
 */
export function ChatPane({
  itemId,
  storageKey,
  starters,
  autoAsk,
  onAutoAskHandled,
  heading,
}: Props) {
  const library = itemId === undefined
  const initial = storageKey ? loadChat(storageKey) : { messages: [], followUps: [] }
  const [messages, setMessages] = useState<Turn[]>(initial.messages)
  const [followUps, setFollowUps] = useState<string[]>(initial.followUps)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)
  const handledAsk = useRef<number | null>(null)

  useEffect(() => {
    if (storageKey) saveChat(storageKey, { messages, followUps })
  }, [storageKey, messages, followUps])

  useEffect(() => {
    if (messages.length > 0) endRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
  }, [messages, sending])

  async function send(text: string) {
    const question = text.trim()
    if (!question || sending) return
    const next: Turn[] = [...messages, { role: 'user' as const, content: question }].slice(
      -MAX_TURNS,
    )
    const payload = next.map(({ role, content }) => ({ role, content }))
    setMessages(next)
    setFollowUps([])
    setDraft('')
    setSending(true)
    setError(null)
    try {
      const res = library ? await studyChat(payload) : await chatWithItem(itemId, payload)
      setMessages([...next, { ...res.reply, sources: res.sources ?? [] }])
      setFollowUps(res.follow_ups ?? [])
    } catch (err) {
      if (err instanceof ApiError && (err.status === 429 || err.status === 503)) {
        setError(err.message || 'You are asking quickly. Wait a moment and try again.')
      } else {
        setError(err instanceof Error ? err.message : 'Chat failed')
      }
      setMessages(messages)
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
    if (!autoAsk || handledAsk.current === autoAsk.id) return
    handledAsk.current = autoAsk.id
    void sendRef.current(autoAsk.text)
    onAutoAskHandled?.()
  }, [autoAsk, onAutoAskHandled])

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  const title = heading === undefined ? (library ? 'Study assistant' : 'Ask about this post') : heading
  const showStarters = messages.length === 0 && !sending && starters && starters.length > 0

  return (
    <section
      className={library ? 'chat chat--library' : 'chat'}
      aria-label="Questions and answers"
    >
      {title ? <h3>{title}</h3> : null}
      <div className="chat__scroll">
        {library && messages.length === 0 ? (
          <p className="muted chat__intro">
            Ask about AI, machine learning, data, vector databases or programming. Answers cite
            posts from the radar when they help, and say when they use general knowledge.
          </p>
        ) : null}
        {!library && messages.length === 0 ? (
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
        {messages.length > 0 ? (
          <ol className="chat__log">
            {messages.map((m, i) => (
              <li key={i} className={`chat__msg chat__msg--${m.role}`}>
                {m.role === 'assistant' ? (
                  <>
                    <AnswerText text={m.content} />
                    {m.sources && m.sources.length > 0 ? <Sources sources={m.sources} /> : null}
                  </>
                ) : (
                  m.content
                )}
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
          disabled={sending}
        />
        <button type="submit" disabled={sending || !draft.trim()}>
          Ask
        </button>
      </form>
    </section>
  )
}

/** Paragraphs; a paragraph the model marked as background gets a small label. */
function AnswerText({ text }: { text: string }) {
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
function Sources({ sources }: { sources: NonNullable<Turn['sources']> }) {
  return (
    <ol className="chat__sources" aria-label="Sources">
      {sources.map((s) => (
        <li key={s.item_id}>
          {safeHref(s.url) ? (
            <a href={safeHref(s.url)} target="_blank" rel="noreferrer">
              <span className="chat__source-n">[{s.n}]</span> {s.title}
            </a>
          ) : (
            <span>
              <span className="chat__source-n">[{s.n}]</span> {s.title}
            </span>
          )}
          <span className="muted"> · {s.source_name}</span>
        </li>
      ))}
    </ol>
  )
}
