import { useState } from 'react'
import type { ChatThread } from '../types/discovery'
import { groupThreads, relativeTime } from '../chat/relativeTime'

interface Props {
  threads: ChatThread[]
  activeId: string | null
  query: string
  onQuery: (value: string) => void
  onNew: () => void
  onOpen: (id: string) => void
  onRename: (id: string, title: string) => Promise<void>
  onPin: (id: string, pinned: boolean) => Promise<void>
  onDelete: (id: string) => Promise<void>
  onClearAll?: () => Promise<void>
}

export function ThreadList({
  threads,
  activeId,
  query,
  onQuery,
  onNew,
  onOpen,
  onRename,
  onPin,
  onDelete,
  onClearAll,
}: Props) {
  const [menuId, setMenuId] = useState<string | null>(null)
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null)
  const groups = groupThreads(threads)

  return (
    <aside className="chats__sidebar" aria-label="Chat threads">
      <div className="chats__sidebar-top">
        <button type="button" onClick={onNew}>
          New chat
        </button>
        {onClearAll && threads.length > 0 ? (
          <button
            type="button"
            className="secondary"
            onClick={() => {
              if (window.confirm('Delete all chats?')) void onClearAll()
            }}
          >
            Clear all
          </button>
        ) : null}
      </div>
      <label className="chats__search">
        <span className="visually-hidden">Search chats</span>
        <input
          type="search"
          placeholder="Search chats"
          value={query}
          onChange={(event) => onQuery(event.target.value)}
        />
      </label>
      {threads.length === 0 ? (
        <p className="muted chats__empty">No saved chats yet.</p>
      ) : (
        groups.map((group) => (
          <section key={group.label} className="chats__group">
            <h3>{group.label}</h3>
            <ul>
              {group.threads.map((thread) => (
                <li key={thread.id} className={thread.id === activeId ? 'is-active' : undefined}>
                  {renaming?.id === thread.id ? (
                    <form
                      className="chats__rename"
                      onSubmit={(event) => {
                        event.preventDefault()
                        void onRename(thread.id, renaming.title).then(() => setRenaming(null))
                      }}
                    >
                      <input
                        aria-label="Chat title"
                        maxLength={80}
                        value={renaming.title}
                        onChange={(event) => setRenaming({ id: thread.id, title: event.target.value })}
                      />
                      <button type="submit">Save</button>
                    </form>
                  ) : (
                    <button type="button" className="chats__row" onClick={() => onOpen(thread.id)}>
                      <span>{thread.title || 'New chat'}</span>
                      <span className="muted">
                        {relativeTime(thread.updated_at)}
                        {thread.mode === 'post' ? ` · ${thread.item_title || 'Post'}` : ''}
                        {thread.mode === 'paper'
                          ? ` · Paper${thread.item_title ? `: ${thread.item_title}` : ''}`
                          : ''}
                        {thread.mode === 'concept' ? ' · Concept' : ''}
                      </span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="chats__menu"
                    aria-label={`Actions for ${thread.title || 'chat'}`}
                    aria-expanded={menuId === thread.id}
                    onClick={() => setMenuId((current) => (current === thread.id ? null : thread.id))}
                  >
                    ⋯
                  </button>
                  {menuId === thread.id ? (
                    <div className="chats__menu-list" role="menu">
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          setRenaming({ id: thread.id, title: thread.title })
                          setMenuId(null)
                        }}
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          void onPin(thread.id, !thread.pinned)
                          setMenuId(null)
                        }}
                      >
                        {thread.pinned ? 'Unpin' : 'Pin'}
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          if (window.confirm(`Delete “${thread.title || 'this chat'}”?`)) {
                            void onDelete(thread.id)
                          }
                          setMenuId(null)
                        }}
                      >
                        Delete
                      </button>
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          </section>
        ))
      )}
    </aside>
  )
}
