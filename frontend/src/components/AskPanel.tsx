import { useEffect, useRef, useState } from 'react'
import { listChatThreads } from '../api/client'
import { navigateChats } from '../auth/path'
import { libraryStarters, postStarters } from '../chat/starters'
import type { ChatThread, FeedItem } from '../types/discovery'
import { ChatPane } from './ChatPane'

export type AskScope = 'post' | 'all'

interface Props {
  /** The opened post, if any. With it the panel can answer about the post or about all posts. */
  item: FeedItem | null
  scope: AskScope
  onScope: (scope: AskScope) => void
  /** Items on screen, used to build starter questions (no AI call). */
  items: FeedItem[]
  autoAsk: { id: number; text: string } | null
  onAutoAskHandled: () => void
  /** Changes whenever something asks for the question box to take focus. */
  focusTick: number
  onHide?: () => void
  /** A known thread for the opened item (Ask this paper returns one). */
  itemThreadId?: string | null
  /** Open this concept thread in the library-style pane. A new `id` reopens it. */
  conceptThread?: ConceptThread | null
}

export interface ConceptThread {
  id: number
  threadId: string
  concept: string
}

/** The one assistant. Opened on a post it is mainly about that post (other AI questions are
 * answered and labelled as general knowledge); otherwise it studies across the whole library. */
export function AskPanel({
  item,
  scope,
  onScope,
  items,
  autoAsk,
  onAutoAskHandled,
  focusTick,
  onHide,
  itemThreadId = null,
  conceptThread = null,
}: Props) {
  const root = useRef<HTMLElement>(null)
  const postScope = item !== null && scope === 'post'
  const [libraryThreadId, setLibraryThreadId] = useState<string | null>(null)
  const [libraryThreads, setLibraryThreads] = useState<ChatThread[]>([])
  const [libraryReady, setLibraryReady] = useState(false)
  const [libraryPane, setLibraryPane] = useState(0)
  const [concept, setConcept] = useState<ConceptThread | null>(null)
  const [openedConcept, setOpenedConcept] = useState<number | null>(null)

  if (conceptThread && openedConcept !== conceptThread.id) {
    setOpenedConcept(conceptThread.id)
    setConcept(conceptThread)
    setLibraryThreadId(conceptThread.threadId)
    setLibraryPane((n) => n + 1)
  }

  const onConcept = !postScope && concept !== null && concept.threadId === libraryThreadId
  // A question from the top box is a new topic, so it does not join a concept thread.
  const leaveConcept = onConcept && autoAsk !== null
  if (leaveConcept) {
    setConcept(null)
    setLibraryThreadId(null)
    setLibraryPane((n) => n + 1)
  }

  useEffect(() => {
    if (focusTick > 0) root.current?.querySelector<HTMLInputElement>('.chat__form input')?.focus()
  }, [focusTick])

  async function refreshLibrary(selectLatest: boolean) {
    const listed = await listChatThreads({ mode: 'library', limit: 5 })
    setLibraryThreads(listed.threads)
    if (selectLatest) {
      setLibraryThreadId(listed.threads[0]?.id ?? null)
    }
    setLibraryReady(true)
  }

  useEffect(() => {
    if (postScope) return
    let cancelled = false
    setLibraryReady(false)
    void listChatThreads({ mode: 'library', limit: 5 })
      .then((listed) => {
        if (cancelled) return
        setLibraryThreads(listed.threads)
        setLibraryThreadId((current) => current ?? listed.threads[0]?.id ?? null)
        setLibraryReady(true)
      })
      .catch(() => {
        if (!cancelled) setLibraryReady(true)
      })
    return () => {
      cancelled = true
    }
  }, [postScope])

  function startNewChat() {
    setLibraryThreadId(null)
    setLibraryPane((n) => n + 1)
  }

  function openThread(id: string) {
    setLibraryThreadId(id)
    setLibraryPane((n) => n + 1)
  }

  return (
    <section className="ask" aria-label="Ask AI" ref={root}>
      <div className="ask__top">
        <h2>Ask AI</h2>
        {item ? (
          <div className="ask__scope" role="group" aria-label="What to ask about">
            <button type="button" aria-pressed={scope === 'post'} onClick={() => onScope('post')}>
              This post
            </button>
            <button type="button" aria-pressed={scope === 'all'} onClick={() => onScope('all')}>
              All posts
            </button>
          </div>
        ) : (
          <span className="ask__scope-label">{onConcept ? 'Concept' : 'Across all posts'}</span>
        )}
        {onHide ? (
          <button type="button" className="ask__hide" onClick={onHide}>
            Hide
          </button>
        ) : null}
      </div>
      {postScope ? <p className="ask__context muted">About: {item.title}</p> : null}
      {onConcept ? <p className="ask__context muted">Concept: {concept.concept}</p> : null}
      {!postScope ? (
        <div className="ask__history">
          <button type="button" onClick={startNewChat}>
            New chat
          </button>
          <button type="button" className="ask__open-chats" onClick={() => navigateChats(libraryThreadId)}>
            Open in Chats
          </button>
          {libraryThreads.length > 0 ? (
            <ul className="ask__recent" aria-label="Recent library chats">
              {libraryThreads.slice(0, 5).map((thread) => (
                <li key={thread.id}>
                  <button type="button" onClick={() => openThread(thread.id)}>
                    {thread.title || 'New chat'}
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      {postScope || libraryReady ? (
        <ChatPane
          key={postScope ? item.id : `library-${libraryPane}`}
          itemId={postScope ? item.id : undefined}
          threadId={postScope ? itemThreadId : libraryThreadId}
          itemMode={postScope && item.kind === 'paper' ? 'paper' : 'post'}
          onThreadReady={(id) => {
            if (postScope) return
            setLibraryThreadId(id)
            void refreshLibrary(false)
          }}
          starters={postScope ? postStarters() : libraryStarters(items)}
          autoAsk={leaveConcept ? null : autoAsk}
          onAutoAskHandled={onAutoAskHandled}
          heading={null}
        />
      ) : (
        <p className="muted">Loading conversation…</p>
      )}
    </section>
  )
}
