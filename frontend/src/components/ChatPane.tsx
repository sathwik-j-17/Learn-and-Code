import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, chatWithItem } from '../api/client'
import type { ChatMessage } from '../types/discovery'

interface Props {
  itemId: string
}

const MAX_TURNS = 20
const BEYOND = 'Beyond the article:'

/**
 * Ask this post. No canned questions up front: an empty box with a short placeholder.
 * After each answer the server returns 2-3 follow-up questions written for this post and
 * conversation (generated with the answer, so no extra LLM call); tapping one asks it.
 */
export function ChatPane({ itemId }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [followUps, setFollowUps] = useState<string[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (messages.length > 0) endRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' })
  }, [messages, sending])

  async function send(text: string) {
    const question = text.trim()
    if (!question || sending) return
    const next = [...messages, { role: 'user' as const, content: question }].slice(-MAX_TURNS)
    setMessages(next)
    setFollowUps([])
    setDraft('')
    setSending(true)
    setError(null)
    try {
      const res = await chatWithItem(itemId, next)
      setMessages([...next, res.reply])
      setFollowUps(res.follow_ups ?? [])
    } catch (err) {
      if (err instanceof ApiError && err.status === 429) {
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

  function onSubmit(event: FormEvent) {
    event.preventDefault()
    void send(draft)
  }

  return (
    <section className="chat" aria-label="Questions and answers">
      <h3>Ask about this post</h3>
      {messages.length > 0 ? (
        <ol className="chat__log">
          {messages.map((m, i) => (
            <li key={i} className={`chat__msg chat__msg--${m.role}`}>
              {m.role === 'assistant' ? <AnswerText text={m.content} /> : m.content}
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
      <form className="chat__form" onSubmit={onSubmit}>
        <input
          aria-label="Ask about this post"
          placeholder="Ask anything about this post…"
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
      {paragraphs.map((p, i) =>
        p.trimStart().startsWith(BEYOND) ? (
          <p key={i} className="chat__beyond">
            <span className="chat__beyond-label">Beyond the article</span>
            {p.trimStart().slice(BEYOND.length).trim()}
          </p>
        ) : (
          <p key={i}>{p.trim()}</p>
        ),
      )}
    </>
  )
}
