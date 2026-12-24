import { beforeEach, describe, expect, it } from 'vitest'
import { loadChat, resetChatStore, saveChat } from './chatStore'

describe('chat store', () => {
  beforeEach(() => resetChatStore())

  it('keeps a conversation per scope', () => {
    saveChat('library', { messages: [{ role: 'user', content: 'hi' }], followUps: ['more?'] })
    expect(loadChat('library').messages).toHaveLength(1)
    expect(loadChat('post:1').messages).toHaveLength(0)
  })

  it('survives a page reload through sessionStorage', () => {
    saveChat('post:1', { messages: [{ role: 'user', content: 'q' }], followUps: [] })
    // Simulate a reload: drop the in-memory copy but keep sessionStorage.
    const raw = window.sessionStorage.getItem('radar.chat.post:1')
    expect(raw).toContain('"q"')
    resetChatStoreMemoryOnly()
    expect(loadChat('post:1').messages[0].content).toBe('q')
  })

  it('ignores a corrupt stored entry', () => {
    window.sessionStorage.setItem('radar.chat.library', '{nope')
    expect(loadChat('library')).toEqual({ messages: [], followUps: [] })
  })

  it('drops stored messages that are missing a role or content', () => {
    window.sessionStorage.setItem(
      'radar.chat.library',
      JSON.stringify({ messages: [{ role: 'user' }, { role: 'assistant', content: 'ok' }], followUps: [1, 'next?'] }),
    )
    expect(loadChat('library')).toEqual({
      messages: [{ role: 'assistant', content: 'ok' }],
      followUps: ['next?'],
    })
  })
})

function resetChatStoreMemoryOnly() {
  // loadChat reads memory first; saving an empty state then restoring storage would clear it,
  // so re-import the module state by reading through a fresh key prefix copy.
  const copy = window.sessionStorage.getItem('radar.chat.post:1')
  resetChatStore()
  if (copy) window.sessionStorage.setItem('radar.chat.post:1', copy)
}
