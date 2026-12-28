export type AuthView = 'home' | 'login' | 'register' | 'chats'

export function viewFromPath(pathname: string): AuthView {
  if (pathname === '/login') return 'login'
  if (pathname === '/register') return 'register'
  if (pathname === '/chats' || pathname.startsWith('/chats/')) return 'chats'
  return 'home'
}

export function pathFromView(view: AuthView): string {
  if (view === 'login') return '/login'
  if (view === 'register') return '/register'
  if (view === 'chats') return '/chats'
  return '/'
}

export function threadIdFromPath(pathname: string): string | null {
  const match = pathname.match(/^\/chats\/([^/]+)$/)
  return match ? decodeURIComponent(match[1]) : null
}

export function navigate(view: AuthView): void {
  go(pathFromView(view))
}

export function navigateChats(threadId: string | null): void {
  go(threadId ? `/chats/${encodeURIComponent(threadId)}` : '/chats')
}

export function navigateHomePost(itemId: string): void {
  go(`/?post=${encodeURIComponent(itemId)}`)
}

function go(path: string): void {
  const current = window.location.pathname + window.location.search
  if (current !== path) {
    window.history.pushState({}, '', path)
  }
  window.dispatchEvent(new PopStateEvent('popstate'))
}
