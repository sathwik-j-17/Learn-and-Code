import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const authState = vi.hoisted(() => ({
  user: null as null | {
    id: string
    email: string
    display_name: string
    role: string
  },
  loading: false,
  bootError: null as string | null,
  login: vi.fn(),
  register: vi.fn(),
  logout: vi.fn(),
  retryBoot: vi.fn(),
}))

vi.mock('./auth/AuthContext', () => ({
  AuthProvider: ({ children }: { children: unknown }) => children,
  useAuth: () => authState,
}))

vi.mock('./pages/HomePage', () => ({
  HomePage: () => <p>home-feed</p>,
}))

vi.mock('./pages/LoginPage', () => ({
  LoginPage: () => <p>login-screen</p>,
}))

vi.mock('./pages/RegisterPage', () => ({
  RegisterPage: () => <p>register-screen</p>,
}))

const { default: App } = await import('./App')

describe('App session gate', () => {
  beforeEach(() => {
    authState.user = null
    authState.loading = false
    authState.bootError = null
    window.history.replaceState({}, '', '/')
  })

  afterEach(() => {
    window.history.replaceState({}, '', '/')
  })

  it('shows a boot state while the session is loading', () => {
    authState.loading = true
    render(<App />)
    expect(screen.getByText('Checking your session…')).toBeInTheDocument()
    expect(screen.queryByText('home-feed')).toBeNull()
    expect(screen.queryByText('login-screen')).toBeNull()
  })

  it('sends a signed-out visitor from / to login', async () => {
    render(<App />)
    expect(await screen.findByText('login-screen')).toBeInTheDocument()
    expect(screen.queryByText('home-feed')).toBeNull()
  })

  it('keeps register available while signed out', async () => {
    window.history.replaceState({}, '', '/register')
    render(<App />)
    expect(await screen.findByText('register-screen')).toBeInTheDocument()
  })

  it('shows the feed for a signed-in user', async () => {
    authState.user = {
      id: 'u1',
      email: 'ada@example.com',
      display_name: 'Ada',
      role: 'user',
    }
    render(<App />)
    expect(await screen.findByText('home-feed')).toBeInTheDocument()
    expect(screen.queryByText('login-screen')).toBeNull()
  })
})
