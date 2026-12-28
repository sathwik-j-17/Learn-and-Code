import { useCallback, useEffect, useState } from 'react'
import {
  clearChatThreads,
  deleteChatThread,
  getChatThread,
  listChatThreads,
  patchChatThread,
} from '../api/client'
import { isItemThread } from '../ask/intent'
import { navigate, navigateChats, navigateHomePost, threadIdFromPath } from '../auth/path'
import { useAuth } from '../auth/AuthContext'
import { ChatPane } from '../components/ChatPane'
import { ThreadList } from '../components/ThreadList'
import type { ChatThread, ChatThreadDetail } from '../types/discovery'

function wideScreen(): boolean {
  return typeof window.matchMedia !== 'function' || window.matchMedia('(min-width: 901px)').matches
}

export function ChatsPage() {
  const { user, logout } = useAuth()
  const [threadId, setThreadId] = useState<string | null>(() => threadIdFromPath(window.location.pathname))
  const [threads, setThreads] = useState<ChatThread[]>([])
  const [query, setQuery] = useState('')
  const [detail, setDetail] = useState<ChatThreadDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [wide, setWide] = useState(wideScreen)
  const [pane, setPane] = useState(0)
  const [composing, setComposing] = useState(false)

  const refresh = useCallback(async (search: string) => {
    const listed = await listChatThreads({ q: search || undefined, limit: 50 })
    setThreads(listed.threads)
  }, [])

  useEffect(() => {
    const onPop = () => {
      const id = threadIdFromPath(window.location.pathname)
      setThreadId(id)
      if (id) setComposing(false)
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const media = window.matchMedia('(min-width: 901px)')
    const onChange = () => setWide(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])

  useEffect(() => {
    void refresh(query).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : 'Could not load chats')
    })
  }, [query, refresh])

  useEffect(() => {
    if (!threadId) {
      setDetail(null)
      return
    }
    let cancelled = false
    void getChatThread(threadId)
      .then((loaded) => {
        if (!cancelled) {
          setDetail(loaded)
          setError(null)
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Could not load this chat')
      })
    return () => {
      cancelled = true
    }
  }, [threadId])

  const current = detail?.id === threadId ? detail : null
  const showList = wide || (!threadId && !composing)
  const showConversation = wide || Boolean(threadId) || composing

  return (
    <div className={`page chats ${threadId ? 'chats--thread' : ''}`}>
      <header className="topbar">
        <div className="topbar__brand">
          <button type="button" className="linkish" onClick={() => navigate('home')}>
            Learn and Code
          </button>
          <span className="topbar__tag">Chats</span>
        </div>
        <div className="topbar__auth" aria-label="Account">
          {user ? (
            <>
              <span className="topbar__user">{user.display_name}</span>
              <button
                type="button"
                className="secondary"
                onClick={() => {
                  void logout().then(() => navigate('login'))
                }}
              >
                Log out
              </button>
            </>
          ) : null}
        </div>
      </header>
      {error ? <p className="error">{error}</p> : null}
      <div className="chats__layout">
        {showList ? (
          <ThreadList
            threads={threads}
            activeId={threadId}
            query={query}
            onQuery={setQuery}
            onNew={() => {
              setThreadId(null)
              setDetail(null)
              setComposing(true)
              setPane((n) => n + 1)
              navigateChats(null)
            }}
            onOpen={(id) => navigateChats(id)}
            onRename={async (id, title) => {
              const updated = await patchChatThread(id, { title })
              setDetail((current) => (current?.id === id ? { ...current, ...updated } : current))
              await refresh(query)
            }}
            onPin={async (id, pinned) => {
              await patchChatThread(id, { pinned })
              await refresh(query)
            }}
            onDelete={async (id) => {
              await deleteChatThread(id)
              if (threadId === id) navigateChats(null)
              await refresh(query)
            }}
            onClearAll={async () => {
              await clearChatThreads()
              navigateChats(null)
              await refresh(query)
            }}
          />
        ) : null}
        {showConversation ? (
          <section className="chats__conversation" aria-label="Conversation">
            {!wide && (threadId || composing) ? (
              <button
                type="button"
                className="chats__back"
                onClick={() => {
                  setComposing(false)
                  navigateChats(null)
                }}
              >
                Back
              </button>
            ) : null}
            {current && isItemThread(current.mode) && current.item_id ? (
              <p className="chats__post-link">
                <button
                  type="button"
                  className="linkish"
                  onClick={() => navigateHomePost(current.item_id!)}
                >
                  Back to {current.item_title || 'this post'}
                </button>
              </p>
            ) : null}
            {current?.mode === 'concept' ? (
              <p className="chats__post-link muted">Concept: {current.concept || current.title}</p>
            ) : null}
            <ChatPane
              key={`${threadId ?? 'new'}-${pane}`}
              itemId={isItemThread(current?.mode) ? current?.item_id ?? undefined : undefined}
              itemMode={current?.mode === 'paper' ? 'paper' : 'post'}
              threadId={threadId}
              heading={current?.title || (threadId ? 'Chat' : 'New chat')}
              onThreadReady={(id) => {
                setComposing(false)
                navigateChats(id)
                void refresh(query)
              }}
            />
          </section>
        ) : null}
      </div>
    </div>
  )
}
