import type { MouseEvent } from 'react'
import type { FeedItem } from '../types/discovery'

export interface ItemActionHandlers {
  onBookmark: (item: FeedItem) => void
  onFeedback: (item: FeedItem, value: 1 | -1) => void
  /** True while this item's request is still running. */
  isPending: (key: string) => boolean
}

interface Props {
  item: FeedItem
  actions: ItemActionHandlers
  /** Show a text label next to the save icon (detail pane). */
  labelled?: boolean
}

export function BookmarkIcon({ filled = false }: { filled?: boolean }) {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false">
      <path
        d="M6.5 3.75h11a1 1 0 0 1 1 1v15.5L12 16l-6.5 4.25V4.75a1 1 0 0 1 1-1Z"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  )
}

function ThumbIcon({ filled, down = false }: { filled: boolean; down?: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      aria-hidden="true"
      focusable="false"
      style={down ? { transform: 'rotate(180deg)' } : undefined}
    >
      <path
        d="M7.5 10.5 11 3.6c.5-1 2.2-.9 2.6.3.2.6.1 1.3-.1 2l-.9 3.1h5.6c1.3 0 2.2 1.2 1.9 2.4l-1.6 6.8c-.2 1-1.1 1.8-2.2 1.8H7.5v-9.5Z"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
      <path
        d="M3.5 10.5h4V20h-4z"
        fill={filled ? 'currentColor' : 'none'}
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  )
}

/** The reader's private controls for one item, shared by the card and the detail pane. */
export function ItemActions({ item, actions, labelled = false }: Props) {
  const saved = item.bookmarked ?? false
  const vote = item.feedback ?? 0
  const saving = actions.isPending(`bookmark:${item.id}`)
  const voting = actions.isPending(`feedback:${item.id}`)

  const press = (pending: boolean, action: () => void) => (event: MouseEvent) => {
    event.stopPropagation()
    if (!pending) action()
  }

  return (
    <div
      className={`item-actions ${labelled ? 'item-actions--labelled' : ''}`}
      role="group"
      aria-label="Your actions for this post"
      onClick={(event) => event.stopPropagation()}
    >
      <button
        type="button"
        className="item-actions__btn"
        aria-label="Thumbs up"
        aria-pressed={vote === 1}
        aria-disabled={voting || undefined}
        title={vote === 1 ? 'Clear thumbs up' : 'Useful. Only you see this'}
        onClick={press(voting, () => actions.onFeedback(item, 1))}
      >
        <ThumbIcon filled={vote === 1} />
      </button>
      <button
        type="button"
        className="item-actions__btn item-actions__btn--down"
        aria-label="Thumbs down"
        aria-pressed={vote === -1}
        aria-disabled={voting || undefined}
        title={vote === -1 ? 'Clear thumbs down' : 'Not for me. Only you see this'}
        onClick={press(voting, () => actions.onFeedback(item, -1))}
      >
        <ThumbIcon filled={vote === -1} down />
      </button>
      <span className="item-actions__divider" aria-hidden="true" />
      <button
        type="button"
        className="item-actions__btn"
        aria-label="Save"
        aria-pressed={saved}
        aria-disabled={saving || undefined}
        title={saved ? 'Remove from Saved' : 'Save for later'}
        onClick={press(saving, () => actions.onBookmark(item))}
      >
        <BookmarkIcon filled={saved} />
        {labelled ? <span aria-hidden="true">{saved ? 'Saved' : 'Save'}</span> : null}
      </button>
    </div>
  )
}
