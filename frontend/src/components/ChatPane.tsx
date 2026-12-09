import { useState, type FormEvent } from 'react'
import { ApiError, chatWithItem } from '../api/client'
import type { ChatMessage } from '../types/discovery'

interface Props {
  itemId: string
}

const MAX_TURNS = 20
const SUGGESTIONS = ['What is new here?', 'Who is this useful for?', 'What are the limitations?']

/** "Chat with this post": answers come only from the post's own text. */
export function ChatPane({ itemId }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function send(text: string) {
    const question = text.trim()
    if (!question || sending) return
    const next = [...messages, { role: 'user' as const, content: question }].slice(-MAX_TURNS)
    setMessages(next)
    setDraft('')
    setSending(true)
    setError(null)
    try {
      const res = await chatWithItem(itemId, next)
      setMessages([...next, res.reply])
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
    <section className="chat" aria-label="Chat with this post">
      <h3>Chat with this post</h3>
      {messages.length === 0 ? (
        <div className="chat__suggestions">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              className="chat__chip"
              onClick={() => void send(s)}
              disabled={sending}
            >
              {s}
            </button>
          ))}
        </div>
      ) : (
        <ol className="chat__log">
          {messages.map((m, i) => (
            <li key={i} className={`chat__msg chat__msg--${m.role}`}>
              {m.content}
            </li>
          ))}
        </ol>
      )}
      {sending ? (
        <p className="muted" role="status">
          Thinking…
        </p>
      ) : null}
      {error ? <p className="error">{error}</p> : null}
      <form className="chat__form" onSubmit={onSubmit}>
        <input
          aria-label="Ask about this post"
          placeholder="Ask about this post…"
          value={draft}
          maxLength={2000}
          onChange={(e) => setDraft(e.target.value)}
          disabled={sending}
        />
        <button type="submit" disabled={sending || !draft.trim()}>
          Ask
        </button>
      </form>
      <p className="chat__note">Answers use only this post&apos;s text.</p>
    </section>
  )
}
