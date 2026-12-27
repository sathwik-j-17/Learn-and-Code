export type AuthView = 'home' | 'login' | 'register'

export function viewFromPath(pathname: string): AuthView {
  if (pathname === '/login') return 'login'
  if (pathname === '/register') return 'register'
  return 'home'
}

export function pathFromView(view: AuthView): string {
  if (view === 'login') return '/login'
  if (view === 'register') return '/register'
  return '/'
}

export function navigate(view: AuthView): void {
  const path = pathFromView(view)
  if (window.location.pathname !== path) {
    window.history.pushState({}, '', path)
  }
  window.dispatchEvent(new PopStateEvent('popstate'))
}
