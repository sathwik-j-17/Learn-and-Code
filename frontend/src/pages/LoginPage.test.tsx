import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

const login = vi.fn()

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    user: null,
    loading: false,
    login: (...a: unknown[]) => login(...a),
    register: vi.fn(),
    logout: vi.fn(),
  }),
}))

vi.mock('../auth/path', () => ({
  navigate: vi.fn(),
}))

const { LoginPage } = await import('./LoginPage')
const { navigate } = await import('../auth/path')

describe('LoginPage', () => {
  it('submits email and password then navigates home', async () => {
    login.mockResolvedValue(undefined)
    const user = userEvent.setup()
    render(<LoginPage />)
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'long-enough-password')
    await user.click(screen.getByRole('button', { name: 'Log in' }))
    expect(login).toHaveBeenCalledWith('ada@example.com', 'long-enough-password')
    expect(navigate).toHaveBeenCalledWith('home')
  })

  it('asks the visitor to sign in before using the product', () => {
    render(<LoginPage />)
    expect(
      screen.getByText('Sign in to read the feed, search, summarize, and chat.'),
    ).toBeInTheDocument()
    expect(screen.queryByText(/feed stays public/i)).toBeNull()
  })
})
