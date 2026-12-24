import { useEffect, useRef } from 'react'
import { libraryStarters, postStarters } from '../../chat/starters'
import type { FeedItem } from '../../types/discovery'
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
}: Props) {
  const root = useRef<HTMLElement>(null)
  const postScope = item !== null && scope === 'post'

  useEffect(() => {
    if (focusTick > 0) root.current?.querySelector<HTMLInputElement>('.chat__form input')?.focus()
  }, [focusTick])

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
          <span className="ask__scope-label">Across all posts</span>
        )}
        {onHide ? (
          <button type="button" className="ask__hide" onClick={onHide}>
            Hide
          </button>
        ) : null}
      </div>
      {postScope ? <p className="ask__context muted">About: {item.title}</p> : null}
      <ChatPane
        key={postScope ? item.id : 'library'}
        itemId={postScope ? item.id : undefined}
        storageKey={postScope ? `post:${item.id}` : 'library'}
        starters={postScope ? postStarters() : libraryStarters(items)}
        autoAsk={autoAsk}
        onAutoAskHandled={onAutoAskHandled}
        heading={null}
      />
    </section>
  )
}
