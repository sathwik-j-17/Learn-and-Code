import { useEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../api/client'
import { fetchAuthPolicy } from '../auth/api'
import { useAuth } from '../auth/AuthContext'
import { navigate } from '../auth/path'

const DEFAULT_PASSWORD_MIN_LENGTH = 10

export function RegisterPage() {
  const { register } = useAuth()
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [passwordMinLength, setPasswordMinLength] = useState(DEFAULT_PASSWORD_MIN_LENGTH)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    void fetchAuthPolicy()
      .then((policy) => {
        if (!cancelled && policy.password_min_length > 0) {
          setPasswordMinLength(policy.password_min_length)
        }
      })
      .catch(() => {
        // Keep the documented default if the policy endpoint is unavailable.
      })
    return () => {
      cancelled = true
    }
  }, [])

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await register(email, password, displayName)
      navigate('home')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Registration failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page auth-page">
      <header className="topbar">
        <button type="button" className="brand-link" onClick={() => navigate('login')}>
          <span className="brand">AI Knowledge Radar</span>
        </button>
      </header>

      <main className="auth-card">
        <h1>Create account</h1>
        <p className="muted">
          Email and password. Password must be at least {passwordMinLength} characters.
        </p>
        <form className="auth-form" onSubmit={(e) => void onSubmit(e)}>
          <label>
            Display name
            <input
              type="text"
              autoComplete="nickname"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              maxLength={80}
            />
          </label>
          <label>
            Email
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              minLength={passwordMinLength}
              required
            />
          </label>
          {error ? (
            <p className="error" role="alert">
              {error}
            </p>
          ) : null}
          <button type="submit" disabled={busy}>
            {busy ? 'Creating…' : 'Register'}
          </button>
        </form>
        <p className="auth-switch">
          Already have an account?{' '}
          <button type="button" className="linkish" onClick={() => navigate('login')}>
            Log in
          </button>
        </p>
      </main>
    </div>
  )
}
