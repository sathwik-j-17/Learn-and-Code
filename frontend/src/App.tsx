import { useEffect, useState } from 'react'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { navigate, viewFromPath, type AuthView } from './auth/path'
import { ChatsPage } from './pages/ChatsPage'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'

function SessionBoot({
  error,
  onRetry,
}: {
  error: string | null
  onRetry: () => Promise<void>
}) {
  return (
    <div className="page auth-page">
      {error ? (
        <p className="error" role="alert">
          {error}{' '}
          <button type="button" className="linkish" onClick={() => void onRetry()}>
            Retry
          </button>
        </p>
      ) : (
        <p className="muted">Checking your session…</p>
      )}
    </div>
  )
}

function AppRoutes() {
  const { user, loading, bootError, retryBoot } = useAuth()
  const [view, setView] = useState<AuthView>(() => viewFromPath(window.location.pathname))

  useEffect(() => {
    const onPop = () => setView(viewFromPath(window.location.pathname))
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    if (loading) return
    if (user && (view === 'login' || view === 'register')) {
      navigate('home')
      return
    }
    if (!user && (view === 'home' || view === 'chats')) {
      navigate('login')
    }
  }, [loading, user, view])

  if (loading) return <SessionBoot error={null} onRetry={retryBoot} />
  if (bootError && !user) return <SessionBoot error={bootError} onRetry={retryBoot} />
  if (!user) {
    if (view === 'register') return <RegisterPage />
    return <LoginPage />
  }
  if (view === 'chats') return <ChatsPage />
  return <HomePage />
}

function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  )
}

export default App
