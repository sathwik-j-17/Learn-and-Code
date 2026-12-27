import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

const register = vi.fn()
const fetchAuthPolicy = vi.fn()

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => ({
    user: null,
    loading: false,
    register: (...a: unknown[]) => register(...a),
    login: vi.fn(),
    logout: vi.fn(),
  }),
}))

vi.mock('../auth/path', () => ({
  navigate: vi.fn(),
}))

vi.mock('../auth/api', () => ({
  fetchAuthPolicy: (...a: unknown[]) => fetchAuthPolicy(...a),
}))

const { RegisterPage } = await import('./RegisterPage')
const { navigate } = await import('../auth/path')

describe('RegisterPage', () => {
  it('uses the policy password length and registers', async () => {
    fetchAuthPolicy.mockResolvedValue({ password_min_length: 12 })
    register.mockResolvedValue(undefined)
    const user = userEvent.setup()
    render(<RegisterPage />)
    expect(await screen.findByText(/at least 12 characters/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Email'), 'ada@example.com')
    await user.type(screen.getByLabelText('Password'), 'long-enough-password')
    await user.click(screen.getByRole('button', { name: 'Register' }))
    expect(register).toHaveBeenCalledWith('ada@example.com', 'long-enough-password', '')
    expect(navigate).toHaveBeenCalledWith('home')
  })
})
