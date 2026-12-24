import type { ChatSource, ChatMessage } from '../types/discovery'

export interface Turn extends ChatMessage {
  sources?: ChatSource[]
}

export interface ChatState {
  messages: Turn[]
  followUps: string[]
}

const PREFIX = 'radar.chat.'
const memory = new Map<string, ChatState>()

function storage(): Storage | null {
  try {
    return typeof window !== 'undefined' ? window.sessionStorage : null
  } catch {
    return null // blocked storage (private mode, sandboxed iframe): memory only
  }
}

/** A conversation is kept per scope ("library" or a post id) for the life of the browser tab,
 * so switching posts, tabs or panels does not lose it. Nothing is sent to the server. */
export function loadChat(key: string): ChatState {
  const cached = memory.get(key)
  if (cached) return cached
  try {
    const raw = storage()?.getItem(PREFIX + key)
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<ChatState>
      if (Array.isArray(parsed.messages)) {
        const messages = parsed.messages.filter(isTurn)
        const state: ChatState = {
          messages,
          followUps: Array.isArray(parsed.followUps)
            ? parsed.followUps.filter((q): q is string => typeof q === 'string')
            : [],
        }
        memory.set(key, state)
        return state
      }
    }
  } catch {
    // corrupt entry: start fresh
  }
  return { messages: [], followUps: [] }
}

function isTurn(value: unknown): value is Turn {
  if (!value || typeof value !== 'object') return false
  const turn = value as { role?: unknown; content?: unknown }
  return (turn.role === 'user' || turn.role === 'assistant') && typeof turn.content === 'string'
}

export function saveChat(key: string, state: ChatState): void {
  memory.set(key, state)
  try {
    if (state.messages.length === 0) storage()?.removeItem(PREFIX + key)
    else storage()?.setItem(PREFIX + key, JSON.stringify(state))
  } catch {
    // storage full or blocked: the in-memory copy still works
  }
}

/** For tests. */
export function resetChatStore(): void {
  memory.clear()
  try {
    const s = storage()
    if (s) {
      for (const k of Object.keys(s)) if (k.startsWith(PREFIX)) s.removeItem(k)
    }
  } catch {
    // ignore
  }
}
