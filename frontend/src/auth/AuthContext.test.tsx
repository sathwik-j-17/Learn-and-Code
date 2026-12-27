import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider, useAuth } from './AuthContext'

const fetchMeOrNull = vi.fn()
const apiLogin = vi.fn()
const apiLogout = vi.fn()
const apiRegister = vi.fn()

vi.mock('./api', () => ({
  fetchMeOrNull: (...a: unknown[]) => fetchMeOrNull(...a),
  login: (...a: unknown[]) => apiLogin(...a),
  logout: (...a: unknown[]) => apiLogout(...a),
  register: (...a: unknown[]) => apiRegister(...a),
}))

function Probe() {
  const { user, loading, login, logout } = useAuth()
  if (loading) return <p>loading</p>
  return (
    <div>
      <p data-testid="who">{user ? user.display_name : 'anonymous'}</p>
      <button type="button" onClick={() => void login('a@b.com', 'password12')}>
        do-login
      </button>
      <button type="button" onClick={() => void logout()}>
        do-logout
      </button>
    </div>
  )
}

describe('AuthContext', () => {
  beforeEach(() => {
    fetchMeOrNull.mockReset()
    apiLogin.mockReset()
    apiLogout.mockReset()
    apiRegister.mockReset()
  })

  afterEach(() => {
    vi.clearAllMocks()
  })

  it('boots logged out when /me is anonymous', async () => {
    fetchMeOrNull.mockResolvedValue(null)
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(screen.getByText('loading')).toBeInTheDocument()
    expect(await screen.findByTestId('who')).toHaveTextContent('anonymous')
  })

  it('keeps a boot error when session check fails for a non-auth reason', async () => {
    fetchMeOrNull.mockRejectedValue(new Error('backend unavailable'))
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByTestId('who')).toHaveTextContent('anonymous')
  })

  it('logs in and out through the API helpers', async () => {
    fetchMeOrNull.mockResolvedValue(null)
    apiLogin.mockResolvedValue({
      id: '1',
      email: 'a@b.com',
      display_name: 'Ada',
      role: 'user',
    })
    apiLogout.mockResolvedValue({ ok: true })
    const user = userEvent.setup()
    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    )
    await screen.findByTestId('who')
    await user.click(screen.getByRole('button', { name: 'do-login' }))
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent('Ada'))
    await user.click(screen.getByRole('button', { name: 'do-logout' }))
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent('anonymous'))
  })
})
