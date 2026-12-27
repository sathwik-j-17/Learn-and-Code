import { useEffect, useState } from 'react'
import { AuthProvider, useAuth } from './auth/AuthContext'
import { navigate, viewFromPath, type AuthView } from './auth/path'
import { HomePage } from './pages/HomePage'
import { LoginPage } from './pages/LoginPage'
import { RegisterPage } from './pages/RegisterPage'

function AppRoutes() {
  const { user, loading } = useAuth()
  const [view, setView] = useState<AuthView>(() => viewFromPath(window.location.pathname))

  useEffect(() => {
    const onPop = () => setView(viewFromPath(window.location.pathname))
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  useEffect(() => {
    if (!loading && user && (view === 'login' || view === 'register')) {
      navigate('home')
    }
  }, [loading, user, view])

  if (view === 'login') return <LoginPage />
  if (view === 'register') return <RegisterPage />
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
